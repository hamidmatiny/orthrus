"""K1 tool loops over a tool-bound model handle (ADR-0027, fix F09).

A finding needs, at a call that uses a handle:
- **a handle:** the variable assigned from a ``binder`` call (``policy/surfaces/raw_sdks.yaml``)
  with a non-empty tool argument, in a file that imports one of the binder's modules. A handle
  assigned at module level is visible in every function of the file;
- **the model call:** a call where the handle is visible that uses it, as receiver or argument;
- **a loop:** the call sits in a syntactic loop (F09a), or in a function registered as a node of
  a graph (``graph`` entries) that lies on a cycle of literal node names (F09b). For a node on a
  cycle, the scopes of every node function on that cycle count together, as one scope;
- **feedback:** a ``feedback`` name written in the call's scope, or in a same-file function the
  scope calls (F09c);
- **tool execution:** in the scope, or in a same-file helper the scope passes the collection or
  its map, a value drawn from the bound collection is called on (ADR-0027 O3).

F09c also counts a call in a loop to a same-file function whose body calls a binder on one of
its parameters as a call that uses a handle; the bound collection is what the call passes in that
parameter's position. Tool execution is required as everywhere else (ADR-0027 O4).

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
class GraphSpec:
    id: str
    language: str
    imports: tuple[str, ...]
    constructors: frozenset[str]
    nodes: frozenset[str]
    edges: frozenset[str]
    conditional: frozenset[str]


@dataclass(frozen=True)
class BoundRules:
    binders: tuple[Binder, ...]
    feedback: frozenset[str]  # folded
    graphs: tuple[GraphSpec, ...] = ()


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
        graphs=tuple(
            GraphSpec(
                e["id"],
                e["language"],
                tuple(e["imports"]),
                frozenset(e["constructors"]),
                frozenset(e["nodes"]),
                frozenset(e["edges"]),
                frozenset(e["conditional"]),
            )
            for e in entries
            if e["type"] == "graph"
        ),
    )


@dataclass(frozen=True)
class Handle:
    name: str
    scope: int  # 0: module level, visible in every function
    binder: Binder
    collection: tuple[str, ...]  # the names the tool argument contains


def _tool_argument(call: Call) -> Value | None:
    return call.args[0] if call.args else call.keys.get("tools")


def _binder_calls(ir: FileIR, rules: BoundRules) -> list[tuple[Call, Binder, Value]]:
    """Binder calls with a non-empty tool argument, in a file importing the binder's modules."""
    binders = [b for b in rules.binders if b.language == ir.language and ir.imports_any(b.imports)]
    out = []
    for call in ir.calls:
        binder = next((b for b in binders if call.last in b.methods), None)
        arg = _tool_argument(call) if binder else None
        if binder is not None and arg is not None and not arg.empty:
            out.append((call, binder, arg))
    return out


def handles(ir: FileIR, rules: BoundRules) -> list[Handle]:
    return [
        Handle(call.assigned, call.scope, binder, arg.contains)
        for call, binder, arg in _binder_calls(ir, rules)
        if call.assigned
    ]


def binding_helpers(ir: FileIR, rules: BoundRules) -> dict[str, tuple[str, Binder]]:
    """F09c: function name -> (the parameter it binds as tools, the binder)."""
    out: dict[str, tuple[str, Binder]] = {}
    for call, binder, arg in _binder_calls(ir, rules):
        fn = ir.functions.get(call.func)
        if fn is not None and arg.ref and arg.ref in fn.keywords:
            out.setdefault(fn.name, (arg.ref, binder))
    return out


def _passed(call: Call, ir: FileIR, param: str) -> Value | None:
    """The value a call passes in a same-file function's parameter, by position or keyword."""
    fn = ir.functions[call.last]
    if param in fn.params and fn.params.index(param) < len(call.args):
        return call.args[fn.params.index(param)]
    return call.keys.get(param)


def helper_handle(call: Call, ir: FileIR, helpers: dict[str, tuple[str, Binder]]) -> Handle | None:
    """F09c: a call to a function that binds tools on its parameter acts as the model call."""
    if call.last not in helpers or ir.functions[call.last].scope == call.scope:
        return None
    param, binder = helpers[call.last]
    value = _passed(call, ir, param)
    if value is None or value.empty:
        return None
    return Handle("", call.scope, binder, value.contains)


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


def with_helpers(ir: FileIR, scopes: frozenset[int]) -> frozenset[int]:
    """F09c: the scopes plus those of the same-file functions they call, one level deep."""
    called = {
        fn.scope
        for c in ir.calls
        if c.scope in scopes and (fn := ir.functions.get(c.last)) is not None
    }
    return scopes | called


def has_feedback(ir: FileIR, scopes: frozenset[int], rules: BoundRules) -> bool:
    return any(
        fold(n) in rules.feedback
        for s in sorted(with_helpers(ir, scopes))
        for n in ir.scope_names.get(s, ())
    )


