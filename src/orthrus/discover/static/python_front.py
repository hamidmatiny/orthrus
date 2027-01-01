"""Python front-end: stdlib ``ast`` to the shared IR (ADR-0010 O2)."""

from __future__ import annotations

import ast
import re
from collections.abc import Iterator
from dataclasses import replace

from orthrus.discover.static.flow_python import loop_flows
from orthrus.discover.static.ir import (
    NAME_READS,
    Alias,
    ArrayBind,
    Call,
    ClassDef,
    Decorator,
    Dispatch,
    Draw,
    FileIR,
    FuncDef,
    NameMap,
    Value,
    resolve,
)

_LOOPS = (ast.For, ast.AsyncFor, ast.While)
_ENV_CALLS = ("os.getenv", "os.environ.get", "getenv", "environ.get")
_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}")  # string literals kept as scope names


def dotted(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = dotted(node.value)
        return f"{base}.{node.attr}" if base else None
    return None


def _bound_strings(node: ast.AST) -> tuple[str, ...]:
    """The strings a name is bound to by ``node``: a literal, or a call's literal arguments
    (``os.environ.get("BIN", "claude")``). ADR-0016."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return (node.value,)
    if isinstance(node, ast.Call):
        return tuple(
            a.value for a in node.args if isinstance(a, ast.Constant) and isinstance(a.value, str)
        )
    return ()


def contained(node: ast.AST) -> tuple[str, ...]:
    """ADR-0027 O3: the names a value written as a name, a list/tuple/set display, a spread, a
    conditional or a ``+`` of those contains. A call's result contains nothing."""
    if isinstance(node, ast.Starred):
        return contained(node.value)
    if isinstance(node, ast.List | ast.Tuple | ast.Set):
        return tuple(n for e in node.elts for n in contained(e))
    if isinstance(node, ast.IfExp):
        return contained(node.body) + contained(node.orelse)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return contained(node.left) + contained(node.right)
    name = dotted(node) if isinstance(node, ast.Name | ast.Attribute) else None
    return (name,) if name else ()


def _names_in(node: ast.AST) -> tuple[str, ...]:
    """The plain names read anywhere inside ``node``, in source order, once each."""
    seen: dict[str, None] = {}
    for n in ast.walk(node):
        if isinstance(n, ast.Name):
            seen.setdefault(n.id, None)
    return tuple(sorted(seen, key=lambda k: _first_pos(node, k)))


def _first_pos(node: ast.AST, name: str) -> tuple[int, int]:
    return min(
        (n.lineno, n.col_offset) for n in ast.walk(node) if isinstance(n, ast.Name) and n.id == name
    )


def _array_items(node: ast.AST) -> tuple[tuple[str, str], ...] | None:
    """ADR-0045 F12a: an array literal's items in order (string literals, and names spread into
    it or written in it); None when ``node`` is not a list or tuple display."""
    if not isinstance(node, ast.List | ast.Tuple):
        return None
    out: list[tuple[str, str]] = []
    for e in node.elts:
        inner = e.value if isinstance(e, ast.Starred) else e
        if isinstance(inner, ast.Constant) and isinstance(inner.value, str):
            out.append(("w", inner.value))
        elif (sub := _array_items(inner)) is not None:
            out += sub
        elif isinstance(inner, ast.Name):
            out.append(("n", inner.id))
    return tuple(out)


_ADDS = frozenset({"append", "extend", "insert", "push", "concat"})


def _arrays(own: list[ast.AST], ir: FileIR, scope: int, func: str) -> None:
    """ADR-0045 F12a: array bindings, additions and derived locals in one function body."""
    for n in own:
        if isinstance(n, ast.Assign | ast.AnnAssign) and n.value is not None:
            targets = n.targets if isinstance(n, ast.Assign) else [n.target]
            if len(targets) != 1 or not isinstance(targets[0], ast.Name):
                continue
            target = targets[0].id
            items = _array_items(n.value)
            if items is None:  # a local derived from names: a call on them, a join, a copy
                items = tuple(("n", k) for k in _names_in(n.value) if k != target)
            if items:
                ir.arrays.append(ArrayBind(scope, func, target, n.lineno, items))
        elif isinstance(n, ast.AugAssign) and isinstance(n.target, ast.Name):
            items = _array_items(n.value)
            if items:
                ir.arrays.append(ArrayBind(scope, func, n.target.id, n.lineno, items, False))
        elif (
            isinstance(n, ast.Call)
            and isinstance(n.func, ast.Attribute)
            and n.func.attr in _ADDS
            and isinstance(n.func.value, ast.Name)
        ):
            items = tuple(
                it
                for a in n.args
                for it in (
                    (("w", a.value),)
                    if isinstance(a, ast.Constant) and isinstance(a.value, str)
                    else (_array_items(a) or ())
                )
            )
            if items:
                ir.arrays.append(ArrayBind(scope, func, n.func.value.id, n.lineno, items, False))


def _argument(node: ast.AST) -> Value:
    ref = dotted(node) if isinstance(node, ast.Name | ast.Attribute) else None
    values = (
        tuple(
            v.value for v in node.values if isinstance(v, ast.Constant) and isinstance(v.value, str)
        )
        if isinstance(node, ast.Dict)
        else ()
    )
    return replace(value_of(node), ref=ref or "", contains=contained(node), values=values)


def _first_call(node: ast.Call) -> str | None:
    """ADR-0048 F15: a call chain's first call (``a.b().c()`` -> ``a.b``)."""
    func = node.func
    while isinstance(func, ast.Attribute) and isinstance(func.value, ast.Call):
        func = func.value.func
    return dotted(func)


def value_of(node: ast.AST) -> Value:
    if isinstance(node, ast.List | ast.Tuple | ast.Set):
        if not node.elts:
            return Value(empty=True)
        idents: list[str] = []
        strings: list[str] = []
        for elt in node.elts:
            # ADR-0048 F15: a spread ([*tools]) reads as what it spreads
            sub = value_of(elt.value if isinstance(elt, ast.Starred) else elt)
            idents += sub.identifiers
            strings += sub.strings
        return Value(identifiers=tuple(idents), strings=tuple(strings))
    if isinstance(node, ast.Dict):
        if not node.keys:
            return Value(empty=True)
        keys = tuple(
            k.value for k in node.keys if isinstance(k, ast.Constant) and isinstance(k.value, str)
        )
        return Value(keys=keys)
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return Value(strings=(node.value,))
    if isinstance(node, ast.JoinedStr):  # ADR-0045 F12a: f"claude {args}"
        text = "".join(
            v.value if isinstance(v, ast.Constant) and isinstance(v.value, str) else " "
            for v in node.values
        )
        return Value(template=text, interpolated=_names_in(node))
    if isinstance(node, ast.Constant) and isinstance(node.value, bool):
        return Value(truth=node.value)  # ADR-0029 O5: `needs_approval=True`
    if isinstance(node, ast.Call):
        name = dotted(node.func) or _first_call(node)
        inner = [value_of(a) for a in node.args]
        call_idents = tuple(i for v in inner for i in v.identifiers)
        bare = (name or "").rsplit(".", 1)[-1] if not node.args and not node.keywords else ""
        return Value(identifiers=call_idents or ((name,) if name else ()), bare_call=bare)
    name = dotted(node)
    return Value(identifiers=(name,) if name else ())


class _Visitor(ast.NodeVisitor):
    def __init__(self, ir: FileIR) -> None:
        self.ir = ir
        self.loop_depth = 0
        self.assign_target: str | None = None
        self.scope = 0
        self.func = ""

    # imports ------------------------------------------------------------------
    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            self.ir.modules.add(alias.name)
            local = alias.asname or alias.name.split(".")[0]
            self.ir.imports[local] = alias.name if alias.asname else alias.name.split(".")[0]

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.module is None or node.level:
            return
        self.ir.modules.add(node.module)
        for alias in node.names:
            self.ir.imports[alias.asname or alias.name] = f"{node.module}.{alias.name}"

    # structure ----------------------------------------------------------------
    def _loop(self, node: ast.AST) -> None:
        self.loop_depth += 1
        self.generic_visit(node)
        self.loop_depth -= 1

    visit_For = visit_AsyncFor = visit_While = _loop

    def visit_Assign(self, node: ast.Assign) -> None:
        target = node.targets[0] if len(node.targets) == 1 else None
        self.assign_target = target.id if isinstance(target, ast.Name) else None
        self.visit(node.value)
        self.assign_target = None
        for t in node.targets:
            if isinstance(t, ast.Attribute):  # params.tools = x (ADR-0015)
                self.ir.add_key(self.scope, t.attr)
            name = dotted(t)
            if name:
                self.ir.bind(name, _bound_strings(node.value))
            self.visit(t)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        self.assign_target = node.target.id if isinstance(node.target, ast.Name) else None
        if node.value is not None:
            name = dotted(node.target)
            if name:
                self.ir.bind(name, _bound_strings(node.value))
            self.visit(node.value)
        self.assign_target = None

    def _function(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        for dec in node.decorator_list:
            target = dec.func if isinstance(dec, ast.Call) else dec
            name = dotted(target)
            if name:
                self.ir.decorators.append(Decorator(node.name, name, dec.lineno))
        outer, outer_func = self.scope, self.func
        if outer == 0:  # ADR-0015: a nested function or lambda stays in its outermost function
            self.scope = node.lineno
        self.func = node.name
        positional = [a.arg for a in (*node.args.posonlyargs, *node.args.args)]
        if positional and positional[0] in ("self", "cls"):
            positional = positional[1:]
        self.ir.functions.setdefault(
            node.name,
            FuncDef(
                node.name,
                node.lineno,
                self.scope,
                tuple(positional),
                tuple(positional) + tuple(a.arg for a in node.args.kwonlyargs),
            ),
        )
        _facts(node, self.ir, self.scope, node.name)
        self.generic_visit(node)
        self.scope, self.func = outer, outer_func

    # scope names (ADR-0015) ----------------------------------------------------
    def visit_Expr(self, node: ast.Expr) -> None:
        if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            return  # a docstring or a bare string statement is not code
        self.generic_visit(node)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        self.ir.add_name(self.scope, node.attr)
        self.generic_visit(node)

    def visit_Constant(self, node: ast.Constant) -> None:
        if isinstance(node.value, str) and _WORD.fullmatch(node.value):
            self.ir.add_name(self.scope, node.value)

    def visit_Dict(self, node: ast.Dict) -> None:
        for k, v in zip(node.keys, node.values, strict=True):
            if isinstance(k, ast.Constant) and isinstance(k.value, str):
                self.ir.add_key(self.scope, k.value)
                self.ir.bind(k.value, _bound_strings(v))
        self.generic_visit(node)

    visit_FunctionDef = visit_AsyncFunctionDef = _function

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        """ADR-0043 F11a: the class's bases and its ``super().__init__(...)`` call."""
        bases = tuple(
            (name, resolve(name, self.ir.imports))
            for name in (dotted(b) for b in node.bases)
            if name
        )
        if bases and node.name not in self.ir.classes:
            self.ir.classes[node.name] = ClassDef(node.name, node.lineno, bases, _base_call(node))
        self.generic_visit(node)

    def visit_Subscript(self, node: ast.Subscript) -> None:
        base = dotted(node.value)
        key = node.slice.value if isinstance(node.slice, ast.Constant) else None
        if base in ("os.environ", "environ") and isinstance(key, str):
            self.ir.env_reads.add(key)
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        callee = dotted(node.func)
        assigned, self.assign_target = self.assign_target, None
        if callee:
            self.ir.add_name(self.scope, callee.rsplit(".", 1)[-1])
            first = node.args[0] if node.args else None
            literal = first.value if isinstance(first, ast.Constant) else None
            if callee in _ENV_CALLS and isinstance(literal, str):
                self.ir.env_reads.add(literal)
            keys = {kw.arg: _argument(kw.value) for kw in node.keywords if kw.arg}
            for kw in node.keywords:
                if kw.arg:
                    self.ir.bind(kw.arg, _bound_strings(kw.value))
            self.ir.calls.append(
                Call(
                    callee=callee,
                    qualname=resolve(callee, self.ir.imports),
                    line_start=node.lineno,
                    line_end=node.end_lineno or node.lineno,
                    keys=keys,
                    args=tuple(_argument(a) for a in node.args),
                    assigned=assigned,
                    in_loop=self.loop_depth > 0,
                    scope=self.scope,
                    func=self.func,
                )
            )
        self.generic_visit(node)


def _is_super_init(node: ast.Call) -> bool:
    return (
        isinstance(node.func, ast.Attribute)
        and node.func.attr == "__init__"
        and isinstance(node.func.value, ast.Call)
        and isinstance(node.func.value.func, ast.Name)
        and node.func.value.func.id == "super"
    )


def _class_own(cls: ast.ClassDef) -> Iterator[ast.AST]:
    """Nodes of the class body, not descending into nested classes."""
    stack: list[ast.AST] = [n for n in cls.body if not isinstance(n, ast.ClassDef)]
    while stack:
        node = stack.pop(0)
        yield node
        stack.extend(c for c in ast.iter_child_nodes(node) if not isinstance(c, ast.ClassDef))


def _base_call(cls: ast.ClassDef) -> Call | None:
    """The first ``super().__init__(...)`` in the class's own methods (ADR-0043 F11a)."""
    for node in _class_own(cls):
        if isinstance(node, ast.Call) and _is_super_init(node):
            return Call(
                callee="super",
                qualname="super",
                line_start=node.lineno,
                line_end=node.end_lineno or node.lineno,
                keys={kw.arg: _argument(kw.value) for kw in node.keywords if kw.arg},
                args=tuple(_argument(a) for a in node.args),
            )
    return None


# ---------------------------------------------------------------- ADR-0027 O3: tool execution
_NESTED = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)


def _own(node: ast.AST) -> Iterator[ast.AST]:
    """The nodes of one function body (or the module), not entering nested definitions."""
    stack = list(ast.iter_child_nodes(node))
    while stack:
        n = stack.pop()
        if isinstance(n, _NESTED):
            continue
        yield n
        stack.extend(ast.iter_child_nodes(n))


def _drawn(node: ast.AST) -> tuple[str, str] | None:
    """``base[k]`` or ``base.get(k)`` -> (base, how): ``key`` for a non-literal key, else
    ``index``."""
    if isinstance(node, ast.Subscript) and not isinstance(node.slice, ast.Slice):
        base = dotted(node.value)
        if base:
            return base, "index" if isinstance(node.slice, ast.Constant) else "key"
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "get"
        and node.args
        and not isinstance(node.args[0], ast.Constant)
    ):
        base = dotted(node.func.value)
        if base:
            return base, "key"
    return None


