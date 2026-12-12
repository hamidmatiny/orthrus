"""K1 raw SDK tool-use loops: one matcher for every language and SDK (ADR-0002 K1, ADR-0015).

A finding needs, in one scope (the outermost function or method around the call):
- a model API call of an SDK the file imports (``policy/surfaces/raw_sdks.yaml``, type ``sdk``);
- inside a loop;
- tools bound to the request: a tool key on the call, or in that scope a call carrying a tool key,
  a tool-builder method with an argument, or an object/struct literal with a tool key;
- feedback: the scope reads the tools the model chose or sends their results back (type
  ``feedback`` names, folded for case and underscores).

Per-SDK knowledge is data; this module names no SDK.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from orthrus.discover.static.finding import CredentialRef, StaticFinding, ToolRef, anchor_text
from orthrus.discover.static.frameworks import callee_names, tool_names
from orthrus.discover.static.ir import Call, FileIR
from orthrus.discover.static.scope import Scope
from orthrus.policy.loader import PolicySet

POLICY = "surfaces/raw_sdks.yaml"


def fold(name: str) -> str:
    """ADR-0015 O3: ``tool_calls``, ``toolCalls``, ``ToolCalls`` and ``TOOL_CALLS`` are one name."""
    return name.replace("_", "").lower()


@dataclass(frozen=True)
class RawSdk:
    id: str
    language: str
    framework: str
    provider: str
    imports: tuple[str, ...]
    calls: tuple[tuple[str, ...], ...]


@dataclass(frozen=True)
class RawRules:
    sdks: tuple[RawSdk, ...]
    tool_keys: frozenset[str]  # folded
    tool_methods: frozenset[str]  # folded
    feedback: frozenset[str]  # folded


def load_raw(policy: PolicySet) -> RawRules:
    entries = policy.get(POLICY).entries
    sdks = tuple(
        RawSdk(
            id=e["id"],
            language=e["language"],
            framework=e["framework"],
            provider=e["provider"],
            imports=tuple(e["imports"]),
            calls=tuple(tuple(c.split(".")) for c in e["calls"]),
        )
        for e in entries
        if e["type"] == "sdk"
    )
    return RawRules(
        sdks=sdks,
        tool_keys=frozenset(fold(e["name"]) for e in entries if e["type"] == "tool_key"),
        tool_methods=frozenset(fold(e["name"]) for e in entries if e["type"] == "tool_method"),
        feedback=frozenset(fold(n) for e in entries if e["type"] == "feedback" for n in e["names"]),
    )


def is_model_call(sdk: RawSdk, call: Call) -> bool:
    paths = {call.path(), tuple(p for p in call.qualname.split(".") if p)}
    return any(p[-len(shape) :] == shape for shape in sdk.calls for p in paths)


def _call_tool_keys(call: Call, rules: RawRules) -> list[str]:
    return [k for k, v in call.keys.items() if fold(k) in rules.tool_keys and v.is_nonempty]


def tools_bound(call: Call, ir: FileIR, rules: RawRules) -> tuple[bool, tuple[ToolRef, ...]]:
    """Tools on the call itself (with their names), else anywhere in the call's scope."""
    keys = _call_tool_keys(call, rules)
    if keys:
        names = tool_names([call.keys[k] for k in keys])
        return True, tuple(ToolRef(n, "function") for n in names)
    for other in ir.calls:
        if other.scope != call.scope:
            continue
        if _call_tool_keys(other, rules):
            return True, ()
        if fold(other.last) in rules.tool_methods and any(a.is_nonempty for a in other.args):
            return True, ()
    literal_keys = {fold(k) for k in ir.scope_keys.get(call.scope, set())}
    return bool(literal_keys & rules.tool_keys), ()


def has_feedback(call: Call, ir: FileIR, rules: RawRules) -> bool:
    return any(fold(n) in rules.feedback for n in ir.scope_names.get(call.scope, set()))


def detect_raw_loops(
    ir: FileIR,
    lines: list[str],
    rules: RawRules,
    scope: Scope,
    claimed: Sequence[tuple[int, int]] = (),
) -> list[StaticFinding]:
    """Raw SDK tool-loop findings for one file; ``claimed`` spans already hold a K1 finding."""
    out: list[StaticFinding] = []
    taken = set(claimed)
    creds = tuple(CredentialRef(n, "env") for n in sorted(ir.env_reads) if scope.is_credential(n))
    unnamed = 0
    host = scope.host_provider(ir.modules, callee_names(ir))  # ADR-0021
    sdks = [s for s in rules.sdks if s.language == ir.language and ir.imports_any(s.imports)]
    for call in ir.calls:
        if not call.in_loop or (call.line_start, call.line_end) in taken:
            continue
        sdk = next((s for s in sdks if is_model_call(s, call)), None)
        if sdk is None:
            continue
        bound, tools = tools_bound(call, ir, rules)
        if not bound or not has_feedback(call, ir, rules):
            continue
        taken.add((call.line_start, call.line_end))
        model = None
        v = call.keys.get("model") or call.keys.get("Model")
        if v is not None and v.strings:
            model = v.strings[0]
        name = call.assigned
        if not name:
            unnamed += 1
            name = f"{call.last}#{unnamed}"
        out.append(
            StaticFinding(
                kind="framework_agent",
                file=ir.path,
                line_start=call.line_start,
                line_end=call.line_end,
                anchor=anchor_text(lines, call.line_start, call.anchor_token()),
                declared_name=name,
                framework=sdk.framework,
                provider=host
                or (scope.provider_for_model(model) if model else None)
                or sdk.provider,
                model_id=model or "unknown",
                tools=tools,
                credentials=creds,
                signature=sdk.id,
            )
        )
    return out
