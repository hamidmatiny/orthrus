"""K1 hand-written tool loops recognised from the K1 definition (ADR-0044, fix F17).

Inside one loop statement of one function (``ir.LoopFlow``):

1. a model call ``R``: a raw-SDK call signature, a tool list on the call, or a conversation
   (rule 3's) that holds chat messages (an item with a message role, or built by a call into an
   imported LLM-SDK module);
2. a value taken from ``R``'s result reaches another call ``E``, the executor;
3. ``E``'s return value, or a value built from it, is added to a conversation ``C`` (append,
   push, add, extend, or ``C`` rebuilt with it), and ``C`` reaches ``R``'s arguments;
4. what goes back is ``E``'s return value: a caught exception or ``R``'s own reply does not count;
5. the reply chooses the code: ``E`` depends on a selector, a value read from ``R``'s result under
   a name, action or type field, by a lookup, a branch or as ``E``'s own argument. A call that
   passes rule 1's model-call test is never ``E``.

At most one finding per function, at ``R``; none in a function that already holds a K1 finding.
Names are data-flow positions, never tool, framework or repository names.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from orthrus.discover.static.finding import CredentialRef, StaticFinding, anchor_text
from orthrus.discover.static.frameworks import callee_names
from orthrus.discover.static.ir import Call, FileIR, FlowEvent, LoopFlow, under
from orthrus.discover.static.raw_sdk import (
    RawRules,
    RawSdk,
    carries_tools,
    is_model_call,
    tools_bound,
)
from orthrus.discover.static.scope import Scope

TOOL_LOOP = "tool-result-loop"


def _hit(reads: Iterable[str], names: set[str]) -> bool:
    return any(r in names or any(r.startswith(n + ".") for n in names) for r in reads)


class _Loop:
    def __init__(self, flow: LoopFlow, ir: FileIR, rules: RawRules, sdks: Sequence[RawSdk]):
        self.flow = flow
        self.ir = ir
        self.rules = rules
        self.sdks = sdks
        self.events = flow.events
        self.by_id = {e.id: e for e in self.events}
        self.calls = [e for e in self.events if e.kind == "call"]
        index: dict[tuple[int, str], Call] = {}
        for c in ir.calls:
            index.setdefault((c.line_start, c.callee), c)
            index.setdefault((c.line_start, c.last), c)
        self.index = index
        imports = [p for s in sdks for p in s.imports]
        self.sdk_imports = tuple(imports)
        # spread() is a pure function of this loop's events; these two keys recur for every
        # (R, E) pair, so each fixpoint is computed once per loop
        self._from_call: dict[int, tuple[set[str], set[int]]] = {}
        self._from_name: dict[str, tuple[set[str], set[int]]] = {}

    # ---------------------------------------------------------------- data flow
    def spread(self, names: set[str], calls: set[int]) -> tuple[set[str], set[int]]:
        """Everything whose value is derived from ``names`` or the results of ``calls``."""
        names, calls = set(names), set(calls)
        changed = True
        while changed:
            changed = False
            for e in self.events:
                if e.kind == "call" and e.id in calls:
                    hit = True
                else:
                    hit = _hit(e.reads, names) or any(i in calls for i in e.inner)
                if not hit:
                    continue
                if e.kind == "call" and e.id not in calls:
                    calls.add(e.id)
                    changed = True
                new = set(e.targets) - names
                if new:
                    names |= new
                    changed = True
        return names, calls

    def call_of(self, e: FlowEvent) -> Call:
        found = self.index.get((e.line, e.callee)) or self.index.get(
            (e.line, e.callee.rsplit(".", 1)[-1])
        )
        return found or Call(e.callee, e.callee, e.line, e.line_end or e.line)

    def sdk_built(self, e: FlowEvent, seen: frozenset[int] = frozenset()) -> bool:
        """The value is, or holds, a call into an imported LLM-SDK module."""
        for i in e.inner:
            if i in seen:
                continue
            c = self.by_id[i]
            q = self.call_of(c).qualname
            if any(q == p or under(q, p) for p in self.sdk_imports) or c.role:
                return True
            if self.sdk_built(c, seen | {i}):
                return True
        return False

    def chat(self, coll: str) -> bool:
        """Rule 1c: an item added to ``coll`` (or ``coll`` rebuilt) carries a message role."""
        return any(
            coll in e.targets
            and (e.kind == "add" or self.rebuilds(e, coll))
            and (e.role or self.sdk_built(e))
            for e in self.events
        )

    def rebuilds(self, e: FlowEvent, coll: str, seen: frozenset[int] = frozenset()) -> bool:
        """``coll`` is assigned a value that reads ``coll`` itself (``C = C + [x]``,
        ``C = append(C, x)``, ``C = [...C, x]``)."""
        if e.kind != "assign" or coll not in e.targets:
            return False
        return coll in e.reads or self._reads_in(e.inner, coll, seen)

    def _reads_in(self, ids: Iterable[int], name: str, seen: frozenset[int]) -> bool:
        for i in ids:
            if i in seen:
                continue
            c = self.by_id[i]
            if name in c.reads or self._reads_in(c.inner, name, seen | {i}):
                return True
        return False

    def sdk_of(self, e: FlowEvent) -> RawSdk | None:
        call = self.call_of(e)
        return next((s for s in self.sdks if is_model_call(s, call)), None)

    def is_model(self, e: FlowEvent) -> bool:
        """Rule 1 (a) or (b); for an executor also (c): its arguments carry chat messages."""
        if self.sdk_of(e) is not None or carries_tools(self.call_of(e), self.rules):
            return True
        chats = {c for x in self.events for c in x.targets if x.kind == "add" and self.chat(c)}
        return e.role or self.sdk_built(e) or _hit(e.reads, chats)

    def from_call(self, eid: int) -> tuple[set[str], set[int]]:
        """``spread(set(), {eid})``, computed once per loop."""
        if eid not in self._from_call:
            self._from_call[eid] = self.spread(set(), {eid})
        return self._from_call[eid]

    def reaches(self, coll: str, r: FlowEvent) -> bool:
        if coll not in self._from_name:
            self._from_name[coll] = self.spread({coll}, set())
        names, calls = self._from_name[coll]
        return _hit(r.reads, names) or any(i in calls for i in r.inner)

    def returns_to(self, e: FlowEvent, r: FlowEvent) -> list[str]:
        """Rule 3: every collection ``E``'s result is added to that reaches ``R``, in order; rule
        1 then asks which of them is the conversation."""
        names, calls = self.from_call(e.id)
        out: list[str] = []
        for a in self.events:
            if not a.targets or a.id == e.id:
                continue
            coll = a.targets[0]
            adds = a.kind == "add" or self.rebuilds(a, coll)
            if not adds or not (_hit(a.reads, names - {coll}) or any(i in calls for i in a.inner)):
                continue
            if coll not in out and self.reaches(coll, r):
                out.append(coll)
        return out

    def selected(self, e: FlowEvent, taint: set[str], sel: tuple[set[str], set[int]]) -> bool:
        """Rule 5 (a) lookup, (b) branch, (c) registry."""
        if self.is_model(e):  # an executor that is itself a model call does not count
            return False
        s_names, s_calls = sel
        handles, h_calls = self.handles(taint, sel)

        def keyed(keys: Iterable[tuple[tuple[str, ...], tuple[str, ...], tuple[int, ...]]]) -> bool:
            return any(
                _hit(r, s_names) or _hit(s, taint) or any(i in s_calls for i in inner)
                for r, s, inner in keys
            )

        lookup = keyed(e.lookups) or _hit(e.reads, handles) or any(i in h_calls for i in e.inner)
        branch = (
            _hit(e.cond_reads, s_names)
            or _hit(e.cond_sel, taint)
            or any(i in s_calls for i in e.cond_inner)
        )
        registry = (
            _hit(e.reads, s_names) or any(i in s_calls for i in e.inner) or _hit(e.sel, taint)
        )
        return lookup or branch or registry

    def selectors(self, taint: set[str]) -> tuple[set[str], set[int]]:
        """Values read from ``R``'s result under a name, action or type field, and values derived
        from them through assignments and calls."""
        names: set[str] = set()
        calls: set[int] = set()
        for e in self.events:
            if e.kind != "add" and _hit(e.sel, taint):
                names |= set(e.targets)
                if e.kind == "call":
                    calls.add(e.id)
        return self._spread_no_adds(names, calls)

    def handles(self, taint: set[str], sel: tuple[set[str], set[int]]) -> tuple[set[str], set[int]]:
        """Values looked up with a selector (rule 5a)."""
        s_names, s_calls = sel
        names: set[str] = set()
        calls: set[int] = set()
        for e in self.events:
            if e.kind == "add":
                continue
            if any(
                _hit(r, s_names) or _hit(s, taint) or any(i in s_calls for i in inner)
                for r, s, inner in e.lookups
            ):
                names |= set(e.targets)
                if e.kind == "call":
                    calls.add(e.id)
        return self._spread_no_adds(names, calls)

    def _spread_no_adds(self, names: set[str], calls: set[int]) -> tuple[set[str], set[int]]:
        changed = True
        while changed:
            changed = False
            for e in self.events:
                if e.kind == "add":
                    continue
                if not (
                    (e.kind == "call" and e.id in calls)
                    or _hit(e.reads, names)
                    or any(i in calls for i in e.inner)
                ):
                    continue
                if e.kind == "call" and e.id not in calls:
                    calls.add(e.id)
                    changed = True
                if set(e.targets) - names:
                    names |= set(e.targets)
                    changed = True
        return names, calls

    # ---------------------------------------------------------------- the rule
    def model_call(self) -> FlowEvent | None:
        """The first call ``R`` of the loop for which rules 1 to 5 hold."""
        for r in self.calls:
            taint, t_calls = self.from_call(r.id)
            sel = self.selectors(taint)
            for e in self.calls:
                if e.id == r.id or e.id not in t_calls:
                    continue  # rule 2: a value from R's result reaches E
                colls = self.returns_to(e, r)
                rule1 = (
                    self.sdk_of(r) is not None
                    or carries_tools(self.call_of(r), self.rules)
                    or any(self.chat(c) for c in colls)
                )
                if colls and rule1 and self.selected(e, taint, sel):
                    return r
        return None


def detect_tool_loops(
    ir: FileIR,
    lines: list[str],
    rules: RawRules,
    scope: Scope,
    claimed: Sequence[tuple[int, int]] = (),
) -> list[StaticFinding]:
    """ADR-0044 F17 findings for one file."""
    out: list[StaticFinding] = []
    creds = tuple(CredentialRef(n, "env") for n in sorted(ir.env_reads) if scope.is_credential(n))
    host = scope.host_provider(ir.modules, callee_names(ir))
    url = scope.base_url(ir.calls)  # ADR-0050 rules 1 and 2
    sdks = [s for s in rules.sdks if s.language == ir.language and ir.imports_any(s.imports)]
    done: set[tuple[int, int]] = set()
    unnamed = 0
    for flow in ir.loops:
        span = (flow.func_start, flow.func_end)
        if span in done:
            continue
        if any(flow.func_start <= a <= flow.func_end for a, _ in claimed):
            continue  # the function already holds a K1 finding
        loop = _Loop(flow, ir, rules, sdks)
        r = loop.model_call()
        if r is None:
            continue
        done.add(span)
        call = loop.call_of(r)
        sdk = loop.sdk_of(r)
        v = call.keys.get("model") or call.keys.get("Model")
        model = v.strings[0] if v is not None and v.strings else None
        if not call.assigned:
            unnamed += 1
        out.append(
            StaticFinding(
                kind="framework_agent",
                file=ir.path,
                line_start=call.line_start,
                line_end=call.line_end,
                anchor=anchor_text(lines, call.line_start, call.anchor_token()),
                declared_name=call.assigned or f"{call.last}#{unnamed}",
                framework="custom",
                provider=url.provider
                or host
                or (scope.provider_for_model(model, base_url=url.present) if model else None)
                or (sdk.provider if sdk else None)
                or "unknown",
                model_id=model or "unknown",
                tools=tools_bound(call, ir, rules)[1],
                credentials=creds,
                signature=TOOL_LOOP,
            )
        )
    return out
