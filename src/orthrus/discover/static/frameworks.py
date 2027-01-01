"""K1 framework_agent matcher: one predicate for every framework (ADR-0010 O3).

Per-framework knowledge is data (``policy/surfaces/frameworks.yaml``); this module never names a
framework. A fix here applies to every language family at once.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

from orthrus.discover.static.finding import CredentialRef, StaticFinding, ToolRef, anchor_text
from orthrus.discover.static.ir import Call, ClassDef, FileIR, Value, under
from orthrus.discover.static.scope import Scope, ToolFactory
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
    handoff_keys: tuple[str, ...] = ()  # ADR-0021: bind like tool keys; entries are not tools
    model_arg_index: int | None = None  # ADR-0021: positional model string
    # ADR-0048 F15: (member path, tool name) of options the vendor documents as adding tools
    tool_options: tuple[tuple[str, str], ...] = ()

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
            handoff_keys=t("handoff_keys"),
            model_arg_index=e.get("model_arg_index"),
            tool_options=tuple((o["path"], o["tool"]) for o in e.get("tool_options", ())),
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
        if bare and not any(under(call.qualname, m) for m in sig.imports):
            continue
        return True
    return False


def subclass_of(sig: Signature, call: Call, ir: FileIR) -> ClassDef | None:
    """ADR-0043 F11a: the call constructs a class declared in this file whose base class,
    resolved through the file's imports, is one of the signature's constructors."""
    cls = ir.classes.get(call.callee)
    if cls is None:
        return None
    for written, qualname in cls.bases:
        if callee_matches(sig, replace(call, callee=written, qualname=qualname), ir.language):
            return cls
    return None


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


def _member(v: Value, path: str, call: Call, ir: FileIR) -> Value | None:
    """The value at a dotted member path, where a member written as ``local.Name`` is read from
    the object literal bound to ``local`` earlier in the same function (ADR-0048 F15)."""
    cur: Value | None = v
    for part in path.split("."):
        if cur is None:
            return None
        nxt = next((m for k, m in cur.members if k == part), None)
        if nxt is not None and not nxt.members and len(nxt.identifiers) == 1:
            base, _, attr = nxt.identifiers[0].rpartition(".")
            local = ir.local_object(call.scope, base, call.line_start) if base else None
            if local is not None and "." not in base:
                nxt = next((m for k, m in local.members if k == attr), nxt)
        cur = nxt
    return cur


def _filled(v: Value | None, empty: frozenset[str]) -> bool:
    """A tools value that is not empty: not ``[]``, and not a collection constructor called with
    no arguments and no elements (ADR-0048 F15)."""
    return v is not None and v.is_nonempty and not (v.bare_call and v.bare_call in empty)


def bound_tools(
    sig: Signature, call: Call, ir: FileIR, empty: frozenset[str] = frozenset()
) -> tuple[bool, tuple[ToolRef, ...]]:
    """Does this call bind tools under the signature, and which (names as declared)?
    ``empty``: the file language's collection constructors (ADR-0048 F15)."""
    found = False
    tools: list[ToolRef] = []
    for key in sig.tool_keys:
        v = call.keys.get(key)
        if v is not None and _filled(v, empty):
            found = True
            source = "mcp_server" if "mcp" in key.lower() else "function"
            tools += [ToolRef(n, source) for n in tool_names([v])]
    for key in sig.handoff_keys:
        v = call.keys.get(key)
        if v is not None and v.is_nonempty:
            found = True
    if sig.tool_arg_index is not None and len(call.args) > sig.tool_arg_index:
        v = call.args[sig.tool_arg_index]
        if _filled(v, empty) and (v.identifiers or v.strings or v.keys):
            found = True
            tools += [ToolRef(n, "function") for n in tool_names([v])]
    for path in sig.tool_paths:
        for v in (*call.args, *call.keys.values()):
            at = _member(v, path, call, ir)
            if at is not None and _filled(at, empty) and (at.identifiers or at.strings or at.keys):
                found = True
                tools += [ToolRef(n, "function") for n in tool_names([at])]
    for path, name in sig.tool_options:  # ADR-0048 F15: options documented as adding tools
        for v in (*call.args, *call.keys.values()):
            at = _member(v, path, call, ir)
            # a null literal reads as nothing: no names, strings, keys or members
            if (
                at is not None
                and _filled(at, empty)
                and (at.identifiers or at.strings or at.members)
            ):
                found = True
                tools.append(ToolRef(name, "builtin"))
    if sig.kind == "chain":
        for m in sig.chain_methods:
            v = call.chain_args.get(m)
            if m in call.chain and v is not None and _filled(v, empty):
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


def _factory_of(call: Call, factories: Sequence[ToolFactory]) -> ToolFactory | None:
    for fac in factories:
        want = fac.call.split(".")
        if _tail(call.callee, len(want)) == want or _tail(call.qualname, len(want)) == want:
            return fac
    return None


