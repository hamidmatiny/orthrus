"""Static scan: walk the root under limits, route files to detectors, build the inventory.

Reads only the scan root and writes nothing (ADR-0001 D1). Output order is deterministic.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

from jsonschema import Draft202012Validator

from orthrus import __version__
from orthrus.discover.static.agent_cli import SHELL_SUFFIXES, detect_code, detect_shell, load_clis
from orthrus.discover.static.bound_loop import detect_bound_loops, load_bound
from orthrus.discover.static.ci import detect_ci, detect_ci_scripts, is_workflow, load_ci
from orthrus.discover.static.finding import StaticFinding
from orthrus.discover.static.frameworks import detect_frameworks, load_signatures
from orthrus.discover.static.iac import detect_iac, load_iac
from orthrus.discover.static.ir import FileIR
from orthrus.discover.static.k8s import detect_k8s, load_k8s
from orthrus.discover.static.mcp import ClientSpec, detect_mcp, detect_mcp_as, load_clients
from orthrus.discover.static.mcp_refs import Reference, load_refs, manifest_refs, shell_refs
from orthrus.discover.static.notebook import read_notebook
from orthrus.discover.static.own_cli import Library, own_cli
from orthrus.discover.static.python_front import parse_python
from orthrus.discover.static.raw_sdk import detect_indirect_loops, detect_raw_loops, load_raw
from orthrus.discover.static.scope import Scope
from orthrus.discover.static.tool_loop import detect_tool_loops
from orthrus.discover.static.ts_front import grammar_for, parse_tree_sitter
from orthrus.errors import LimitExceeded, OrthrusError, ParseError
from orthrus.identity.fragments import digest, span_text
from orthrus.model.agent import (
    Agent,
    Credential,
    Framework,
    Inventory,
    Model,
    Owner,
    PermissionClass,
    Risk,
    Skipped,
    StaticLocation,
    Tool,
)
from orthrus.model.ids import agent_id
from orthrus.policy.loader import PolicySet
from orthrus.risk import owners as codeowners
from orthrus.risk.classify import Taxonomy, builtin_tools, classify
from orthrus.risk.score import Weights, band, decimal_1dp, score_agent
from orthrus.safety.limits import Limits, ScanBudget
from orthrus.safety.paths import WalkEntry, walk


@dataclass
class ScanResult:
    findings: list[StaticFinding] = field(default_factory=list)
    skipped: list[tuple[str, str]] = field(default_factory=list)  # (relpath, reason)
    codeowners: str | None = None  # ADR-0029 O6: the CODEOWNERS file GitHub would use

    @property
    def limit_skipped(self) -> int:
        """Files skipped under --continue-on-limit (ADR-0011): a scan with any is incomplete."""
        return sum(1 for _, reason in self.skipped if reason.startswith(LIMIT_REASON))


LIMIT_REASON = "safety limit exceeded: "


def _limit_hit(result: ScanResult, rel: str, exc: LimitExceeded, keep_going: bool) -> None:
    """S5 default: stop the scan (exit code 3). ADR-0011: optionally skip the file and go on."""
    if not keep_going:
        raise LimitExceeded(exc.limit_id, f"in {rel}") from None
    # Fixed text plus the limit id from policy: never the parser's message (S1).
    result.skipped.append((rel, LIMIT_REASON + exc.limit_id))


def _is_code(word: str) -> bool:
    """A word that names a file the K1 detectors read (ADR-0017)."""
    return word.endswith((".py", *SHELL_SUFFIXES)) or grammar_for(word) is not None


def _spans(found: Sequence[StaticFinding]) -> list[tuple[int, int]]:
    return [(f.line_start, f.line_end) for f in found]


def digested(found: Sequence[StaticFinding], data: bytes, scope: Scope) -> list[StaticFinding]:
    """ADR-0025 O4: code kinds get the digest of their source span; structured kinds have theirs."""
    out = []
    text: str | None = None
    for f in found:
        if not f.config_sha256:
            if text is None:
                text = data.decode("utf-8-sig", "replace")
            frag = span_text(text, f.line_start, f.line_end)
            f = replace(f, config_sha256=digest(f.kind, frag, scope.is_credential_key))
        out.append(f)
    return out


def _read_references(
    result: ScanResult,
    references: Sequence[Reference],
    entries: Sequence[WalkEntry],
    clients: Sequence[ClientSpec],
    scope: Scope,
    limits: Limits,
    keep_going: bool,
) -> None:
    """ADR-0046 F13: each walked file a reference names, read as its client's config, once.

    A file at a documented location is already read; the first candidate that names a walked
    file is used; of several references to one file, the first in sorted order is used."""
    paths = {e.relpath: e.path for e in entries if not scope.is_vendored(e.relpath)}
    by_id = {c.id: c for c in clients}
    chosen: dict[str, Reference] = {}
    for ref in sorted(references, key=lambda r: (r.candidates, r.ref_id)):
        target = next((c for c in ref.candidates if c in paths), None)
        if target is None or target in chosen or any(c.matches(target) for c in clients):
            continue
        if ref.client in by_id:
            chosen[target] = ref
    for target in sorted(chosen):
        ref = chosen[target]
        spec = replace(by_id[ref.client], id=ref.ref_id)
        try:
            data = paths[target].read_bytes()
            result.findings += digested(
                detect_mcp_as(target, data, spec, limits, cred=scope.is_credential_key),
                data,
                scope,
            )
        except LimitExceeded as exc:
            _limit_hit(result, target, exc, keep_going)
        except (UnicodeDecodeError, ValueError, ParseError) as exc:
            result.skipped.append((target, f"unparseable: {type(exc).__name__}"))


def scan(root: Path, policy: PolicySet, *, continue_on_limit: bool = False) -> ScanResult:
    limits = policy.limits()
    scope = Scope.from_policy(policy)
    cred = scope.is_credential_key
    sigs = load_signatures(policy)
    raw = load_raw(policy)
    bound = load_bound(policy)
    clis = load_clis(policy)
    clients = load_clients(policy)
    flag_refs, manifest_specs = load_refs(policy)
    references: list[Reference] = []  # ADR-0046: config files named by a reference
    ci_specs = load_ci(policy)
    iac_specs = load_iac(policy)
    kinds, images, links = load_k8s(policy)
    taxonomy = Taxonomy.from_policy(policy)
    walked = walk(root, limits, ScanBudget(limits))
    result = ScanResult(skipped=list(walked.skipped))
    # ADR-0049 F16: the repository's own agent CLI joins the policy's CLIs
    own = own_cli(
        walked.entries,
        lambda rel: scope.is_vendored(rel) or scope.is_test(rel),
        clis,
        [Library(s.id, s.provider, s.imports) for s in raw.sdks if s.language == "java"]
        + [Library(s.id, s.provider or "unknown", s.imports) for s in sigs if s.language == "java"],
    )
    if own is not None:
        clis = (*clis, own)
    owner_files: dict[str, bytes] = {}
    from_code: set[int] = set()  # ids of findings classified with their file's IR
    yaml_candidates: list[tuple[str, bytes]] = []
    workflows: list[tuple[str, bytes]] = []

    def code_findings(ir: FileIR, lines: list[str]) -> list[StaticFinding]:
        """The K1 code detectors over one file's IR (a source file, or a notebook's cells)."""
        built = detect_frameworks(ir, lines, sigs, scope)
        built += detect_raw_loops(ir, lines, raw, scope, _spans(built))
        built += detect_bound_loops(ir, lines, bound, scope, _spans(built))
        built += detect_indirect_loops(ir, lines, raw, scope, _spans(built))
        built += detect_tool_loops(ir, lines, raw, scope, _spans(built))  # ADR-0044 F17
        built += detect_code(ir, lines, clis, _spans(built))
        return built

    for entry in walked.entries:
        rel = entry.relpath
        if scope.is_vendored(rel):
            continue
        try:
            data = entry.path.read_bytes()
            if rel in codeowners.LOCATIONS:
                owner_files[rel] = data
            if not scope.is_test(rel) and any(m.matches(rel) for m in manifest_specs):
                references += manifest_refs(rel, data, manifest_specs, limits)
            if any(c.matches(rel) for c in clients):
                result.findings += digested(
                    detect_mcp(rel, data, clients, limits, cred=cred), data, scope
                )
            elif is_workflow(rel):
                result.findings += digested(
                    detect_ci(rel, data, ci_specs, limits, cred=cred), data, scope
                )
                workflows.append((rel, data))
            elif rel.endswith((".yaml", ".yml")):
                yaml_candidates.append((rel, data))
            elif rel.endswith(SHELL_SUFFIXES):
                if not scope.is_test(rel):  # ADR-0002 D2: test paths are negatives
                    text = data.decode("utf-8")
                    result.findings += digested(detect_shell(rel, text, clis), data, scope)
                    references += shell_refs(rel, text, flag_refs)
            elif rel.endswith(".tf"):
                result.findings += digested(
                    detect_iac(rel, data, iac_specs, limits, cred=cred), data, scope
                )
            elif rel.endswith(".py") or grammar_for(rel):
                if scope.is_test(rel):
                    continue  # ADR-0002 D2: agents under test paths are negatives
                text = data.decode("utf-8")
                ir = (
                    parse_python(text, rel) if rel.endswith(".py") else parse_tree_sitter(data, rel)
                )
                if ir is not None:
                    built = code_findings(ir, text.split("\n"))
                    built = [classify(f, taxonomy, ir) for f in digested(built, data, scope)]
                    from_code.update(id(f) for f in built)
                    result.findings += built
            elif rel.endswith(".ipynb"):  # ADR-0047 F14: a notebook's Python code cells
                # ADR-0002 D2: agents under test paths are negatives
                nb = None if scope.is_test(rel) else read_notebook(data, limits)
                if nb is not None:
                    ir = parse_python(nb.source, rel)
                    built = [
                        replace(
                            f,
                            line_start=nb.file_line(f.line_start),
                            line_end=nb.file_line(f.line_end),
                        )
                        for f in code_findings(ir, nb.source.split("\n"))
                    ]
                    built = [classify(f, taxonomy, ir) for f in digested(built, data, scope)]
                    from_code.update(id(f) for f in built)
                    result.findings += built
        except LimitExceeded as exc:
            _limit_hit(result, rel, exc, continue_on_limit)
        except (SyntaxError, UnicodeDecodeError, ValueError, ParseError) as exc:
            # Fixed text only: parser messages can quote file content, including secrets (S1).
            result.skipped.append((rel, f"unparseable: {type(exc).__name__}"))
    _read_references(result, references, walked.entries, clients, scope, limits, continue_on_limit)
    k1 = {f.file: f for f in result.findings if f.kind == "framework_agent"}
    for rel, data in workflows:  # ADR-0017: K3 steps that run an in-repo K1 script
        taken = {f.line_start for f in result.findings if f.file == rel}
        try:
            result.findings += digested(
                detect_ci_scripts(rel, data, k1, _is_code, limits, taken, cred=cred), data, scope
            )
        except LimitExceeded as exc:
            _limit_hit(result, rel, exc, continue_on_limit)
        except (ParseError, UnicodeDecodeError) as exc:
            result.skipped.append((rel, f"unparseable: {type(exc).__name__}"))
    for rel, data in yaml_candidates:
        try:
            result.findings += digested(
                detect_k8s(rel, data, kinds, images, links, k1, limits, cred=cred), data, scope
            )
        except LimitExceeded as exc:
            _limit_hit(result, rel, exc, continue_on_limit)
        except (ParseError, UnicodeDecodeError) as exc:
            result.skipped.append((rel, f"unparseable: {type(exc).__name__}"))
    result.findings = [f if id(f) in from_code else classify(f, taxonomy) for f in result.findings]
    result.findings.sort(key=lambda f: (f.file, f.line_start, f.line_end, f.kind, f.declared_name))
    result.skipped.sort()
    first = next((owner_files[n] for n in codeowners.LOCATIONS if n in owner_files), None)
    if first is not None:
        try:
            result.codeowners = first.decode("utf-8-sig")
        except UnicodeDecodeError:
            result.skipped.append((next(n for n in codeowners.LOCATIONS if n in owner_files),
                                   "unparseable: UnicodeDecodeError"))  # fmt: skip
            result.skipped.sort()
    return result


def to_agent(f: StaticFinding, repo: str) -> Agent:
    return Agent(
        id=agent_id("static", f.kind, repo, f.file, f.declared_name),
        kind=f.kind,
        origin="internal",
        name=f.declared_name,
        description="; ".join(f.notes),
        locations=(StaticLocation(f.file, f.line_start, f.line_end, f.anchor),),
        framework=Framework(f.framework) if f.framework else None,
        model=Model(f.provider, f.model_id),
        tools=tuple(
            Tool(t.name, t.source, tuple(PermissionClass(c, e) for c, e in t.permissions))
            for t in f.tools
        ),
        credentials=tuple(
            Credential(c.ref, c.ref_kind, c.inline_secret_present) for c in f.credentials
        ),
        autonomy=f.autonomy,
        hitl_gates=f.gates,
    )


def _tools(tools: Sequence[Tool]) -> tuple[Tool, ...]:
    """One tool per (name, source), with the strongest evidence per class (ADR-0029 O4)."""
    rank = {"possible": 1, "confirmed": 2}
    merged: dict[tuple[str, str], dict[str, str]] = {}
    for t in tools:
        best = merged.setdefault((t.name, t.source), {})
        for p in t.permission_classes:
            if rank[p.evidence] > rank.get(best.get(p.cls, ""), 0):
                best[p.cls] = p.evidence
    return tuple(
        Tool(n, s, tuple(PermissionClass(c, e) for c, e in sorted(best.items())))
        for (n, s), best in sorted(merged.items())
    )


def merge(agents: Sequence[Agent]) -> list[Agent]:
    """ADR-0001 O3: records with the same ID are the same agent; keep every location."""
    by_id: dict[str, Agent] = {}
    for a in agents:
        prev = by_id.get(a.id)
        if prev is None:
            by_id[a.id] = a
            continue
        by_id[a.id] = Agent(
            id=prev.id,
            kind=prev.kind,
            origin=prev.origin,
            name=prev.name,
            description=prev.description,
            locations=tuple(dict.fromkeys(prev.locations + a.locations)),
            framework=prev.framework,
            model=prev.model,
            tools=_tools(prev.tools + a.tools),
            credentials=tuple(dict.fromkeys(prev.credentials + a.credentials)),
            autonomy=prev.autonomy,
            hitl_gates=tuple(sorted(set(prev.hitl_gates + a.hitl_gates))),
        )
    return [by_id[k] for k in sorted(by_id)]


def assess(agents: Sequence[Agent], policy: PolicySet, owner_text: str | None) -> list[Agent]:
    """Owners from CODEOWNERS (ADR-0029 O6), then the risk score (ADR-0029 O7)."""
    weights = Weights.from_policy(policy)
    taxonomy = Taxonomy.from_policy(policy)
    rules = codeowners.parse(owner_text) if owner_text is not None else ()
    out = []
    for a in agents:
        builtins = builtin_tools(a.kind, a.framework.name if a.framework else None, taxonomy)
        extra = tuple(
            Tool(b.name, b.source, tuple(PermissionClass(c, e) for c, e in b.permissions))
            for b in builtins
        )
        first = min(a.locations, key=lambda loc: loc.sort_key())
        found = codeowners.owners_of(rules, first.file) if isinstance(first, StaticLocation) else ()
        owner = Owner(" ".join(found), "codeowners") if found else a.owner
        scored = replace(a, tools=_tools(a.tools + extra), owner=owner)
        value, _ = score_agent(scored.to_dict(), weights)
        out.append(replace(scored, risk=Risk(decimal_1dp(value), band(value, weights.bands))))
    return out


def build_inventory(result: ScanResult, policy: PolicySet, repo: str, as_of: str) -> Inventory:
    agents = assess(merge([to_agent(f, repo) for f in result.findings]), policy, result.codeowners)
    return Inventory(
        tool_version=__version__,
        as_of=as_of,
        policy_versions=policy.versions(),
        agents=tuple(agents),
        skipped=tuple(Skipped(path, reason) for path, reason in result.skipped),
    )


def validate_inventory(doc: object, schema_path: Path) -> None:
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    errors = sorted(
        Draft202012Validator(schema).iter_errors(doc), key=lambda e: list(e.absolute_path)
    )
    if errors:
        loc = "/".join(str(p) for p in errors[0].absolute_path) or "(root)"
        raise OrthrusError(f"inventory fails its schema at {loc}: {errors[0].message}")
