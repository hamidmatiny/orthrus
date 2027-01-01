"""ADR-0044 F17: the loop events of a Python file (see ``ir.FlowEvent``).

Each function's outermost loop statements (and the module's) are read, nested loops included.
Nested functions and classes are read as their own functions. Only syntax is read.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

from orthrus.discover.static.ir import FileIR, FlowEvent, Key, LoopFlow

SELECT_WORDS = frozenset({"name", "action", "type"})
ADD_METHODS = frozenset({"append", "push", "add", "extend", "insert", "addAll", "unshift"})
LOOKUP_METHODS = frozenset({"get", "getMethod", "getDeclaredMethod", "MethodByName"})
_WORD = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+")


def words(name: str) -> set[str]:
    """``getFunctionName`` -> get, function, name; ``action_name`` -> action, name."""
    return {w.lower() for part in name.split("_") for w in _WORD.findall(part)}


def selects(name: str) -> bool:
    """Rule 5: a key, member or getter whose name holds the word name, action or type."""
    return bool(words(name) & SELECT_WORDS)


def is_role(name: str) -> bool:
    """Rule 1c: a role key or field, or a role constant (a part ending in role or Role)."""
    return any(p.endswith(("role", "Role")) for p in name.split("."))


def dotted(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = dotted(node.value)
        return f"{base}.{node.attr}" if base else None
    return None


@dataclass
class Info:
    reads: set[str] = field(default_factory=set)
    sel: set[str] = field(default_factory=set)
    inner: list[int] = field(default_factory=list)
    lookups: list[Key] = field(default_factory=list)
    role: bool = False

    def merge(self, other: Info) -> Info:
        self.reads |= other.reads
        self.sel |= other.sel
        self.inner += other.inner
        self.lookups += other.lookups
        self.role = self.role or other.role
        return self

    def key(self) -> Key:
        return tuple(sorted(self.reads)), tuple(sorted(self.sel)), tuple(self.inner)


def _root(node: ast.AST) -> str | None:
    """The dotted name at the root of a member, index or call chain (``msg.content[0]`` ->
    ``msg.content``)."""
    while not isinstance(node, ast.Name | ast.Attribute) or dotted(node) is None:
        if isinstance(node, ast.Attribute | ast.Subscript):
            node = node.value
        elif isinstance(node, ast.Call):
            node = node.func
        else:
            return None
    return dotted(node)


def _literal(node: ast.AST) -> str | None:
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


class Emitter:
    """The events of one loop, shared by the Python and tree-sitter readers."""

    def __init__(self) -> None:
        self.events: list[FlowEvent] = []
        self.conds: list[Info] = []

    def _cond(self) -> Key:
        reads: set[str] = set()
        sel: set[str] = set()
        inner: list[int] = []
        for c in self.conds:
            reads |= c.reads
            sel |= c.sel
            inner += c.inner
        return tuple(sorted(reads)), tuple(sorted(sel)), tuple(inner)

    def _emit(self, kind: str, node: Any, info: Info, **kw: object) -> int:
        eid = len(self.events)
        cr, cs, ci = self._cond()
        self.events.append(
            FlowEvent(
                id=eid,
                kind=kind,
                line=getattr(node, "lineno", 0),
                line_end=getattr(node, "end_lineno", 0) or 0,
                reads=tuple(sorted(info.reads)),
                sel=tuple(sorted(info.sel)),
                inner=tuple(info.inner),
                lookups=tuple(info.lookups),
                role=info.role,
                cond_reads=cr,
                cond_sel=cs,
                cond_inner=ci,
                **kw,  # type: ignore[arg-type]
            )
        )
        return eid

    def set_targets(self, eid: int, targets: tuple[str, ...]) -> None:
        e = self.events[eid]
        self.events[eid] = FlowEvent(**{**e.__dict__, "targets": targets})

    def branch(self, test: Info, *bodies: Any) -> None:
        self.conds.append(test)
        for b in bodies:
            start = len(self.events)
            self.body(b)
            if self.leaves(b):
                self.seal(start)
        self.conds.pop()

    def seal(self, start: int) -> None:
        """Rule 3: a body that ends by leaving the function (return, raise or throw) hands none of
        the values it assigns to the code after it. They are renamed inside the body, from the
        event that assigns each one on."""
        renamed: dict[str, str] = {}
        for i in range(start, len(self.events)):
            e = self.events[i]
            fields = {
                "reads": _renamed(e.reads, renamed),
                "sel": _renamed(e.sel, renamed),
                "cond_reads": _renamed(e.cond_reads, renamed),
                "cond_sel": _renamed(e.cond_sel, renamed),
                "lookups": tuple(
                    (_renamed(r, renamed), _renamed(s, renamed), inner) for r, s, inner in e.lookups
                ),
            }
            if e.kind != "add":
                for t in e.targets:
                    renamed[t] = f"{t}@{start}"
                fields["targets"] = tuple(renamed[t] for t in e.targets)
            self.events[i] = FlowEvent(**{**e.__dict__, **fields})

    def leaves(self, b: Any) -> bool:
        raise NotImplementedError

    def body(self, b: Any) -> None:
        raise NotImplementedError


def _renamed(names: tuple[str, ...], renamed: dict[str, str]) -> tuple[str, ...]:
    out = []
    for n in names:
        head, dot, rest = n.partition(".")
        out.append(renamed[head] + dot + rest if head in renamed else n)
    return tuple(sorted(out))


class _Loop(Emitter):
    # ---------------------------------------------------------------- expressions
    def expr(self, node: ast.AST | None) -> Info:
        if node is None:
            return Info()
        if isinstance(node, ast.Call):
            return self.call(node)
        if isinstance(node, ast.Name):
            return Info(reads={node.id}, role=is_role(node.id))
        if isinstance(node, ast.Attribute):
            d = dotted(node)
            if d is not None:
                info = Info(reads={d}, role=is_role(d))
                base = dotted(node.value)
                if base and selects(node.attr):
                    info.sel.add(base)
                return info
            info = self.expr(node.value)
            base = _root(node.value)
            if base and selects(node.attr):  # msg.content[0].type
                info.sel.add(base)
            return info
        if isinstance(node, ast.Subscript):
            info = self.expr(node.value)
            key = _literal(node.slice)
            base = dotted(node.value)
            if key is not None:
                if base and selects(key):
                    info.sel.add(base)
            elif not isinstance(node.slice, ast.Constant | ast.Slice):
                k = self.expr(node.slice)
                info.lookups.append(k.key())
                info.merge(Info(reads=k.reads, sel=k.sel, inner=k.inner, lookups=k.lookups))
            return info
        if isinstance(node, ast.Dict):
            info = Info(role=any(_literal(k) in ("role", "Role") for k in node.keys if k))
            for v in [*node.keys, *node.values]:
                if v is not None:
                    info.merge(self.expr(v))
            return info
        if isinstance(node, ast.Lambda | ast.Constant):
            return Info()
        info = Info()
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.expr | ast.comprehension | ast.keyword):
                info.merge(self.expr(child))
        return info

    def call(self, node: ast.Call) -> Info:
        own = Info()
        func = node.func
        callee = dotted(func) or ""
        last = func.attr if isinstance(func, ast.Attribute) else callee
        if isinstance(func, ast.Attribute):
            recv = self.expr(func.value)
            own.merge(recv)
            base = dotted(func.value)
            lit = _literal(node.args[0]) if node.args else None
            if base and (
                (lit is not None and selects(lit))
                or (not node.args and not node.keywords and selects(func.attr))
            ):
                own.sel.add(base)  # res.get("action_name"), result.getFunctionName()
            if not callee:
                callee = f"<expr>.{func.attr}"
        elif isinstance(func, ast.Name):
            own.reads.add(func.id)
        else:
            own.merge(self.expr(func))  # ACTIONS[name](...)
        args = [a.value if isinstance(a, ast.Starred) else a for a in node.args]
        arg_infos = [self.expr(a) for a in args]
        for kw in node.keywords:
            ki = self.expr(kw.value)
            if kw.arg in ("role", "Role"):
                ki.role = True
            own.merge(ki)
        for ai in arg_infos:
            own.merge(ai)
        key_at = 1 if callee == "getattr" else 0 if last in LOOKUP_METHODS else None
        if key_at is not None and len(args) > key_at and _literal(args[key_at]) is None:
            own.lookups.append(arg_infos[key_at].key())
        eid = self._emit("call", node, own, callee=callee)
        return Info(inner=[eid], role=own.role)

    # ---------------------------------------------------------------- statements
    def target_names(self, node: ast.AST) -> tuple[str, ...]:
        if isinstance(node, ast.Tuple | ast.List):
            return tuple(n for e in node.elts for n in self.target_names(e))
        if isinstance(node, ast.Starred):
            return self.target_names(node.value)
        d = dotted(node)
        return (d,) if d else ()

    def assign(self, stmt: ast.AST, targets: list[ast.AST], value: ast.AST | None) -> None:
        info = self.expr(value)
        names: list[str] = []
        for t in targets:
            if isinstance(t, ast.Subscript):  # d[k] = v adds v to d
                coll = dotted(t.value)
                if coll:
                    self._emit("add", stmt, info, targets=(coll,))
                continue
            names += self.target_names(t)
        if not names:
            return
        if isinstance(value, ast.Await):
            value = value.value
        if isinstance(value, ast.Call) and len(info.inner) == 1:
            self.set_targets(info.inner[0], tuple(names))
        self._emit("assign", stmt, info, targets=tuple(names))

    def body(self, b: Any) -> None:
        self.stmts(b)

    def leaves(self, b: Any) -> bool:
        return bool(b) and isinstance(b[-1], ast.Return | ast.Raise)

    def stmts(self, body: list[ast.stmt]) -> None:
        for s in body:
            self.stmt(s)

    def stmt(self, s: ast.stmt) -> None:
        if isinstance(s, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            return
        if isinstance(s, ast.Assign):
            self.assign(s, list(s.targets), s.value)
        elif isinstance(s, ast.AnnAssign):
            self.assign(s, [s.target], s.value)
        elif isinstance(s, ast.AugAssign):  # x += [...] rebuilds x with the value
            info = self.expr(s.value)
            names = self.target_names(s.target)
            info.reads |= set(names)
            if names:
                self._emit("assign", s, info, targets=names)
        elif isinstance(s, ast.Expr) and isinstance(s.value, ast.Call) and self.add(s, s.value):
            return
        elif isinstance(s, ast.For | ast.AsyncFor):
            it = self.expr(s.iter)
            names = self.target_names(s.target)
            if names:
                self._emit("assign", s, it, targets=names)
            self.stmts(s.body)
            self.stmts(s.orelse)
        elif isinstance(s, ast.While):  # a loop's own test is not a branch (rule 5b)
            self.expr(s.test)
            self.stmts(s.body)
            self.stmts(s.orelse)
        elif isinstance(s, ast.If):
            self.branch(self.expr(s.test), s.body, s.orelse)
        elif isinstance(s, ast.Match):
            subject = self.expr(s.subject)
            for case in s.cases:
                self.branch(subject, case.body)
        elif isinstance(s, ast.Try | ast.TryStar):
            self.stmts(s.body)
            for h in s.handlers:
                self.stmts(h.body)
            self.stmts(s.orelse)
            self.stmts(s.finalbody)
        elif isinstance(s, ast.With | ast.AsyncWith):
            for item in s.items:
                info = self.expr(item.context_expr)
                names = self.target_names(item.optional_vars) if item.optional_vars else ()
                if names:
                    self._emit("assign", s, info, targets=names)
            self.stmts(s.body)
        else:
            for child in ast.iter_child_nodes(s):
                if isinstance(child, ast.expr):
                    self.expr(child)

    def add(self, s: ast.stmt, call: ast.Call) -> bool:
        func = call.func
        if not (isinstance(func, ast.Attribute) and func.attr in ADD_METHODS):
            return False
        coll = dotted(func.value)
        if not coll or not call.args:
            return False
        info = Info()
        for a in call.args:
            info.merge(self.expr(a.value if isinstance(a, ast.Starred) else a))
        self._emit("add", s, info, targets=(coll,))
        return True


def _loops(body: list[ast.stmt]) -> Iterator[ast.stmt]:
    """The outermost loop statements of a body, not inside nested functions or classes."""
    for s in body:
        if isinstance(s, ast.For | ast.AsyncFor | ast.While):
            yield s
        elif isinstance(s, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            continue
        else:
            for name in ("body", "orelse", "finalbody", "handlers", "cases"):
                for child in getattr(s, name, []) or []:
                    if isinstance(child, ast.stmt):
                        yield from _loops([child])
                    elif hasattr(child, "body"):  # except handlers, match cases
                        yield from _loops(child.body)


def _functions(
    node: ast.AST, outer: int
) -> Iterator[tuple[ast.FunctionDef | ast.AsyncFunctionDef, int]]:
    for child in ast.iter_child_nodes(node):
        if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef):
            scope = outer or child.lineno
            yield child, scope
            yield from _functions(child, scope)
        else:
            yield from _functions(child, outer)


def loop_flows(tree: ast.Module, ir: FileIR) -> None:
    """Append one ``LoopFlow`` per outermost loop statement of each function and the module."""
    end = max([getattr(n, "end_lineno", 0) or 0 for n in tree.body] or [1])
    units: list[tuple[list[ast.stmt], int, str, int, int]] = [(tree.body, 0, "", 1, end)]
    for fn, scope in _functions(tree, 0):
        units.append((fn.body, scope, fn.name, fn.lineno, fn.end_lineno or fn.lineno))
    for body, scope, func, start, end in units:
        for loop in _loops(body):
            walker = _Loop()
            walker.stmt(loop)
            ir.loops.append(LoopFlow(scope, func, loop.lineno, start, end, tuple(walker.events)))
