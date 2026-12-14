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
from orthrus.discover.static.k8s import detect_k8s, load_k8s
from orthrus.discover.static.mcp import detect_mcp, load_clients
from orthrus.discover.static.python_front import parse_python
from orthrus.discover.static.raw_sdk import detect_raw_loops, load_raw
from orthrus.discover.static.scope import Scope
from orthrus.discover.static.ts_front import grammar_for, parse_tree_sitter
from orthrus.errors import LimitExceeded, OrthrusError, ParseError
from orthrus.identity.fragments import digest, span_text
from orthrus.model.agent import (
    Agent,
    Credential,
    Framework,
    Inventory,
    Model,
    Skipped,
    StaticLocation,
    Tool,
)
from orthrus.model.ids import agent_id
from orthrus.policy.loader import PolicySet
from orthrus.safety.limits import ScanBudget
from orthrus.safety.paths import walk


@dataclass
class ScanResult:
    findings: list[StaticFinding] = field(default_factory=list)
    skipped: list[tuple[str, str]] = field(default_factory=list)  # (relpath, reason)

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


def scan(root: Path, policy: PolicySet, *, continue_on_limit: bool = False) -> ScanResult:
    limits = policy.limits()
    scope = Scope.from_policy(policy)
    cred = scope.is_credential_key
    sigs = load_signatures(policy)
    raw = load_raw(policy)
    bound = load_bound(policy)
    clis = load_clis(policy)
    clients = load_clients(policy)
    ci_specs = load_ci(policy)
    iac_specs = load_iac(policy)
    kinds, images, links = load_k8s(policy)
    walked = walk(root, limits, ScanBudget(limits))
    result = ScanResult(skipped=list(walked.skipped))
    yaml_candidates: list[tuple[str, bytes]] = []
    workflows: list[tuple[str, bytes]] = []
    for entry in walked.entries:
        rel = entry.relpath
        if scope.is_vendored(rel):
            continue
        try:
            data = entry.path.read_bytes()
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
                    result.findings += digested(
                        detect_shell(rel, data.decode("utf-8"), clis), data, scope
                    )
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
                    lines = text.split("\n")
                    built = detect_frameworks(ir, lines, sigs, scope)
                    built += detect_raw_loops(ir, lines, raw, scope, _spans(built))
                    built += detect_bound_loops(ir, lines, bound, scope, _spans(built))
                    built += detect_code(ir, lines, clis, _spans(built))
                    result.findings += digested(built, data, scope)
        except LimitExceeded as exc:
            _limit_hit(result, rel, exc, continue_on_limit)
        except (SyntaxError, UnicodeDecodeError, ValueError, ParseError) as exc:
            # Fixed text only: parser messages can quote file content, including secrets (S1).
            result.skipped.append((rel, f"unparseable: {type(exc).__name__}"))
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
    result.findings.sort(key=lambda f: (f.file, f.line_start, f.line_end, f.kind, f.declared_name))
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
        tools=tuple(Tool(t.name, t.source) for t in f.tools),
        credentials=tuple(
            Credential(c.ref, c.ref_kind, c.inline_secret_present) for c in f.credentials
        ),
        autonomy=f.autonomy,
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
            tools=tuple(dict.fromkeys(prev.tools + a.tools)),
            credentials=tuple(dict.fromkeys(prev.credentials + a.credentials)),
            autonomy=prev.autonomy,
        )
    return [by_id[k] for k in sorted(by_id)]


def build_inventory(result: ScanResult, policy: PolicySet, repo: str, as_of: str) -> Inventory:
    agents = merge([to_agent(f, repo) for f in result.findings])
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