def _called_on(call: ast.Call) -> list[ast.AST]:
    """The receiver and the arguments of a call: what a call is made on (ADR-0027 O3)."""
    out: list[ast.AST] = []
    if isinstance(call.func, ast.Attribute):
        out.append(call.func.value)
    out += [a.value if isinstance(a, ast.Starred) else a for a in call.args]
    out += [kw.value for kw in call.keywords]
    return out


def _name_map(value: ast.AST) -> str | None:
    """``{v.name: v for v in source}`` -> source."""
    if not (isinstance(value, ast.DictComp) and len(value.generators) == 1):
        return None
    gen = value.generators[0]
    v = gen.target.id if isinstance(gen.target, ast.Name) else None
    key = value.key
    if (
        v
        and isinstance(key, ast.Attribute)
        and key.attr == "name"
        and isinstance(key.value, ast.Name)
        and key.value.id == v
        and isinstance(value.value, ast.Name)
        and value.value.id == v
    ):
        return dotted(gen.iter)
    return None


def _compares_name(body: list[ast.stmt], var: str) -> bool:
    for stmt in body:
        for n in ast.walk(stmt):
            if isinstance(n, ast.Compare):
                for side in (n.left, *n.comparators):
                    if (
                        isinstance(side, ast.Attribute)
                        and side.attr == "name"
                        and isinstance(side.value, ast.Name)
                        and side.value.id == var
                    ):
                        return True
    return False


