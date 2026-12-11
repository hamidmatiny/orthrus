"""K1 framework_agent matcher: one predicate for every framework (ADR-0010 O3).

Per-framework knowledge is data (``policy/surfaces/frameworks.yaml``); this module never names a
framework. A fix here applies to every language family at once.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from orthrus.discover.static.finding import CredentialRef, StaticFinding, ToolRef, anchor_text
from orthrus.discover.static.ir import Call, FileIR, Value
from orthrus.discover.static.scope import Scope
from orthrus.policy.loader import PolicySet

RESOLVING = frozenset({"python", "ts_js", "go", "java"})  # languages whose imports name symbols
_SPLIT = re.compile(r"[./]")


@dataclass(frozen=True)
class Signature:
    id: str
    language: str
    framework: str
    kind: str  # constructor | chain (raw SDK loops: raw_sdk.py, ADR-0015)
    imports: tuple[str, ...]
    constructors: tuple[str, ...]
    chain_methods: tuple[str, ...] = ()
    tool_keys: tuple[str, ...] = ()
    required_keys: tuple[str, ...] = ()
    tool_arg_index: int | None = None
    tool_method_decorators: tuple[str, ...] = ()
    tool_registration_calls: tuple[str, ...] = ()
    model_keys: tuple[str, ...] = ()
    implies_loop: bool = False
    builtin_actions: bool = False
    provider: str | None = None
    tool_paths: tuple[str, ...] = ()  # ADR-0019: member paths inside an options argument
    builtin_off: tuple[str, ...] = ()  # ADR-0019: all literally true turns built-ins off

    @classmethod
    def from_entry(cls, e: Mapping[str, Any]) -> Signature:

        def t(k: str) -> tuple[Any, ...]:
            return tuple(e.get(k, ()))

        return cls(
            id=e["id"],
            language=e["language"],
            framework=e["framework"],
            kind=e["kind"],
            imports=t("imports"),
            constructors=t("constructors"),
            chain_methods=t("chain_methods"),
            tool_keys=t("tool_keys"),
            required_keys=t("required_keys"),
            tool_arg_index=e.get("tool_arg_index"),
            tool_method_decorators=t("tool_method_decorators"),
            tool_registration_calls=t("tool_registration_calls"),
            model_keys=t("model_keys"),
            implies_loop=bool(e.get("implies_loop", False)),
            builtin_actions=bool(e.get("builtin_actions", False)),
            provider=e.get("provider"),
            tool_paths=t("tool_paths"),
            builtin_off=t("builtin_off"),
        )


def load_signatures(policy: PolicySet) -> tuple[Signature, ...]:
    return tuple(Signature.from_entry(e) for e in policy.get("surfaces/frameworks.yaml").entries)


def _tail(name: str, n: int) -> list[str]:
    return [p for p in _SPLIT.split(name) if p][-n:]


def callee_matches(sig: Signature, call: Call, language: str) -> bool:
    for ctor in sig.constructors:
        want = ctor.split(".")
        if _tail(call.qualname, len(want)) != want and _tail(call.callee, len(want)) != want:
            continue
        # A bare name must resolve to the framework's import, not a same-named local class.
        bare = len(want) == 1 and language in RESOLVING and sig.kind == "constructor"
        if bare and not any(
            call.qualname == f"{m}.{ctor}"
            or call.qualname.startswith(m + ".")
            or call.qualname.startswith(m + "/")
            for m in sig.imports
        ):
            continue
        return True
    return False


def chain_matches(sig: Signature, call: Call) -> bool:
    if not call.outermost or not call.chain:
        return False
    if sig.constructors:
        head = f"{call.chain_root}.{call.chain[0]}" if call.chain_root else call.chain[0]
        if not any(_tail(head, len(c.split("."))) == c.split(".") for c in sig.constructors):
            return False
    return any(
        m in call.chain and call.chain_args.get(m, Value(empty=True)).is_nonempty
        for m in sig.chain_methods
    )


def tool_names(values: Sequence[Value]) -> tuple[str, ...]:
    names: set[str] = set()
    for v in values:
        names.update(i.rsplit(".", 1)[-1] for i in v.identifiers)
        names.update(v.keys)
    return tuple(sorted(n for n in names if n))


def bound_tools(sig: Signature, call: Call, ir: FileIR) -> tuple[bool, tuple[ToolRef, ...]]:
    """Does this call bind tools under the signature, and which (names as declared)?"""
    found = False
    tools: list[ToolRef] = []
    for key in sig.tool_keys:
        v = call.keys.get(key)
        if v is not None and v.is_nonempty:
            found = True
            source = "mcp_server" if "mcp" in key.lower() else "function"
            tools += [ToolRef(n, source) for n in tool_names([v])]
    if sig.tool_arg_index is not None and len(call.args) > sig.tool_arg_index:
        v = call.args[sig.tool_arg_index]
        if v.is_nonempty and (v.identifiers or v.strings or v.keys):
            found = True
            tools += [ToolRef(n, "function") for n in tool_names([v])]
    for path in sig.tool_paths:
        for v in (*call.args, *call.keys.values()):
            at = v.member(path)
            if at is not None and at.is_nonempty and (at.identifiers or at.strings or at.keys):
                found = True
                tools += [ToolRef(n, "function") for n in tool_names([at])]
    if sig.kind == "chain":
        for m in sig.chain_methods:
            v = call.chain_args.get(m)
            if m in call.chain and v is not None and v.is_nonempty:
                found = True
                tools += [ToolRef(n, "function") for n in tool_names([v])]
    if sig.tool_method_decorators and call.assigned:
        wanted = {f"{call.assigned}.{d}" for d in sig.tool_method_decorators}
        for d in ir.decorators:
            if d.name in wanted:
                found = True
                tools.append(ToolRef(d.target, "function"))
    for reg in sig.tool_registration_calls:
        want = reg.split(".")
        if any(_tail(c.callee, len(want)) == want for c in ir.calls):
            found = True
    return found, tuple(sorted(set(tools), key=lambda t: (t.name, t.source)))


def builtins_on(sig: Signature, call: Call) -> bool:
    """Built-in actions count unless one argument literally sets every ``builtin_off`` path to
    true (ADR-0019). An options value the matcher cannot read leaves them on (the default)."""
    if not sig.builtin_actions:
        return False
    if not sig.builtin_off:
        return True
    return not any(
        all((m := v.member(p)) is not None and m.truth is True for p in sig.builtin_off)
        for v in call.args
    )


def _model_string(sig: Signature, call: Call) -> str | None:
    for key in sig.model_keys:
        v = call.keys.get(key) or call.chain_args.get(key)
        if v is not None and v.strings:
            return v.strings[0]
    return None


def detect_frameworks(
    ir: FileIR, lines: list[str], signatures: Sequence[Signature], scope: Scope
) -> list[StaticFinding]:
    """K1 findings for one file. Callers have already excluded test and vendored paths."""
    out: list[StaticFinding] = []
    claimed: set[tuple[int, int]] = set()
    unnamed = 0
    creds = tuple(CredentialRef(n, "env") for n in sorted(ir.env_reads) if scope.is_credential(n))
    for call in ir.calls:
        for sig in signatures:
            if sig.language != ir.language or not ir.imports_any(sig.imports):
                continue
            if sig.kind == "chain":
                if not chain_matches(sig, call):
                    continue
            elif not callee_matches(sig, call, ir.language):
                continue
            if any(k not in call.keys for k in sig.required_keys):
                continue
            has_tools, tools = bound_tools(sig, call, ir)
            if not has_tools and not builtins_on(sig, call):
                continue
            if not sig.implies_loop:
                continue
            span = (call.line_start, call.line_end)
            if span in claimed:
                break
            claimed.add(span)
            model = _model_string(sig, call)
            provider = (
                (scope.provider_for_model(model) if model else None)
                or sig.provider
                or scope.provider_for_module(ir.modules)
                or "unknown"
            )
            name = call.name_value() or call.assigned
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
                    framework=sig.framework,
                    provider=provider,
                    model_id=model or "unknown",
                    tools=tools,
                    credentials=creds,
                    signature=sig.id,
                )
            )
            break
    return out
