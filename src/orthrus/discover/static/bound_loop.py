"""K1 tool loops over a tool-bound model handle (ADR-0027, fix F09).

A finding needs, at a call that uses a handle:
- **a handle:** the variable assigned from a ``binder`` call (``policy/surfaces/raw_sdks.yaml``)
  with a non-empty tool argument, in a file that imports one of the binder's modules. A handle
  assigned at module level is visible in every function of the file;
- **the model call:** a call where the handle is visible that uses it, as receiver or argument;
- **a loop:** the call sits in a syntactic loop;
- **feedback:** a ``feedback`` name written in the call's scope;
- **tool execution:** in the scope, or in a same-file helper the scope passes the collection or
  its map, a value drawn from the bound collection is called on (ADR-0027 O3).

Matcher logic names no tool, model or repository; binder names and feedback names are data.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from orthrus.discover.static.finding import CredentialRef, StaticFinding, anchor_text
from orthrus.discover.static.frameworks import callee_names
from orthrus.discover.static.ir import Call, FileIR, Value
from orthrus.discover.static.raw_sdk import POLICY, fold
from orthrus.discover.static.scope import Scope
from orthrus.policy.loader import PolicySet

MAP_DRAWS = frozenset({"key"})  # a name-keyed map is looked up with a non-literal key
COLLECTION_DRAWS = frozenset({"key", "index", "name"})  # the collection is indexed or searched


@dataclass(frozen=True)
class Binder:
    id: str
    language: str
    framework: str
    imports: tuple[str, ...]
    methods: frozenset[str]


@dataclass(frozen=True)
class BoundRules:
    binders: tuple[Binder, ...]
    feedback: frozenset[str]  # folded


def load_bound(policy: PolicySet) -> BoundRules:
    entries = policy.get(POLICY).entries
    return BoundRules(
        binders=tuple(
            Binder(
                e["id"], e["language"], e["framework"], tuple(e["imports"]), frozenset(e["methods"])
            )
            for e in entries
            if e["type"] == "binder"
        ),
        feedback=frozenset(fold(n) for e in entries if e["type"] == "feedback" for n in e["names"]),
    )


@dataclass(frozen=True)
class Handle:
    name: str
    scope: int  # 0: module level, visible in every function
    binder: Binder
    collection: tuple[str, ...]  # the names the tool argument contains


def _tool_argument(call: Call) -> Value | None:
    return call.args[0] if call.args else call.keys.get("tools")


def handles(ir: FileIR, rules: BoundRules) -> list[Handle]:
    binders = [b for b in rules.binders if b.language == ir.language and ir.imports_any(b.imports)]
    out = []
    for call in ir.calls:
        binder = next((b for b in binders if call.last in b.methods), None)
        arg = _tool_argument(call) if binder else None
        if binder is None or arg is None or arg.empty or not call.assigned:
            continue
        out.append(Handle(call.assigned, call.scope, binder, arg.contains))
    return out


def _values(call: Call) -> Iterable[Value]:
    yield from call.args
    yield from call.keys.values()


def uses(call: Call, handle: Handle) -> bool:
    """The call is made on the handle, or passes it on (ADR-0027 O1)."""
    if handle.scope not in (0, call.scope):
        return False
    path = call.path()
    if len(path) > 1 and path[0] == handle.name:
        return True
    return any(v.ref == handle.name for v in _values(call))


def related(ir: FileIR, names: Iterable[str], scopes: frozenset[int]) -> frozenset[str]:
    """The collection's names plus one assignment either way, in the scopes or at module level."""
    base = set(names)
    out = set(base)
    for a in ir.aliases:
        if a.scope in scopes or a.scope == 0:
            if base & set(a.sources):
                out.add(a.target)
            if a.target in base:
                out.update(a.sources)
    return frozenset(out)


def _bound_params(call: Call, ir: FileIR) -> list[tuple[str, str, Value]]:
    """(helper, parameter, argument) for a call to a function defined in the same file."""
    fn = ir.functions.get(call.last)
    if fn is None or fn.scope == call.scope:  # a nested function is part of the scope already
        return []
    out = [(fn.name, p, v) for p, v in zip(fn.params, call.args, strict=False)]
    out += [(fn.name, k, v) for k, v in call.keys.items() if k in fn.keywords]
    return out


def executes(ir: FileIR, scopes: frozenset[int], collection: Iterable[str]) -> bool:
    """A value drawn from the bound collection is called on, in the scopes or one same-file
    helper deep (ADR-0027 O3)."""
    names = related(ir, collection, scopes)
    maps = frozenset(
        m.target for m in ir.name_maps if m.source in names and m.scope in scopes | {0}
    )

    def drawn(base: str, how: str) -> bool:
        return (base in maps and how in MAP_DRAWS) or (base in names and how in COLLECTION_DRAWS)

    if any(d.scope in scopes and drawn(d.base, d.how) for d in ir.draws):
        return True
    for call in ir.calls:
        if call.scope not in scopes:
            continue
        for helper, param, value in _bound_params(call, ir):
            hows = (
                MAP_DRAWS if value.ref in maps else COLLECTION_DRAWS if value.ref in names else None
            )
            if hows and any(
                d.func == helper and d.base == param and d.how in hows for d in ir.draws
            ):
                return True
    return False


def has_feedback(ir: FileIR, scopes: frozenset[int], rules: BoundRules) -> bool:
    return any(fold(n) in rules.feedback for s in scopes for n in ir.scope_names.get(s, ()))


def detect_bound_loops(
    ir: FileIR,
    lines: list[str],
    rules: BoundRules,
    scope: Scope,
    claimed: Sequence[tuple[int, int]] = (),
) -> list[StaticFinding]:
    """Bound-model tool-loop findings for one file; ``claimed`` spans already hold a K1 finding."""
    found = handles(ir, rules)
    if not found:
        return []
    out: list[StaticFinding] = []
    taken = set(claimed)
    creds = tuple(CredentialRef(n, "env") for n in sorted(ir.env_reads) if scope.is_credential(n))
    host = scope.host_provider(ir.modules, callee_names(ir))  # ADR-0021
    unnamed = 0
    for call in ir.calls:
        span = (call.line_start, call.line_end)
        if not call.in_loop or span in taken:
            continue
        scopes = frozenset({call.scope})
        handle = next(
            (
                h
                for h in found
                if uses(call, h)
                and has_feedback(ir, scopes, rules)
                and executes(ir, scopes, h.collection)
            ),
            None,
        )
        if handle is None:
            continue
        taken.add(span)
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
                framework=handle.binder.framework,
                provider=host or "unknown",
                credentials=creds,
                signature=handle.binder.id,
            )
        )
    return out