def _calls_on(body: list[ast.stmt], var: str) -> bool:
    for stmt in body:
        for n in ast.walk(stmt):
            if isinstance(n, ast.Call) and any(
                isinstance(e, ast.Name) and e.id == var for e in _called_on(n)
            ):
                return True
    return False


def _reads_name(node: ast.AST, var: str) -> bool:
    """``var.name``, ``var.function.name``, ``var["function"]["name"]`` (ADR-0042)."""
    last: str | None = None
    if isinstance(node, ast.Attribute):
        last = node.attr
    elif isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant):
        last = node.slice.value if isinstance(node.slice.value, str) else None
    if last is None or last.replace("_", "").lower() not in NAME_READS:
        return False
    root: ast.AST = node
    while isinstance(root, ast.Attribute | ast.Subscript):
        root = root.value
    return isinstance(root, ast.Name) and root.id == var


def _ends_loop(stmt: ast.stmt) -> bool:
    """``break``, ``continue``, ``return`` or ``flag = <literal>`` (ADR-0042 A1)."""
    if isinstance(stmt, ast.Break | ast.Continue | ast.Return):
        return True
    return isinstance(stmt, ast.Assign | ast.AnnAssign) and isinstance(stmt.value, ast.Constant)


def _stop_check(cmp: ast.Compare, parents: dict[int, ast.AST]) -> bool:
    """ADR-0042 A1: ``if <name> == "literal": <only ends the loop>``, with no ``else``; the
    comparison is the condition or one operand of an ``and`` that forms it."""
    if len(cmp.ops) != 1 or not isinstance(cmp.ops[0], ast.Eq | ast.NotEq):
        return False
    if not any(
        isinstance(side, ast.Constant) and isinstance(side.value, str)
        for side in (cmp.left, *cmp.comparators)
    ):
        return False
    cond: ast.AST = cmp
    up = parents.get(id(cmp))
    if isinstance(up, ast.BoolOp) and isinstance(up.op, ast.And):
        cond, up = up, parents.get(id(up))
    return (
        isinstance(up, ast.If)
        and up.test is cond
        and not up.orelse
        and all(_ends_loop(b) for b in up.body)
    )


