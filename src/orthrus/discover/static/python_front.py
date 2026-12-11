"""Python front-end: stdlib ``ast`` to the shared IR (ADR-0010 O2)."""

from __future__ import annotations

import ast
import re

from orthrus.discover.static.ir import Call, Decorator, FileIR, Value, resolve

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


def value_of(node: ast.AST) -> Value:
    if isinstance(node, ast.List | ast.Tuple | ast.Set):
        if not node.elts:
            return Value(empty=True)
        idents: list[str] = []
        strings: list[str] = []
        for elt in node.elts:
            sub = value_of(elt)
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
    if isinstance(node, ast.Call):
        name = dotted(node.func)
        inner = [value_of(a) for a in node.args]
        call_idents = tuple(i for v in inner for i in v.identifiers)
        return Value(identifiers=call_idents or ((name,) if name else ()))
    name = dotted(node)
    return Value(identifiers=(name,) if name else ())


class _Visitor(ast.NodeVisitor):
    def __init__(self, ir: FileIR) -> None:
        self.ir = ir
        self.loop_depth = 0
        self.assign_target: str | None = None
        self.scope = 0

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
        outer = self.scope
        if outer == 0:  # ADR-0015: a nested function or lambda stays in its outermost function
            self.scope = node.lineno
        self.generic_visit(node)
        self.scope = outer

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
            keys = {kw.arg: value_of(kw.value) for kw in node.keywords if kw.arg}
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
                    args=tuple(value_of(a) for a in node.args),
                    assigned=assigned,
                    in_loop=self.loop_depth > 0,
                    scope=self.scope,
                )
            )
        self.generic_visit(node)


def parse_python(source: str, path: str) -> FileIR:
    """Raises SyntaxError on invalid source; callers record and skip the file."""
    tree = ast.parse(source, filename=path)
    ir = FileIR(language="python", path=path)
    # Imports first so calls anywhere in the file resolve against every import.
    for node in ast.walk(tree):
        if isinstance(node, ast.Import | ast.ImportFrom):
            _Visitor(ir).visit(node)
    _Visitor(ir).visit(tree)
    return ir
