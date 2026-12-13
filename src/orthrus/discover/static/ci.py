"""K3 CI agent detector for GitHub Actions workflows (ADR-0010 O5)."""

from __future__ import annotations

import posixpath
import re
import shlex
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import PurePosixPath
from typing import Any

from orthrus.discover.static.finding import CredentialRef, StaticFinding, ToolRef, anchor_text
from orthrus.discover.static.shell import commands
from orthrus.identity.fragments import digest
from orthrus.policy.loader import PolicySet
from orthrus.safety.limits import Limits, load_yaml_documents_with_lines

_SECRET = re.compile(r"secrets\.([A-Za-z_][A-Za-z0-9_]*)")
_SEPARATORS = re.compile(r"&&|\|\||;|\||\n")


@dataclass(frozen=True)
class CiSpec:
    id: str
    type: str
    framework: str
    uses: str = ""
    executable: str = ""
    flags: tuple[str, ...] = ()
    workflow: str = ""
    job: str = ""
    provider: str = "unknown"
    tool_inputs: tuple[str, ...] = ()  # ADR-0021: inputs holding a tool allow-list
    args_inputs: tuple[str, ...] = ()  # ADR-0021: inputs holding CLI arguments
    tool_flags: tuple[str, ...] = ()  # ADR-0021: CLI flags whose value is a tool allow-list


def load_ci(policy: PolicySet) -> tuple[CiSpec, ...]:
    """CI actions and the Copilot job from ci.yaml; `run:` CLIs from agent_clis.yaml (ADR-0016)."""
    own = tuple(
        CiSpec(
            id=e["id"],
            type=e["type"],
            framework=e["framework"],
            uses=e.get("uses", ""),
            workflow=e.get("workflow", ""),
            job=e.get("job", ""),
            provider=e.get("provider", "unknown"),
            tool_inputs=tuple(e.get("tool_inputs", ())),
            args_inputs=tuple(e.get("args_inputs", ())),
            tool_flags=tuple(e.get("tool_flags", ())),
        )
        for e in policy.get("surfaces/ci.yaml").entries
    )
    clis = tuple(
        CiSpec(
            id=e["id"],
            type="cli",
            framework=e.get("framework", ""),
            executable=e["executable"],
            flags=tuple(e["modes"]),
            provider=e.get("provider", "unknown"),
        )
        for e in policy.get("surfaces/agent_clis.yaml").entries
    )
    return own + clis


def is_workflow(relpath: str) -> bool:
    p = PurePosixPath(relpath)
    return (
        len(p.parts) >= 3
        and p.parts[-3:-1] == (".github", "workflows")
        and p.suffix in (".yml", ".yaml")
    )


def cli_match(run: str, spec: CiSpec) -> bool:
    for segment in _SEPARATORS.split(run):
        try:
            tokens = shlex.split(segment, comments=True)
        except ValueError:
            tokens = segment.split()
        while tokens and ("=" in tokens[0] and not tokens[0].startswith("-")):  # VAR=value prefixes
            tokens = tokens[1:]
        if tokens and tokens[0] in ("npx", "sudo", "exec"):
            tokens = tokens[1:]
        if (
            tokens
            and PurePosixPath(tokens[0]).name == spec.executable
            and any(
                t in spec.flags
                or any(t.startswith(f + "=") for f in spec.flags if f.startswith("--"))
                for t in tokens[1:]
            )
        ):
            return True
    return False


def _line_of_key(mapping: Any, key: str) -> int:
    try:
        return int(mapping.lc.key(key)[0]) + 1
    except (AttributeError, KeyError, TypeError):
        return 1


def _secrets(obj: Any) -> tuple[CredentialRef, ...]:
    names: set[str] = set()

    def visit(v: Any) -> None:
        if isinstance(v, str):
            names.update(_SECRET.findall(v))
        elif isinstance(v, Mapping):
            for x in v.values():
                visit(x)
        elif isinstance(v, list):
            for x in v:
                visit(x)

    visit(obj)
    return tuple(CredentialRef(n, "ci_secret") for n in sorted(names))