def _used(node: ast.AST, parent: ast.AST | None, parents: dict[int, ast.AST]) -> bool:
    """Compared, indexed with, matched on or passed to a call: not only shown in a message, and
    not only compared with a literal to end the loop (ADR-0042 A1)."""
    if isinstance(parent, ast.Compare):
        return not _stop_check(parent, parents)
    if isinstance(parent, ast.Call):
        return node is not parent.func
    if isinstance(parent, ast.keyword):
        return True
    if isinstance(parent, ast.Subscript):
        return node is parent.slice
    return isinstance(parent, ast.Match) and node is parent.subject


def _dispatches(body: list[ast.stmt], var: str) -> bool:
    """ADR-0042 rule 3: the loop body uses each element's name, directly or through one local."""
    parents: dict[int, ast.AST] = {}
    nodes: list[ast.AST] = []
    for stmt in body:
        for n in ast.walk(stmt):
            nodes.append(n)
            for c in ast.iter_child_nodes(n):
                parents[id(c)] = n
    locals_: set[str] = set()
    for n in nodes:
        if (
            isinstance(n, ast.Assign)
            and len(n.targets) == 1
            and isinstance(n.targets[0], ast.Name)
            and _reads_name(n.value, var)
        ):
            locals_.add(n.targets[0].id)
    for n in nodes:
        named = _reads_name(n, var) or (
            isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and n.id in locals_
        )
        if named and _used(n, parents.get(id(n)), parents):
            return True
    return False