def _sole_identifier(v: Value | None) -> str | None:
    if v is None or len(v.identifiers) != 1 or v.strings:
        return None
    return v.identifiers[0].rsplit(".", 1)[-1]


def declared_name(fac: ToolFactory, call: Call) -> str | None:
    """The tool name a factory call declares (ADR-0021): its name key, its name argument, or
    the name of the function it wraps. None when the call does not spell it out literally."""
    if fac.name_key is not None:
        v = call.keys.get(fac.name_key)
        if v is not None and v.strings:
            return v.strings[0]
    if fac.name_arg is not None and len(call.args) > fac.name_arg:
        v = call.args[fac.name_arg]
        if v.strings and not v.identifiers:
            return v.strings[0]
    if fac.func_key is not None and (name := _sole_identifier(call.keys.get(fac.func_key))):
        return name
    if fac.func_arg is not None and len(call.args) > fac.func_arg:
        return _sole_identifier(call.args[fac.func_arg])
    return None


def resolve_tools(
    tools: tuple[ToolRef, ...], call: Call, ir: FileIR, factories: Sequence[ToolFactory]
) -> tuple[ToolRef, ...]:
    """Rename a tool reference to the name its factory declares (ADR-0021): a variable assigned
    from a listed factory in this file, or a function wrapped by a listed factory inside the
    agent's own call. A name with no factory, or with two different declared names, is kept."""
    assigned: dict[str, set[str]] = {}
    inline: dict[str, set[str]] = {}
    for c in ir.calls:
        fac = _factory_of(c, factories)
        name = declared_name(fac, c) if fac is not None else None
        if name is None:
            continue
        if c.assigned:
            assigned.setdefault(c.assigned.rsplit(".", 1)[-1], set()).add(name)
        if call.line_start <= c.line_start and c.line_end <= call.line_end:
            for v in (*c.args, *c.keys.values()):
                for ident in v.identifiers:
                    inline.setdefault(ident.rsplit(".", 1)[-1], set()).add(name)

    def one(t: ToolRef) -> ToolRef:
        for table in (inline, assigned):
            names = table.get(t.name)
            if names is not None and len(names) == 1:
                return ToolRef(next(iter(names)), t.source)
        return t

    return tuple(sorted({one(t) for t in tools}, key=lambda t: (t.name, t.source)))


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
    if sig.model_arg_index is not None and len(call.args) > sig.model_arg_index:
        v = call.args[sig.model_arg_index]
        if v.strings and not v.identifiers:
            return v.strings[0]
    return None


def callee_names(ir: FileIR) -> set[str]:
    """Every call's last segment in the file (each link of a fluent chain is its own call)."""
    return {c.last for c in ir.calls}


def detect_frameworks(
    ir: FileIR, lines: list[str], signatures: Sequence[Signature], scope: Scope
) -> list[StaticFinding]:
    """K1 findings for one file. Callers have already excluded test and vendored paths."""
    out: list[StaticFinding] = []
    claimed: set[tuple[int, int]] = set()
    unnamed = 0
    creds = tuple(CredentialRef(n, "env") for n in sorted(ir.env_reads) if scope.is_credential(n))
    host = scope.host_provider(ir.modules, callee_names(ir))
    url = scope.base_url(ir.calls)  # ADR-0050 rules 1 and 2
    for call in ir.calls:
        for sig in signatures:
            if sig.language != ir.language or not ir.imports_any(sig.imports):
                continue
            base: Call | None = None  # ADR-0043 F11a: the subclass's base-constructor call
            if sig.kind == "chain":
                if not chain_matches(sig, call):
                    continue
            elif not callee_matches(sig, call, ir.language):
                cls = subclass_of(sig, call, ir)
                if cls is None:
                    continue
                base = cls.base_call
            sites = (call,) if base is None else (call, base)
            if any(all(k not in c.keys for c in sites) for k in sig.required_keys):
                continue
            has_tools = False
            tools: tuple[ToolRef, ...] = ()
            for c in sites:
                found, refs = bound_tools(sig, c, ir, scope.empty_collections(ir.language))
                has_tools = has_tools or found
                tools = (*tools, *resolve_tools(refs, c, ir, scope.tool_factories))
            tools = tuple(sorted(set(tools), key=lambda t: (t.name, t.source)))
            if not has_tools and not all(builtins_on(sig, c) for c in sites):
                continue
            if not sig.implies_loop:
                continue
            span = (call.line_start, call.line_end)
            if span in claimed:
                break
            claimed.add(span)
            model = next((m for c in sites if (m := _model_string(sig, c))), None)
            provider = (
                url.provider
                or host
                or (scope.provider_for_model(model, base_url=url.present) if model else None)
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