def _permissions(job: Any, workflow: Any) -> str:
    perms = (
        job.get("permissions", workflow.get("permissions")) if isinstance(job, Mapping) else None
    )
    if isinstance(perms, Mapping):
        return "permissions: " + ", ".join(f"{k}={perms[k]}" for k in sorted(perms))
    return f"permissions: {perms}" if perms is not None else "permissions: default"


_LIST_SPLIT = re.compile(r"[,\s]+")


def _tool_list(text: str) -> list[str]:
    """Tool names in an allow-list: comma or space separated; a rule suffix such as
    ``Bash(git:*)`` is dropped, so the name is the tool's own."""
    out = []
    for item in _LIST_SPLIT.split(text):
        name = item.split("(", 1)[0].strip("\"'")
        if name:
            out.append(name)
    return out


def action_tools(spec: CiSpec, step: Mapping[str, Any]) -> tuple[ToolRef, ...]:
    """The tools an action step allows, from its documented inputs (ADR-0021). Values are
    only read as text, never expanded; an expression (``${{ … }}``) gives no names."""
    inputs = step.get("with")
    if not isinstance(inputs, Mapping):
        return ()
    names: set[str] = set()
    for key in spec.tool_inputs:
        v = inputs.get(key)
        if isinstance(v, str) and "${{" not in v:
            names.update(_tool_list(v))
    for key in spec.args_inputs:
        v = inputs.get(key)
        if not isinstance(v, str):
            continue
        for cmd in commands(v):
            words = [w.text for w in cmd.words]
            for i, w in enumerate(words):
                flag, eq, value = w.partition("=")
                if flag not in spec.tool_flags:
                    continue
                vals = [value] if eq else words[i + 1 : i + 2]
                for val in vals:
                    if "${{" not in val and not val.startswith("-"):
                        names.update(_tool_list(val))
    return tuple(ToolRef(n, "function") for n in sorted(names))


def detect_ci(
    relpath: str,
    data: bytes,
    specs: Sequence[CiSpec],
    limits: Limits,
    *,
    cred: Callable[[str], bool],
) -> list[StaticFinding]:
    if not is_workflow(relpath):
        return []
    docs = load_yaml_documents_with_lines(data, limits)
    if not docs or not isinstance(docs[0], Mapping):
        return []
    wf = docs[0]
    jobs = wf.get("jobs")
    if not isinstance(jobs, Mapping):
        return []
    src = data.decode("utf-8").split("\n")
    name = PurePosixPath(relpath).name
    out: list[StaticFinding] = []
    for job_id in jobs:
        job = jobs[job_id]
        if not isinstance(job, Mapping):
            continue
        perms = _permissions(job, wf)
        for spec in specs:
            if spec.type == "copilot_job" and name == spec.workflow and str(job_id) == spec.job:
                line = _line_of_key(jobs, job_id)
                out.append(
                    StaticFinding(
                        kind="ci_agent",
                        file=relpath,
                        line_start=line,
                        line_end=line,
                        anchor=anchor_text(src, line, str(job_id)),
                        declared_name=str(job_id),
                        framework=spec.framework,
                        credentials=_secrets(job),
                        autonomy="triggered",
                        signature=spec.id,
                        notes=(perms,),
                        config_sha256=digest("ci_agent", job, cred),
                    )
                )
        steps = job.get("steps")
        for idx, step in enumerate(steps if isinstance(steps, list) else []):
            if not isinstance(step, Mapping):
                continue
            uses, run = step.get("uses"), step.get("run")
            for spec in specs:
                hit_key = None
                if (
                    spec.type == "action"
                    and isinstance(uses, str)
                    and (uses == spec.uses or uses.startswith(spec.uses + "@"))
                ):
                    hit_key = "uses"
                elif spec.type == "cli" and isinstance(run, str) and cli_match(run, spec):
                    hit_key = "run"
                if hit_key is None:
                    continue
                line = _line_of_key(step, hit_key)
                step_name = step.get("id") or step.get("name") or str(idx)
                out.append(
                    StaticFinding(
                        kind="ci_agent",
                        file=relpath,
                        line_start=line,
                        line_end=line,
                        anchor=anchor_text(
                            src,
                            line,
                            uses if hit_key == "uses" and isinstance(uses, str) else "run:",
                        ),
                        declared_name=f"{job_id}/{step_name}",
                        framework=spec.framework or None,
                        provider=spec.provider,
                        tools=action_tools(spec, step) if hit_key == "uses" else (),
                        credentials=_secrets(step),
                        autonomy="triggered",
                        signature=spec.id,
                        notes=(perms,),
                        config_sha256=digest(
                            "ci_agent", {"step": step, "job_permissions": perms}, cred
                        ),
                    )
                )
                break
    return out