def _facts(node: ast.AST, ir: FileIR, scope: int, func: str) -> None:
    """Name maps, aliases and draws in one function body (or the module)."""
    own = list(_own(node))
    _arrays(own, ir, scope, func)
    local: dict[str, tuple[str, str]] = {}  # one local assignment from a drawn value
    for n in own:
        if isinstance(n, ast.Assign | ast.AnnAssign) and n.value is not None:
            targets = n.targets if isinstance(n, ast.Assign) else [n.target]
            if len(targets) != 1 or not isinstance(targets[0], ast.Name):
                continue
            target = targets[0].id
            source = _name_map(n.value)
            drawn = _drawn(n.value)
            if source:
                ir.name_maps.append(NameMap(scope, target, source))
            elif drawn:
                local[target] = drawn
            else:
                sources = tuple(s for s in contained(n.value) if s != target)
                if sources:
                    ir.aliases.append(Alias(scope, target, sources))
    seen: set[tuple[str, str]] = set()
    for n in own:
        if isinstance(n, ast.Call):
            for e in _called_on(n):
                drawn = _drawn(e) or (local.get(e.id) if isinstance(e, ast.Name) else None)
                if drawn and drawn not in seen:
                    seen.add(drawn)
                    ir.draws.append(Draw(scope, func, *drawn))
        elif isinstance(n, ast.For | ast.AsyncFor) and isinstance(n.target, ast.Name):
            base = dotted(n.iter)
            var = n.target.id
            searched = base and _compares_name(n.body, var) and _calls_on(n.body, var)
            if base and searched and (base, "name") not in seen:
                seen.add((base, "name"))
                ir.draws.append(Draw(scope, func, base, "name"))
            it = n.iter  # ADR-0042: a call without arguments counts as its callee
            coll = base or (
                dotted(it.func)
                if isinstance(it, ast.Call) and not (it.args or it.keywords)
                else None
            )
            if coll and _dispatches(n.body, var):
                ir.dispatches.append(Dispatch(scope, func, coll))


def parse_python(source: str, path: str) -> FileIR:
    """Raises SyntaxError on invalid source; callers record and skip the file."""
    tree = ast.parse(source, filename=path)
    ir = FileIR(language="python", path=path)
    # Imports first so calls anywhere in the file resolve against every import.
    for node in ast.walk(tree):
        if isinstance(node, ast.Import | ast.ImportFrom):
            _Visitor(ir).visit(node)
    _Visitor(ir).visit(tree)
    _facts(tree, ir, 0, "")
    loop_flows(tree, ir)  # ADR-0044 F17
    return ir
