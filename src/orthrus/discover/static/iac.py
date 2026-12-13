"""K5 managed cloud agent detector for Terraform (ADR-0010 O5)."""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import hcl2

from orthrus.discover.static.finding import StaticFinding, ToolRef, anchor_text
from orthrus.errors import ParseError
from orthrus.identity.fragments import digest
from orthrus.policy.loader import PolicySet
from orthrus.safety.limits import Limits, check_file_size


@dataclass(frozen=True)
class IacSpec:
    id: str
    resource_type: str
    role: str
    name_field: str
    framework: str | None = None
    provider: str = "unknown"
    agent_ref: str | None = None


def load_iac(policy: PolicySet) -> tuple[IacSpec, ...]:
    return tuple(
        IacSpec(
            id=e["id"],
            resource_type=e["resource_type"],
            role=e["role"],
            name_field=e["name_field"],
            framework=e.get("framework"),
            provider=e.get("provider", "unknown"),
            agent_ref=e.get("agent_ref"),
        )
        for e in policy.get("surfaces/iac.yaml").entries
    )


def _unquote(s: str) -> str:
    return s[1:-1] if len(s) >= 2 and s[0] == s[-1] == '"' else s


def mask_comments(text: str) -> str:
    """Blank HCL comments (#, //, /* */) outside strings, keeping offsets and newlines."""
    out = list(text)
    i, n, in_str = 0, len(text), False
    while i < n:
        c = text[i]
        if in_str:
            if c == "\\":
                i += 2
                continue
            if c == '"':
                in_str = False
        elif c == '"':
            in_str = True
        elif c == "#" or text.startswith("//", i):
            j = text.find("\n", i)
            j = n if j < 0 else j
            for k in range(i, j):
                out[k] = " "
            i = j
            continue
        elif text.startswith("/*", i):
            j = text.find("*/", i + 2)
            j = n if j < 0 else j + 2
            for k in range(i, j):
                if out[k] != "\n":
                    out[k] = " "
            i = j
            continue
        i += 1
    return "".join(out)


def resources(parsed: Mapping[str, Any]) -> list[tuple[str, str, Mapping[str, Any]]]:
    out = []
    for block in parsed.get("resource", []) or []:
        for rtype, named in block.items():
            for rname, body in (named or {}).items():
                out.append(
                    (_unquote(rtype), _unquote(rname), body if isinstance(body, Mapping) else {})
                )
    return out


def _str(v: Any) -> str | None:
    if isinstance(v, str):
        return _unquote(v)
    return None


def detect_iac(
    relpath: str,
    data: bytes,
    specs: Sequence[IacSpec],
    limits: Limits,
    *,
    cred: Callable[[str], bool],
) -> list[StaticFinding]:
    if not relpath.endswith(".tf"):
        return []
    check_file_size(len(data), limits)
    try:
        text = data.decode("utf-8")
        parsed = hcl2.loads(text)
    except Exception as exc:  # python-hcl2 raises lark errors of several types
        raise ParseError(f"invalid HCL: {type(exc).__name__}") from exc
    masked = mask_comments(text).split("\n")
    src = text.split("\n")
    by_type = {s.resource_type: s for s in specs}
    found = resources(parsed)
    tools_for: dict[str, list[ToolRef]] = {}
    for rtype, rname, body in found:
        spec = by_type.get(rtype)
        if spec is None or spec.role != "tool" or spec.agent_ref is None:
            continue
        ref = _str(body.get(spec.agent_ref)) or ""
        m = re.search(r"\$\{?([a-z0-9_]+)\.([A-Za-z0-9_-]+)\.", ref)
        if m:
            label = _str(body.get(spec.name_field)) or rname
            tools_for.setdefault(f"{m.group(1)}.{m.group(2)}", []).append(
                ToolRef(label, "function")
            )
    out = []
    for rtype, rname, body in found:
        spec = by_type.get(rtype)
        if spec is None or spec.role != "agent":
            continue
        pat = re.compile(rf'^\s*resource\s+"{re.escape(rtype)}"\s+"{re.escape(rname)}"')
        hit = next(
            ((i + 1, m.group(0)) for i, ln in enumerate(masked) if (m := pat.search(ln))), None
        )
        if hit is None:
            continue
        line, header = hit[0], hit[1].strip()
        address = f"{rtype}.{rname}"
        model = _str(body.get("foundation_model")) or "unknown"
        out.append(
            StaticFinding(
                kind="managed_cloud_agent",
                file=relpath,
                line_start=line,
                line_end=line,
                anchor=anchor_text(src, line, header),
                declared_name=address,
                framework=spec.framework,
                provider=spec.provider,
                model_id=model if "${" not in model else "unknown",
                tools=tuple(sorted(set(tools_for.get(address, [])), key=lambda t: t.name)),
                autonomy="triggered",
                signature=spec.id,
                notes=(f"name: {_str(body.get(spec.name_field)) or rname}",),
                config_sha256=digest(
                    "managed_cloud_agent", {"type": rtype, "name": rname, "body": body}, cred
                ),
            )
        )
    return out