# ---------------------------------------------------------------- F09b: graph cycles
def _strings(call: Call, i: int) -> tuple[str, ...]:
    return call.args[i].strings if i < len(call.args) else ()


def _node(call: Call) -> tuple[str, str] | None:
    """``add_node("name", fn)`` or ``add_node(fn)`` -> (node name, function name)."""
    if len(call.args) >= 2 and call.args[0].strings and call.args[1].ref:
        return call.args[0].strings[0], call.args[1].ref.rsplit(".", 1)[-1]
    if len(call.args) == 1 and call.args[0].ref:
        fn = call.args[0].ref.rsplit(".", 1)[-1]
        return fn, fn
    return None


def _targets(call: Call) -> tuple[str, ...]:
    """A conditional edge's possible targets: its path map, a list or a mapping's values."""
    path_map = call.args[2] if len(call.args) > 2 else None
    path_map = path_map or call.keys.get("path_map") or call.keys.get("pathMap")
    return (path_map.strings + path_map.values) if path_map is not None else ()


def _reach(succ: dict[str, set[str]], start: str) -> set[str]:
    seen: set[str] = set()
    stack = sorted(succ.get(start, ()))
    while stack:
        n = stack.pop()
        if n not in seen:
            seen.add(n)
            stack.extend(sorted(succ.get(n, ())))
    return seen


def cycle_scopes(ir: FileIR, rules: BoundRules) -> dict[str, frozenset[int]]:
    """Function name -> the scopes of every node function on its cycle (ADR-0027 O2(b)).

    Node and edge calls in a scope that constructs a graph form that scope's graph; a fluent
    chain's links are calls in the same scope."""
    out: dict[str, frozenset[int]] = {}
    specs = [g for g in rules.graphs if g.language == ir.language and ir.imports_any(g.imports)]
    for spec in specs:
        for s in sorted({c.scope for c in ir.calls if c.last in spec.constructors}):
            fn_of: dict[str, str] = {}
            succ: dict[str, set[str]] = {}
            for c in (c for c in ir.calls if c.scope == s):
                if c.last in spec.nodes and (node := _node(c)):
                    fn_of.setdefault(*node)
                elif c.last in spec.edges:
                    for a in _strings(c, 0):
                        succ.setdefault(a, set()).update(_strings(c, 1))
                elif c.last in spec.conditional:
                    for a in _strings(c, 0):
                        succ.setdefault(a, set()).update(_targets(c))
            reach = {n: _reach(succ, n) for n in sorted(fn_of)}
            for n in sorted(fn_of):
                if n not in reach[n]:
                    continue  # not on a cycle
                cycle = [m for m in sorted(fn_of) if m in reach[n] and n in reach.get(m, set())]
                fns = [fn_of[m] for m in cycle if fn_of[m] in ir.functions]
                if fn_of[n] in ir.functions:
                    pooled = frozenset(ir.functions[f].scope for f in fns)
                    out[fn_of[n]] = out.get(fn_of[n], frozenset()) | pooled
    return out


def detect_bound_loops(
    ir: FileIR,
    lines: list[str],
    rules: BoundRules,
    scope: Scope,
    claimed: Sequence[tuple[int, int]] = (),
) -> list[StaticFinding]:
    """Bound-model tool-loop findings for one file; ``claimed`` spans already hold a K1 finding."""
    found = handles(ir, rules)
    helpers = binding_helpers(ir, rules)
    if not found and not helpers:
        return []
    out: list[StaticFinding] = []
    taken = set(claimed)
    creds = tuple(CredentialRef(n, "env") for n in sorted(ir.env_reads) if scope.is_credential(n))
    host = scope.host_provider(ir.modules, callee_names(ir))  # ADR-0021
    url = scope.base_url(ir.calls)  # ADR-0050 rule 1
    unnamed = 0
    looped = cycle_scopes(ir, rules)
    for call in ir.calls:
        span = (call.line_start, call.line_end)
        if span in taken:
            continue
        contexts: list[frozenset[int]] = []
        if call.in_loop:
            contexts.append(frozenset({call.scope}))
        if call.func in looped:  # F09b: a node on a graph cycle
            contexts.append(looped[call.func])
        candidates = [(h, scopes) for scopes in contexts for h in found if uses(call, h)]
        via = helper_handle(call, ir, helpers) if call.in_loop else None
        if via is not None:  # F09c: the handle is bound inside the called helper
            candidates.append((via, frozenset({call.scope})))
        handle = next(
            (
                h
                for h, scopes in candidates
                if has_feedback(ir, scopes, rules) and executes(ir, scopes, h.collection)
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
                provider=url.provider or host or "unknown",
                credentials=creds,
                signature=handle.binder.id,
            )
        )
    return out
