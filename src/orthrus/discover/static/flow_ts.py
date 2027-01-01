"""ADR-0044 F17: the loop events of a TypeScript/JavaScript, Go or Java file (see
``ir.FlowEvent``), from the tree-sitter syntax tree. C# is not read (ADR-0042, README)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from orthrus.discover.static.flow_python import (
    ADD_METHODS,
    LOOKUP_METHODS,
    Emitter,
    Info,
    is_role,
    selects,
)
from orthrus.discover.static.ir import LoopFlow

if TYPE_CHECKING:
    from tree_sitter import Node

    from orthrus.discover.static.ts_front import _Front

_IDENTS = frozenset({"identifier", "this", "shorthand_property_identifier"})
_MEMBERS = frozenset({"member_expression", "selector_expression", "field_access"})
_INDEX = {
    "subscript_expression": ("object", "index"),
    "index_expression": ("operand", "index"),
    "array_access": ("array", "index"),
}
_SKIP = frozenset(
    {
        "arrow_function",
        "function_expression",
        "function",
        "func_literal",
        "lambda_expression",
        "class_body",
        "comment",
        "line_comment",
        "block_comment",
    }
)
_NUMBERS = frozenset(
    {"number", "int_literal", "decimal_integer_literal", "float_literal", "true", "false"}
)
_DECLARATIONS = frozenset(
    {"lexical_declaration", "variable_declaration", "local_variable_declaration"}
)
_PLAIN_BLOCKS = frozenset({"statement_block", "block", "statement_list", "else_clause"})
_BLOCKS = frozenset(
    {
        "statement_block",
        "block",
        "statement_list",
        "switch_body",
        "switch_block",
        "else_clause",
        "switch_case",
        "switch_default",
        "expression_case",
        "default_case",
        "type_case",
        "switch_block_statement_group",
        "switch_rule",
        "catch_clause",
        "finally_clause",
        "labeled_statement",
    }
)
_SWITCHES = frozenset(
    {
        "switch_statement",
        "expression_switch_statement",
        "type_switch_statement",
        "switch_expression",
    }
)


class _Loop(Emitter):
    def __init__(self, front: _Front) -> None:
        super().__init__()
        self.front = front

    def text(self, node: Node | None) -> str:
        return (
            node.text.decode("utf-8", "replace")
            if node is not None and node.text is not None
            else ""
        )

    def root(self, node: Node | None) -> str | None:
        """The dotted name at the root of a member, index or call chain."""
        while node is not None:
            d = self.front.dotted(node)
            if d:
                return d
            if node.type in _INDEX:
                node = node.child_by_field_name(_INDEX[node.type][0])
            elif node.type in _MEMBERS:
                node = node.child_by_field_name("object") or node.child_by_field_name("operand")
            elif node.type in self.front.lang.calls:
                node = node.child_by_field_name("function") or node.child_by_field_name("object")
            else:
                return None
        return None

    def literal(self, node: Node | None) -> str | None:
        return self.front.string_value(node) if node is not None else None

    # ---------------------------------------------------------------- expressions
    def expr(self, node: Node | None) -> Info:
        if node is None or node.type in _SKIP:
            return Info()
        t = node.type
        if t in self.front.lang.calls:
            return self.call(node)
        if t in _IDENTS:
            name = self.text(node)
            return Info(reads={name}, role=is_role(name))
        if t in _MEMBERS:
            d = self.front.dotted(node)
            obj = node.child_by_field_name("object") or node.child_by_field_name("operand")
            field = node.child_by_field_name("property") or node.child_by_field_name("field")
            if d is not None:
                info = Info(reads={d}, role=is_role(d))
                base = self.front.dotted(obj)
                if base and field is not None and selects(self.text(field)):
                    info.sel.add(base)
                return info
            info = self.expr(obj)
            base = self.root(obj)
            if base and field is not None and selects(self.text(field)):
                info.sel.add(base)  # resp.choices[0].type
            return info
        if t in _INDEX:
            base_f, key_f = _INDEX[t]
            base_n, key_n = node.child_by_field_name(base_f), node.child_by_field_name(key_f)
            if key_n is None:  # some grammars leave the index unnamed
                rest = [c for c in node.named_children if c != base_n]
                key_n = rest[0] if rest else None
            info = self.expr(base_n)
            key = self.literal(key_n)
            base = self.front.dotted(base_n)
            if key is not None:
                if base and selects(key):
                    info.sel.add(base)
            elif key_n is not None and key_n.type not in _NUMBERS:
                k = self.expr(key_n)
                info.lookups.append(k.key())
                info.merge(Info(reads=k.reads, sel=k.sel, inner=k.inner, lookups=k.lookups))
            return info
        if t in ("pair", "keyed_element"):
            kids = node.named_children
            key_n = node.child_by_field_name("key") or (kids[0] if kids else None)
            val_n = node.child_by_field_name("value") or (kids[-1] if len(kids) > 1 else None)
            key = self.literal(key_n) or self.text(key_n).strip()
            info = self.expr(val_n)
            info.role = info.role or key in ("role", "Role")
            return info
        if self.front.string_value(node) is not None and t != "template_string":
            return Info()
        info = Info()
        for child in node.named_children:
            info.merge(self.expr(child))
        return info

    def call(self, node: Node) -> Info:
        own = Info()
        callee = self.front.callee_text(node) or ""
        last = callee.rsplit(".", 1)[-1]
        recv: Node | None = None
        if node.type == "method_invocation":  # java
            recv = node.child_by_field_name("object")
            last = self.text(node.child_by_field_name("name"))
        elif node.type in ("call_expression",):
            fn = node.child_by_field_name("function")
            if fn is not None and fn.type in _MEMBERS:
                recv = fn.child_by_field_name("object") or fn.child_by_field_name("operand")
                field = fn.child_by_field_name("property") or fn.child_by_field_name("field")
                last = self.text(field)
            elif fn is not None and fn.type in _IDENTS:
                own.reads.add(self.text(fn))
            elif fn is not None:
                own.merge(self.expr(fn))  # handlers[name](...)
        if recv is not None:
            own.merge(self.expr(recv))
        args = self.front.arg_nodes(node)
        infos = [self.expr(a) for a in args]
        for i in infos:
            own.merge(i)
        base = self.front.dotted(recv) if recv is not None else None
        lit = self.literal(args[0]) if args else None
        if base and ((lit is not None and selects(lit)) or (not args and selects(last))):
            own.sel.add(base)  # parsed.get("action"), result.getFunctionName()
        if last in LOOKUP_METHODS and args and lit is None:
            own.lookups.append(infos[0].key())
        eid = self._emit("call", node, own, callee=callee)
        return Info(inner=[eid], role=own.role)

    def _emit(self, kind: str, node: Any, info: Info, **kw: object) -> int:
        class _Pos:
            lineno = node.start_point[0] + 1
            end_lineno = node.end_point[0] + 1

        return super()._emit(kind, _Pos, info, **kw)

    # ---------------------------------------------------------------- statements
    def names(self, node: Node | None) -> tuple[str, ...]:
        """Assignment targets: a name, a member, or the names of a pattern or list."""
        if node is None:
            return ()
        d = self.front.dotted(node)
        if d:
            return (d,)
        out: list[str] = []
        for c in node.named_children:
            if c.type in ("type_annotation", "type_identifier"):
                continue
            out += self.names(c)
        return tuple(out)

    def assign(
        self, node: Node, targets: tuple[str, ...], value: Node | None, rebuild: bool = False
    ) -> None:
        info = self.expr(value)
        if rebuild:
            info.reads |= set(targets)
        if not targets:
            return
        inner = value
        while inner is not None and inner.type in ("await_expression", "parenthesized_expression"):
            inner = inner.named_children[0] if inner.named_children else None
        if inner is not None and inner.type in self.front.lang.calls and len(info.inner) == 1:
            self.set_targets(info.inner[0], targets)
        self._emit("assign", node, info, targets=targets)

    def body(self, b: Any) -> None:
        if b is not None:
            self.stmt(b)

    def leaves(self, b: Any) -> bool:
        """The body ends in return or throw; a switch body never counts as one body."""
        while b is not None and b.type in _PLAIN_BLOCKS:
            kids = [c for c in b.named_children if c.type != "comment"]
            b = kids[-1] if kids else None
        return b is not None and b.type in ("return_statement", "throw_statement")

    def stmt(self, n: Node | None) -> None:
        if n is None or n.type in _SKIP:
            return
        t = n.type
        if t in self.front.lang.functions or t in ("class_declaration",):
            return
        if t in _BLOCKS:
            for c in n.named_children:
                if c.type not in ("switch_label",) and c != n.child_by_field_name("value"):
                    self.stmt(c)
        elif t in _DECLARATIONS:
            for d in n.named_children:
                if d.type == "variable_declarator":
                    self.assign(
                        d, self.names(d.child_by_field_name("name")), d.child_by_field_name("value")
                    )
        elif t == "var_declaration":  # go
            for spec in n.named_children:
                vals = spec.child_by_field_name("value")
                self.assign(spec, self.names(spec.child_by_field_name("name")), vals)
        elif t in ("short_var_declaration", "assignment_statement"):  # go
            left, right = n.child_by_field_name("left"), n.child_by_field_name("right")
            op = n.child_by_field_name("operator")
            self.assign(n, self.names(left), right, rebuild=op is not None and self.text(op) != "=")
        elif t == "expression_statement":
            inner = n.named_children[0] if n.named_children else None
            if inner is not None and inner.type in (
                "assignment_expression",
                "augmented_assignment_expression",
            ):
                self.stmt(inner)
            elif inner is not None and not self.add(inner):
                self.expr(inner)
        elif t in ("assignment_expression", "augmented_assignment_expression"):
            left, right = n.child_by_field_name("left"), n.child_by_field_name("right")
            self.assign(n, self.names(left), right, rebuild=t.startswith("augmented"))
        elif t in ("inc_statement", "dec_statement", "update_expression"):
            return
        elif t in ("for_statement",) and self.front.lang.name == "go":
            clause = next((c for c in n.named_children if c.type == "range_clause"), None)
            if clause is not None:
                self.assign(
                    clause,
                    self.names(clause.child_by_field_name("left")),
                    clause.child_by_field_name("right"),
                )
            else:
                for c in n.named_children:
                    if c.type == "for_clause":
                        self.expr(c)
            self.body(n.child_by_field_name("body"))
        elif t == "for_in_statement":  # ts
            self.assign(
                n, self.names(n.child_by_field_name("left")), n.child_by_field_name("right")
            )
            self.body(n.child_by_field_name("body"))
        elif t == "enhanced_for_statement":  # java
            self.assign(
                n, self.names(n.child_by_field_name("name")), n.child_by_field_name("value")
            )
            self.body(n.child_by_field_name("body"))
        elif t in ("for_statement", "while_statement", "do_statement"):
            for f in ("initializer", "init", "condition", "increment", "update"):
                part = n.child_by_field_name(f)
                if part is not None and part.type in _DECLARATIONS:
                    self.stmt(part)
                elif part is not None:
                    self.expr(part)
            self.body(n.child_by_field_name("body"))
        elif t == "if_statement":
            test = self.expr(n.child_by_field_name("condition"))
            self.branch(
                test, n.child_by_field_name("consequence"), n.child_by_field_name("alternative")
            )
        elif t in _SWITCHES:
            subject = n.child_by_field_name("value") or n.child_by_field_name("condition")
            self.branch(self.expr(subject), n.child_by_field_name("body") or self._cases(n))
        elif t == "try_statement":
            for c in n.named_children:
                self.stmt(c)
        else:
            self.expr(n)

    def _cases(self, n: Node) -> Node | None:
        """Go switches hold their cases directly: read them as one block."""
        for c in n.named_children:
            if c.type in ("expression_case", "default_case", "type_case"):
                self.stmt(c)
        return None

    def add(self, node: Node) -> bool:
        """``coll.append(x)``, ``coll.push(x)``, ``coll.add(x)``, ``coll.extend(x)``."""
        if node.type not in self.front.lang.calls:
            return False
        recv: Node | None = None
        last = ""
        if node.type == "method_invocation":
            recv = node.child_by_field_name("object")
            last = self.text(node.child_by_field_name("name"))
        else:
            fn = node.child_by_field_name("function")
            if fn is not None and fn.type in _MEMBERS:
                recv = fn.child_by_field_name("object") or fn.child_by_field_name("operand")
                last = self.text(
                    fn.child_by_field_name("property") or fn.child_by_field_name("field")
                )
        coll = self.front.dotted(recv) if recv is not None else None
        args = self.front.arg_nodes(node)
        if last not in ADD_METHODS or not coll or not args:
            return False
        info = Info()
        for a in args:
            info.merge(self.expr(a))
        self._emit("add", node, info, targets=(coll,))
        return True


def _outermost(node: Node, front: _Front) -> tuple[bool, Node | None]:
    """Whether a loop is the outermost of its function, and the function node (None: module)."""
    p = node.parent
    while p is not None:
        if p.type in front.lang.functions:
            return True, p
        if p.type in front.lang.loops:
            return False, None
        p = p.parent
    return True, None


def loop_flows(root: Node, front: _Front) -> None:
    """Append one ``LoopFlow`` per outermost loop statement of each function and the module."""
    if front.lang.name not in ("ts_js", "go", "java"):
        return
    stack = [root]
    while stack:
        n = stack.pop()
        stack.extend(reversed(n.children))
        if n.type not in front.lang.loops:
            continue
        outer, fn = _outermost(n, front)
        if not outer:
            continue
        span = fn if fn is not None else root
        walker = _Loop(front)
        walker.stmt(n)
        front.ir.loops.append(
            LoopFlow(
                front.scope_of.get(n.id, 0),
                front.func_of.get(n.id, ""),
                n.start_point[0] + 1,
                span.start_point[0] + 1,
                span.end_point[0] + 1,
                tuple(walker.events),
            )
        )