# ---------------------------------------------------------------- K3 script clause (ADR-0017)
def script_paths(run: str, workdir: str, is_code: Callable[[str], bool]) -> list[str]:
    """Repository paths a `run:` script executes: any word naming a code or script file the
    scanner reads (``python agents/x.py``, ``./tools/run.sh``), or ``python -m pkg.mod``.

    Paths are joined to the step's working directory and normalised. A path that leaves the
    repository (``..``) or is absolute is ignored, never followed (§0.8).
    """
    out: list[str] = []
    for cmd in commands(run):
        words = [w.text for w in cmd.words]
        for i, w in enumerate(words):
            cands = []
            if w == "-m" and i + 1 < len(words):
                mod = words[i + 1].replace(".", "/")
                cands = [mod + ".py", mod + "/__main__.py"]
            elif is_code(w):
                cands = [w]
            for c in cands:
                if c.startswith("/") or "$" in c:
                    continue
                path = posixpath.normpath(posixpath.join(workdir or ".", c))
                if path == ".." or path.startswith("../") or path.startswith("/"):
                    continue
                out.append(path)
    return out


def detect_ci_scripts(
    relpath: str,
    data: bytes,
    k1: Mapping[str, StaticFinding],
    is_code: Callable[[str], bool],
    limits: Limits,
    taken: set[int],
    *,
    cred: Callable[[str], bool],
) -> list[StaticFinding]:
    """K3 third clause: a `run:` step that executes a script in this repository which is itself
    a K1 agent (``k1`` maps a file to one of its K1 findings). ``taken`` holds lines that
    already carry a K3 finding in this workflow."""
    if not is_workflow(relpath):
        return []
    docs = load_yaml_documents_with_lines(data, limits)
    if not docs or not isinstance(docs[0], Mapping) or not isinstance(docs[0].get("jobs"), Mapping):
        return []
    wf, src = docs[0], data.decode("utf-8").split("\n")
    out: list[StaticFinding] = []
    for job_id, job in wf["jobs"].items():
        if not isinstance(job, Mapping):
            continue
        defaults = job.get("defaults")
        run_defaults = defaults.get("run") if isinstance(defaults, Mapping) else None
        job_dir = (
            run_defaults.get("working-directory", "") if isinstance(run_defaults, Mapping) else ""
        )
        steps = job.get("steps")
        for idx, step in enumerate(steps if isinstance(steps, list) else []):
            if not isinstance(step, Mapping) or not isinstance(step.get("run"), str):
                continue
            line = _line_of_key(step, "run")
            if line in taken:
                continue
            workdir = step.get("working-directory", job_dir)
            workdir = workdir if isinstance(workdir, str) and "$" not in workdir else ""
            agent = next(
                (k1[p] for p in script_paths(step["run"], workdir, is_code) if p in k1), None
            )
            if agent is None:
                continue
            taken.add(line)
            step_name = step.get("id") or step.get("name") or str(idx)
            out.append(
                replace(
                    agent,
                    kind="ci_agent",
                    file=relpath,
                    line_start=line,
                    line_end=line,
                    anchor=anchor_text(src, line, "run:"),
                    declared_name=f"{job_id}/{step_name}",
                    credentials=_secrets(step),
                    autonomy="triggered",
                    signature="ci-runs-k1-script",
                    notes=(_permissions(job, wf), f"runs {agent.file}"),
                    tools=agent.tools,
                    config_sha256=digest(
                        "ci_agent", {"step": step, "job_permissions": _permissions(job, wf)}, cred
                    ),
                )
            )
    return out
