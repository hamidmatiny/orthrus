"""tree-sitter front-end for TS/JS, Go, Java and C# to the shared IR (ADR-0010 O1, O2).

One walker with a small per-language table of node and field names. Comments and string
contents never become calls, imports or keys.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, replace
from functools import cache

import tree_sitter as ts
import tree_sitter_c_sharp
import tree_sitter_go
import tree_sitter_java
import tree_sitter_javascript
import tree_sitter_typescript

from orthrus.discover.static.flow_ts import loop_flows
from orthrus.discover.static.ir import (
    NAME_READS,
    Alias,
    ArrayBind,
    Call,
    ClassDef,
    Dispatch,
    Draw,
    FileIR,
    FuncDef,
    NameMap,
    ObjectBind,
    Value,
    resolve,
)

Node = ts.Node

_ENV_CALL_LAST = ("getenv", "Getenv", "LookupEnv", "GetEnvironmentVariable")
_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}")  # string literals kept as scope names
_MEMBER_NAME = ("property", "field", "name")  # the member's own name, by node field


@dataclass(frozen=True)
class Lang:
    name: str  # IR language stratum
    calls: frozenset[str]  # call node types
    loops: frozenset[str]
    member: frozenset[str]  # member access node types (object.name)
    lists: frozenset[str]  # list/array literal node types
    strings: frozenset[str]
    functions: frozenset[str] = frozenset()  # function-like nodes that open a scope (ADR-0015)


TS = Lang(
    "ts_js",
    frozenset({"call_expression", "new_expression"}),
    frozenset({"for_statement", "for_in_statement", "while_statement", "do_statement"}),
    frozenset({"member_expression"}),
    frozenset({"array"}),
    frozenset({"string", "template_string"}),
    frozenset(
        {
            "function_declaration",
            "generator_function_declaration",
            "function_expression",
            "function",
            "arrow_function",
            "method_definition",
        }
    ),
)
GO = Lang(
    "go",
    frozenset({"call_expression"}),
    frozenset({"for_statement"}),
    frozenset({"selector_expression"}),
    frozenset({"literal_value"}),
    frozenset({"interpreted_string_literal", "raw_string_literal"}),
    frozenset({"function_declaration", "method_declaration", "func_literal"}),
)
JAVA = Lang(
    "java",
    frozenset({"method_invocation", "object_creation_expression"}),
    frozenset({"for_statement", "enhanced_for_statement", "while_statement", "do_statement"}),
    frozenset({"field_access"}),
    frozenset({"array_initializer"}),
    frozenset({"string_literal"}),
    frozenset({"method_declaration", "constructor_declaration", "lambda_expression"}),
)
CSHARP = Lang(
    "csharp",
    frozenset({"invocation_expression", "object_creation_expression"}),
    frozenset({"for_statement", "foreach_statement", "while_statement", "do_statement"}),
    frozenset({"member_access_expression"}),
    frozenset({"collection_expression", "initializer_expression"}),
    frozenset({"string_literal", "verbatim_string_literal", "raw_string_literal"}),
    frozenset(
        {
            "method_declaration",
            "constructor_declaration",
            "local_function_statement",
            "lambda_expression",
            "anonymous_method_expression",
        }
    ),
)

_BY_SUFFIX = {
    ".ts": "typescript",
    ".mts": "typescript",
    ".cts": "typescript",
    ".tsx": "tsx",
    ".js": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".jsx": "javascript",
    ".go": "go",
    ".java": "java",
    ".cs": "csharp",
}
_LANG = {"typescript": TS, "tsx": TS, "javascript": TS, "go": GO, "java": JAVA, "csharp": CSHARP}


@cache
def _parser(grammar: str) -> ts.Parser:
    lang = {
        "typescript": tree_sitter_typescript.language_typescript,
        "tsx": tree_sitter_typescript.language_tsx,
        "javascript": tree_sitter_javascript.language,
        "go": tree_sitter_go.language,
        "java": tree_sitter_java.language,
        "csharp": tree_sitter_c_sharp.language,
    }[grammar]()
    return ts.Parser(ts.Language(lang))


def grammar_for(path: str) -> str | None:
    dot = path.rfind(".")
    return _BY_SUFFIX.get(path[dot:].lower()) if dot >= 0 else None


def go_package_name(path: str) -> str:
    """Go's default package name for an import path.

    The last element, skipping a major-version suffix (``/v2``), without a ``go-`` prefix or
    ``-go`` suffix (``openai-go`` -> ``openai``).
    """
    parts = [p for p in path.split("/") if p]
    name = parts[-1] if parts else path
    if len(parts) > 1 and name.startswith("v") and name[1:].isdigit():
        name = parts[-2]
    return name.removeprefix("go-").removesuffix("-go")


def _text(node: Node | None) -> str:
    return (
        node.text.decode("utf-8", "replace") if node is not None and node.text is not None else ""
    )


def _walk(node: Node) -> Iterator[Node]:
    stack = [node]
    while stack:
        n = stack.pop()
        yield n
        stack.extend(reversed(n.children))


class _Front:
    def __init__(self, lang: Lang, ir: FileIR) -> None:
        self.lang = lang
        self.ir = ir
        self.scope_of: dict[int, int] = {}  # node id -> scope (ADR-0015)
        self.func_of: dict[int, str] = {}  # node id -> innermost named function (ADR-0027)

    # ------------------------------------------------------------------ helpers
    def string_value(self, node: Node) -> str | None:
        if node.type not in self.lang.strings:
            return None
        parts = [c for c in node.children if c.type.endswith(("fragment", "content"))]
        if parts:
            return "".join(_text(p) for p in parts)
        raw = _text(node)
        return raw[1:-1] if len(raw) >= 2 else None

    def dotted(self, node: Node | None) -> str | None:
        if node is None:
            return None
        t = node.type
        if t in (
            "identifier",
            "property_identifier",
            "field_identifier",
            "type_identifier",
            "package_identifier",
            "this",
            "predefined_type",
        ):
            return _text(node)
        if t in ("scoped_identifier", "qualified_name", "qualified_type", "generic_name"):
            return _text(node).split("<", 1)[0]
        if t == "member_expression":
            base, name = (
                self.dotted(node.child_by_field_name("object")),
                node.child_by_field_name("property"),
            )
        elif t == "selector_expression":
            base, name = (
                self.dotted(node.child_by_field_name("operand")),
                node.child_by_field_name("field"),
            )
        elif t == "field_access":
            base, name = (
                self.dotted(node.child_by_field_name("object")),
                node.child_by_field_name("field"),
            )
        elif t == "member_access_expression":
            base, name = (
                self.dotted(node.child_by_field_name("expression")),
                node.child_by_field_name("name"),
            )
        else:
            return None
        return f"{base}.{_text(name).split('<', 1)[0]}" if base and name is not None else None

    def value_of(self, node: Node) -> Value:
        s = self.string_value(node)
        if s is not None and node.type == "template_string":  # ADR-0045 F12a
            subs = [c for c in node.named_children if c.type == "template_substitution"]
            return Value(strings=(s,), interpolated=self.names_in(*subs))
        if s is not None:
            return Value(strings=(s,))
        if node.type in ("boolean_literal", "true", "false"):
            return Value(truth=_text(node) == "true")
        if node.type in ("object", "literal_value") and any(
            c.type in ("pair", "shorthand_property_identifier", "keyed_element")
            for c in node.named_children
        ):
            keys = []
            for c in node.named_children:
                if c.type == "pair" or c.type == "keyed_element":
                    k = c.child_by_field_name("key") or (
                        c.named_children[0] if c.named_children else None
                    )
                    keys.append(
                        (
                            self.string_value(k)
                            if k is not None and k.type in self.lang.strings
                            else None
                        )
                        or _text(k).strip("\"'")
                    )
                elif c.type == "shorthand_property_identifier":
                    keys.append(_text(c))
            members = tuple(
                (key, self.value_of(val))
                for c in node.named_children
                if c.type == "pair"
                and (key := _text(c.child_by_field_name("key")).strip("\"'"))
                and (val := c.child_by_field_name("value")) is not None
            ) + tuple(  # ADR-0043 F11b: { tools } is the member tools: tools
                (_text(c), Value(identifiers=(_text(c),)))
                for c in node.named_children
                if c.type == "shorthand_property_identifier"
            )
            return Value(keys=tuple(keys), members=members)
        if node.type in self.lang.lists or node.type in (
            "array",
            "composite_literal",
            "array_creation_expression",
            "implicit_array_creation_expression",
            "collection_expression",
        ):
            body = node.child_by_field_name("body") if node.type == "composite_literal" else node
            elements = [
                c for c in (body.named_children if body is not None else []) if c.type != "comment"
            ]
            if node.type == "composite_literal" and body is not None:
                elements = [
                    e.named_children[0] if e.type == "literal_element" and e.named_children else e
                    for e in elements
                ]
            if not elements:
                return Value(empty=True)
            idents: list[str] = []
            strings: list[str] = []
            for e in elements:
                sub = self.value_of(e)
                idents += sub.identifiers
                strings += sub.strings
            return Value(identifiers=tuple(idents), strings=tuple(strings))
        if node.type in self.lang.calls:
            arg_nodes = self.arg_nodes(node)
            inner = [self.value_of(a) for a in arg_nodes]
            call_idents = tuple(i for v in inner for i in v.identifiers)
            callee = self.dotted(self.callee_node(node)) or self.first_call(node)
            init = node.child_by_field_name("initializer")
            parts = [c for c in (init.named_children if init is not None else [])]
            # ADR-0048 F15: a collection initializer's elements (new List<T> { a, b })
            elems = tuple(
                i
                for c in parts
                if c.type not in ("assignment_expression", "comment")
                for i in self.value_of(c).identifiers
            )
            bare = callee.rsplit(".", 1)[-1] if callee and not arg_nodes and not parts else ""
            members = tuple(  # C# object initializer: new Options { A = x, B = new C { … } }
                (_text(left), self.value_of(right))
                for c in (init.named_children if init is not None else [])
                if c.type == "assignment_expression"
                and (left := c.child_by_field_name("left")) is not None
                and (right := c.child_by_field_name("right")) is not None
            )
            return Value(
                identifiers=call_idents + elems or ((callee,) if callee else ()),
                members=members,
                bare_call=bare,
            )
        if node.type in (
            "literal_element",
            "expression_element",
            "collection_element",
            "argument",
            "parenthesized_expression",
            "await_expression",
            "unary_expression",
            "spread_element",  # ADR-0048 F15: [.. tools], [...tools]
        ):
            kids = [
                c
                for c in node.named_children
                if c.type not in ("identifier",) or node.type != "argument"
            ]
            if node.type == "argument":
                kids = [c for c in node.named_children if c != node.child_by_field_name("name")]
            return self.value_of(kids[-1]) if kids else Value()
        name = self.dotted(node)
        return Value(identifiers=(name,) if name else ())

    def callee_node(self, node: Node) -> Node | None:
        for field_name in ("function", "constructor", "type"):
            c = node.child_by_field_name(field_name)
            if c is not None:
                return c
        return None

    def arg_nodes(self, node: Node) -> list[Node]:
        args = node.child_by_field_name("arguments")
        if args is None and node.type == "constructor_initializer":  # C# : base(...)
            args = next((c for c in node.named_children if c.type == "argument_list"), None)
        return [c for c in (args.named_children if args is not None else []) if c.type != "comment"]

    def callee_text(self, node: Node) -> str | None:
        if node.type == "method_invocation":  # Java: object?.name(args)
            name = _text(node.child_by_field_name("name"))
            obj = node.child_by_field_name("object")
            if obj is None:
                return name
            base = self.dotted(obj)
            return f"{base}.{name}" if base else f"<expr>.{name}"
        target = self.callee_node(node)
        if target is None:
            return None
        text = self.dotted(target)
        if text is not None:
            return text
        member = (
            target.child_by_field_name("property")
            or target.child_by_field_name("name")
            or target.child_by_field_name("field")
        )
        return f"<expr>.{_text(member)}" if member is not None else None

    def first_call(self, node: Node) -> str | None:
        """ADR-0048 F15: a call chain's first named call (``a.B().C()`` -> ``a.B``)."""
        cur: Node | None = self.receiver_call(node)
        while cur is not None:
            name = self.dotted(self.callee_node(cur))
            if name:
                return name
            cur = self.receiver_call(cur)
        return None

    def receiver_call(self, node: Node) -> Node | None:
        """The call this call is chained on (a.b().c() -> a.b()), if any."""
        if node.type == "method_invocation":
            obj = node.child_by_field_name("object")
        else:
            target = self.callee_node(node)
            if target is None or target.type not in self.lang.member:
                return None
            obj = (
                target.child_by_field_name("object")
                or target.child_by_field_name("operand")
                or target.child_by_field_name("expression")
            )
        return obj if obj is not None and obj.type in self.lang.calls else None

    def keys_of(self, node: Node) -> dict[str, Value]:
        keys: dict[str, Value] = {}
        for a in self.arg_nodes(node):
            if a.type == "argument" and a.child_by_field_name("name") is not None:  # C# named arg
                keys[_text(a.child_by_field_name("name"))] = self.value_of(a)
            elif a.type == "object" or (a.type == "composite_literal"):
                obj = a.child_by_field_name("body") if a.type == "composite_literal" else a
                for c in obj.named_children if obj is not None else []:
                    if c.type in ("pair", "keyed_element"):
                        k = c.child_by_field_name("key") or (
                            c.named_children[0] if c.named_children else None
                        )
                        v = c.child_by_field_name("value") or (
                            c.named_children[-1] if c.named_children else None
                        )
                        if k is not None and v is not None:
                            keys[_text(k).strip("\"'")] = self.value_of(v)
                    elif c.type == "shorthand_property_identifier":
                        keys[_text(c)] = Value(identifiers=(_text(c),))
            elif (
                a.type == "unary_expression"
                and a.named_children
                and a.named_children[0].type == "composite_literal"
            ):
                keys.update(self.keys_of_literal(a.named_children[0]))
        init = node.child_by_field_name("initializer")
        if init is not None:  # C# object initializer { Name = "x", Kernel = k }
            for c in init.named_children:
                right = c.child_by_field_name("right")
                if c.type == "assignment_expression" and right is not None:
                    keys[_text(c.child_by_field_name("left"))] = self.value_of(right)
        return keys

    def keys_of_literal(self, lit: Node) -> dict[str, Value]:
        out: dict[str, Value] = {}
        body = lit.child_by_field_name("body")
        for c in body.named_children if body is not None else []:
            if c.type == "keyed_element" and len(c.named_children) >= 2:
                out[_text(c.named_children[0])] = self.value_of(c.named_children[-1])
        return out

    def assigned_name(self, node: Node) -> str | None:
        p = node.parent
        while p is not None and p.type in (
            "await_expression",
            "parenthesized_expression",
            "expression_list",
            "cast_expression",
            "as_expression",
            "non_null_expression",
        ):
            node, p = p, p.parent
        if p is None:
            return None
        if p.type in ("variable_declarator", "assignment_expression", "assignment_statement"):
            name = p.child_by_field_name("name") or p.child_by_field_name("left")
            if name is None and p.named_children:
                name = p.named_children[0]
            return self.dotted(name)
        if p.type == "short_var_declaration":
            left = p.child_by_field_name("left")
            first = left.named_children[0] if left is not None and left.named_children else None
            return _text(first) or None
        return None

    # ------------------------------------------------------------------ passes
    def scopes(self, root: Node) -> None:
        """Give every node the first line of its outermost enclosing function (0 at module
        level), and record the names and literal keys written in each scope (ADR-0015)."""
        stack: list[tuple[Node, int, str]] = [(root, 0, "")]
        while stack:
            n, scope, func = stack.pop()
            if scope == 0 and n.type in self.lang.functions:
                scope = n.start_point[0] + 1
            if n.type in self.lang.functions:
                func = self.function_name(n) or func
            self.scope_of[n.id] = scope
            self.func_of[n.id] = func
            self._names(n, scope)
            stack.extend((c, scope, func) for c in reversed(n.children))

    def function_name(self, n: Node) -> str | None:
        """A declared function's or method's name, or the variable a function is assigned to."""
        name = n.child_by_field_name("name")
        if name is None and n.parent is not None and n.parent.type == "variable_declarator":
            name = n.parent.child_by_field_name("name")
        return _text(name) if name is not None and name.type.endswith("identifier") else None

    def _bound_strings(self, node: Node | None) -> tuple[str, ...]:
        """A string literal, or a call's string arguments (an env default). ADR-0016."""
        if node is None:
            return ()
        if node.type == "expression_list" and node.named_children:
            node = node.named_children[0]
        s = self.string_value(node)
        if s is not None:
            return (s,)
        if node.type in self.lang.calls:
            out = []
            for a in self.arg_nodes(node):
                if a.type == "argument" and a.named_children:
                    a = a.named_children[-1]
                v = self.string_value(a)
                if v is not None:
                    out.append(v)
            return tuple(out)
        return ()

    def _binding(self, n: Node) -> None:
        t = n.type
        name: Node | None = None
        value: Node | None = None
        if t in ("variable_declarator", "const_spec", "var_spec"):
            name = n.child_by_field_name("name") or (
                n.named_children[0] if n.named_children else None
            )
            value = n.child_by_field_name("value")
        elif t in ("assignment_expression", "assignment_statement", "short_var_declaration"):
            name, value = n.child_by_field_name("left"), n.child_by_field_name("right")
        elif t == "pair":
            name, value = n.child_by_field_name("key"), n.child_by_field_name("value")
        elif t == "keyed_element" and len(n.named_children) >= 2:
            name, value = n.named_children[0], n.named_children[-1]
            # Go wraps both sides in literal_element; a wrapped key has the same text as its
            # child, so only the value needs unwrapping (ADR-0022 addendum).
            if value.type == "literal_element" and value.named_children:
                value = value.named_children[0]
        if name is None or value is None:
            return
        if name.type in ("expression_list", "identifier_list") and name.named_children:
            name = name.named_children[0]
        key = self.string_value(name) if name.type in self.lang.strings else _text(name)
        self.ir.bind((key or "").strip("\"'"), self._bound_strings(value))

    def _names(self, n: Node, scope: int) -> None:
        t = n.type
        self._binding(n)
        if t in self.lang.member:
            for fname in _MEMBER_NAME:
                c = n.child_by_field_name(fname)
                if c is not None and c.type != "this":
                    self.ir.add_name(scope, _text(c).split("<", 1)[0])
                    break
        elif t in self.lang.strings:
            value = self.string_value(n)
            if value and _WORD.fullmatch(value):
                self.ir.add_name(scope, value)
        elif t in ("pair", "keyed_element"):
            k = n.child_by_field_name("key") or (n.named_children[0] if n.named_children else None)
            if k is not None:
                key = self.string_value(k) if k.type in self.lang.strings else _text(k)
                self.ir.add_key(scope, (key or "").strip("\"'"))
        elif t == "shorthand_property_identifier":
            self.ir.add_key(scope, _text(n))
        elif t in ("assignment_expression", "assignment_statement"):
            self._assigned_key(n, scope)

    def _assigned_key(self, n: Node, scope: int) -> None:
        """``params.Tools = x`` and C# ``{ Tools = x }`` name a key in this scope (ADR-0015)."""
        left = n.child_by_field_name("left")
        if left is not None and left.type == "expression_list" and left.named_children:
            left = left.named_children[0]  # Go: a.b = x
        if left is None:
            return
        if left.type in self.lang.member:
            for fname in _MEMBER_NAME:
                c = left.child_by_field_name(fname)
                if c is not None:
                    self.ir.add_key(scope, _text(c))
                    return
        elif n.parent is not None and n.parent.type == "initializer_expression":
            self.ir.add_key(scope, _text(left))

    def imports(self, root: Node) -> None:
        for n in _walk(root):
            t = n.type
            if t == "import_statement":  # TS/JS
                src = n.child_by_field_name("source")
                module = self.string_value(src) if src is not None else None
                if not module:
                    continue
                self.ir.modules.add(module)
                for c in _walk(n):
                    if c.type == "import_specifier":
                        name, alias = c.child_by_field_name("name"), c.child_by_field_name("alias")
                        self.ir.imports[_text(alias or name)] = f"{module}.{_text(name)}"
                    elif c.type == "namespace_import":
                        ident = next((x for x in c.named_children if x.type == "identifier"), None)
                        if ident is not None:
                            self.ir.imports[_text(ident)] = module
                    elif c.type == "import_clause":
                        first = c.named_children[0] if c.named_children else None
                        if first is not None and first.type == "identifier":
                            self.ir.imports[_text(first)] = module
            elif t == "import_spec":  # Go
                path_node = n.child_by_field_name("path")
                path = (self.string_value(path_node) if path_node is not None else None) or ""
                if not path:
                    continue
                self.ir.modules.add(path)
                alias = n.child_by_field_name("name")
                local = _text(alias) if alias is not None else go_package_name(path)
                if local in ("_", "."):
                    continue
                self.ir.imports[local] = path
            elif t == "import_declaration" and self.lang is JAVA:
                target = next(
                    (c for c in n.named_children if c.type in ("scoped_identifier", "identifier")),
                    None,
                )
                if target is None:
                    continue
                full = _text(target)
                self.ir.modules.add(full)
                self.ir.modules.add(full.rsplit(".", 1)[0])
                self.ir.imports[full.rsplit(".", 1)[-1]] = full
            elif t == "using_directive":  # C#
                target = next(
                    (c for c in n.named_children if c.type in ("qualified_name", "identifier")),
                    None,
                )
                if target is not None:
                    self.ir.modules.add(_text(target))
            elif t == "call_expression" and self.lang is TS:  # require("x")
                fn = n.child_by_field_name("function")
                if fn is not None and _text(fn) == "require":
                    args = self.arg_nodes(n)
                    module = self.string_value(args[0]) if args else None
                    if module:
                        self.ir.modules.add(module)
                        bound = self.assigned_name(n)
                        if bound:
                            self.ir.imports[bound] = module

    def calls(self, root: Node) -> None:
        inner: set[int] = set()
        for n in _walk(root):
            if n.type in self.lang.calls:
                r = self.receiver_call(n)
                if r is not None:
                    inner.add(r.id)
        loop_ids: set[int] = set()
        for n in _walk(root):
            if n.type in self.lang.loops:
                loop_ids.update(c.id for c in _walk(n) if c.id != n.id)
            if n.type == "member_expression" and self.lang is TS:  # process.env.X
                obj = n.child_by_field_name("object")
                if obj is not None and _text(obj) == "process.env":
                    self.ir.env_reads.add(_text(n.child_by_field_name("property")))
        for n in _walk(root):
            if n.type not in self.lang.calls:
                continue
            callee = self.callee_text(n)
            if not callee:
                continue
            args = self.arg_nodes(n)
            if callee.rsplit(".", 1)[-1] in _ENV_CALL_LAST and args:
                first = args[0]
                if first.type == "argument" and first.named_children:  # C# wraps arguments
                    first = first.named_children[-1]
                s = self.string_value(first)
                if s:
                    self.ir.env_reads.add(s)
            chain: tuple[str, ...] = ()
            chain_args: dict[str, Value] = {}
            chain_root = ""
            if n.id not in inner:
                links = []
                cur: Node | None = n
                while cur is not None:
                    links.append(cur)
                    cur = self.receiver_call(cur)
                if len(links) > 1:
                    links.reverse()
                    names = [self.callee_text(x) or "" for x in links]
                    chain = tuple(nm.rsplit(".", 1)[-1] for nm in names)
                    root_text = names[0].rsplit(".", 1)[0] if "." in names[0] else ""
                    chain_root = resolve(root_text, self.ir.imports) if root_text else ""
                    for x, m in zip(links, chain, strict=True):
                        xa = self.arg_nodes(x)
                        chain_args.setdefault(m, self.value_of(xa[0]) if xa else Value(empty=True))
            scope = self.scope_of.get(n.id, 0)
            self.ir.add_name(scope, callee.rsplit(".", 1)[-1])
            named = [
                a for a in args if not (a.type == "argument" and a.child_by_field_name("name"))
            ]
            self.ir.calls.append(
                Call(
                    callee=callee,
                    qualname=resolve(callee, self.ir.imports),
                    line_start=n.start_point[0] + 1,
                    line_end=n.end_point[0] + 1,
                    keys=self.keys_of(n),
                    args=tuple(self.argument(a) for a in named),
                    chain=chain,
                    chain_root=chain_root,
                    chain_args=chain_args,
                    outermost=n.id not in inner,
                    assigned=self.assigned_name(n),
                    in_loop=n.id in loop_ids,
                    scope=scope,
                    func=self.func_of.get(n.id, ""),
                )
            )

    # ------------------------------------------------------------------ ADR-0043 F11a
    def bases(self, n: Node) -> list[str]:
        """The class's base types as written, generic arguments dropped."""
        found: list[Node] = []
        for c in n.children:
            if c.type == "class_heritage":  # TS/JS: extends_clause value
                found += [
                    v
                    for e in c.children
                    if e.type == "extends_clause"
                    for v in [e.child_by_field_name("value")]
                    if v is not None
                ]
            elif c.type in ("superclass", "base_list"):  # Java extends; C# : Base, IFace
                found += c.named_children
        return [t for t in (_text(b).split("<", 1)[0].strip() for b in found) if t]

    def base_call_node(self, body: Node) -> Node | None:
        """The first base-constructor call in the class body, not entering nested classes."""
        stack = list(body.children)
        while stack:
            n = stack.pop(0)
            if n.type in _CLASSES:
                continue
            fn = n.child_by_field_name("function") or n.child_by_field_name("constructor")
            if n.type in ("call_expression", "explicit_constructor_invocation") and (
                fn is not None and fn.type == "super"
            ):
                return n
            if n.type == "constructor_initializer" and any(c.type == "base" for c in n.children):
                return n
            stack.extend(n.children)
        return None

    def classes(self, root: Node) -> None:
        for n in _walk(root):
            if n.type not in _CLASSES:
                continue
            name = _text(n.child_by_field_name("name"))
            bases = self.bases(n)
            if not name or not bases or name in self.ir.classes:
                continue
            body = n.child_by_field_name("body")
            b = self.base_call_node(body) if body is not None else None
            call = None
            if b is not None:
                named = [
                    a
                    for a in self.arg_nodes(b)
                    if not (a.type == "argument" and a.child_by_field_name("name"))
                ]
                call = Call(
                    callee="super",
                    qualname="super",
                    line_start=b.start_point[0] + 1,
                    line_end=b.end_point[0] + 1,
                    keys=self.keys_of(b),
                    args=tuple(self.argument(a) for a in named),
                )
            self.ir.classes[name] = ClassDef(
                name,
                n.start_point[0] + 1,
                tuple((t, resolve(t, self.ir.imports)) for t in bases),
                call,
            )

    # ------------------------------------------------------------------ ADR-0027 (TS/JS)
    def argument(self, node: Node) -> Value:
        v = self.value_of(node)
        if self.lang is not TS:
            return v
        ref = self.dotted(node) if node.type in ("identifier", "member_expression") else None
        values = tuple(s for _, m in v.members for s in m.strings)
        return replace(v, ref=ref or "", contains=self.contained(node), values=values)

    def contained(self, node: Node | None) -> tuple[str, ...]:
        """A name, an array's elements and spreads, a conditional's branches (ADR-0027 O3)."""
        if node is None:
            return ()
        if node.type in ("spread_element", "parenthesized_expression"):
            kids = node.named_children
            return self.contained(kids[0]) if kids else ()
        if node.type == "array":
            return tuple(n for c in node.named_children for n in self.contained(c))
        if node.type == "ternary_expression":
            return self.contained(node.child_by_field_name("consequence")) + self.contained(
                node.child_by_field_name("alternative")
            )
        name = self.dotted(node) if node.type in ("identifier", "member_expression") else None
        return (name,) if name else ()

    def params(self, n: Node) -> tuple[str, ...]:
        single = n.child_by_field_name("parameter")
        if single is not None:
            return (_text(single),)
        out = []
        for p in (n.child_by_field_name("parameters") or n).named_children:
            pat = p.child_by_field_name("pattern") if p.type.endswith("_parameter") else p
            out.append(_text(pat) if pat is not None and pat.type == "identifier" else "")
        return tuple(out) if n.child_by_field_name("parameters") is not None else ()

    def names_in(self, *nodes: Node) -> tuple[str, ...]:
        """The plain identifiers read inside ``nodes``, in source order, once each."""
        seen: dict[str, None] = {}
        for top in nodes:
            for n in sorted(_walk(top), key=lambda x: x.start_byte):
                if n.type == "identifier":
                    seen.setdefault(_text(n), None)
        return tuple(seen)

    def array_items(self, node: Node | None) -> tuple[tuple[str, str], ...] | None:
        """ADR-0045 F12a: an array literal's items in order (string literals, and names spread
        into it or written in it); None when ``node`` is not an array literal."""
        if node is None or node.type != "array":
            return None
        out: list[tuple[str, str]] = []
        for e in node.named_children:
            inner = e.named_children[0] if e.type == "spread_element" and e.named_children else e
            text = self.string_value(inner)
            if text is not None and inner.type == "string":
                out.append(("w", text))
            elif (sub := self.array_items(inner)) is not None:
                out += sub
            elif inner.type == "identifier":
                out.append(("n", _text(inner)))
        return tuple(out)

    def added_items(self, a: Node) -> tuple[tuple[str, str], ...]:
        """The items one argument of ``push`` / ``concat`` adds: a string, or an array's items."""
        text = self.string_value(a)
        if text is not None and a.type == "string":
            return (("w", text),)
        return self.array_items(a) or ()

    def arrays(self, own: list[Node], scope: int, func: str) -> None:
        """ADR-0045 F12a: array bindings, additions and derived locals in one function body."""
        for n in own:
            line = n.start_point[0] + 1
            if n.type in ("variable_declarator", "assignment_expression"):
                target = n.child_by_field_name("name") or n.child_by_field_name("left")
                value = n.child_by_field_name("value") or n.child_by_field_name("right")
                if target is None or value is None or target.type != "identifier":
                    continue
                name = _text(target)
                items = self.array_items(value)
                if items is None:  # derived: a call on other names, a join, a spread
                    items = tuple(("n", k) for k in self.names_in(value) if k != name)
                if items:
                    self.ir.arrays.append(ArrayBind(scope, func, name, line, items))
            elif n.type == "augmented_assignment_expression":
                target = n.child_by_field_name("left")
                items = self.array_items(n.child_by_field_name("right"))
                if target is not None and target.type == "identifier" and items:
                    self.ir.arrays.append(ArrayBind(scope, func, _text(target), line, items, False))
            elif n.type == "call_expression":
                fn = n.child_by_field_name("function")
                if fn is None or fn.type != "member_expression":
                    continue
                obj = fn.child_by_field_name("object")
                prop = fn.child_by_field_name("property")
                if obj is None or prop is None or obj.type != "identifier":
                    continue
                if _text(prop) not in ("push", "unshift", "concat", "append", "extend"):
                    continue
                items = tuple(it for a in self.arg_nodes(n) for it in self.added_items(a))
                if items:
                    self.ir.arrays.append(ArrayBind(scope, func, _text(obj), line, items, False))

    def objects(self, root: Node) -> None:
        """ADR-0048 F15: locals bound to an object literal or initializer, per function."""
        for n in _walk(root):
            if n.type not in ("variable_declarator", "assignment_expression"):
                continue
            target = n.child_by_field_name("name") or n.child_by_field_name("left")
            value = n.child_by_field_name("value") or n.child_by_field_name("right")
            if value is None and target is not None:  # C#: name, then the value
                value = next((c for c in reversed(n.named_children) if c != target), None)
            if target is None or value is None or target.type != "identifier":
                continue
            bound = self.value_of(value)
            if bound.members:
                line = n.start_point[0] + 1
                self.ir.objects.append(
                    ObjectBind(self.scope_of.get(n.id, 0), _text(target), line, bound)
                )

    def own(self, node: Node) -> Iterator[Node]:
        """One function body's nodes (or the module's), not entering nested functions."""
        stack = list(node.children)
        while stack:
            n = stack.pop()
            if n.type in self.lang.functions or n.type == "class_declaration":
                continue
            yield n
            stack.extend(n.children)

    def drawn(self, node: Node) -> tuple[str, str] | None:
        """``m[k]``, ``m.get(k)``, ``X.find(v => v.name === k)`` -> (base, how)."""
        while node.type in ("await_expression", "parenthesized_expression", "non_null_expression"):
            if not node.named_children:
                return None
            node = node.named_children[0]
        if node.type == "subscript_expression":
            base = self.dotted(node.child_by_field_name("object"))
            index = node.child_by_field_name("index")
            literal = index is not None and index.type in ("string", "number")
            return (base, "index" if literal else "key") if base else None
        if node.type != "call_expression":
            return None
        fn = node.child_by_field_name("function")
        if fn is None or fn.type != "member_expression":
            return None
        method = _text(fn.child_by_field_name("property"))
        base = self.dotted(fn.child_by_field_name("object"))
        args = self.arg_nodes(node)
        if not base or not args:
            return None
        if method == "get" and args[0].type not in ("string", "number"):
            return base, "key"
        if method == "find" and args[0].type == "arrow_function":
            v = self.params(args[0])
            if v and v[0] and self.compares_name(args[0], v[0]):
                return base, "name"
        return None

    def compares_name(self, node: Node, var: str) -> bool:
        for n in _walk(node):
            if n.type == "binary_expression" and _text(n.child_by_field_name("operator")) in (
                "===",
                "==",
            ):
                for side in (n.child_by_field_name("left"), n.child_by_field_name("right")):
                    if side is not None and _text(side) == f"{var}.name":
                        return True
        return False

    def called_on(self, call: Node) -> list[Node]:
        out = []
        fn = call.child_by_field_name("function")
        if fn is not None and fn.type == "member_expression":
            obj = fn.child_by_field_name("object")
            if obj is not None:
                out.append(obj)
        for a in self.arg_nodes(call):
            out.append(
                a.named_children[0] if a.type == "spread_element" and a.named_children else a
            )
        return out

    def name_map(self, value: Node) -> str | None:
        """``Object.fromEntries(X.map(v => [v.name, v]))`` or ``new Map(...)`` -> X."""
        if value.type not in ("call_expression", "new_expression"):
            return None
        callee = self.dotted(self.callee_node(value))
        args = self.arg_nodes(value)
        if callee not in ("Object.fromEntries", "Map") or len(args) != 1:
            return None
        inner = args[0]
        fn = inner.child_by_field_name("function") if inner.type == "call_expression" else None
        if fn is None or fn.type != "member_expression":
            return None
        if _text(fn.child_by_field_name("property")) != "map":
            return None
        arrows = self.arg_nodes(inner)
        if len(arrows) != 1 or arrows[0].type != "arrow_function":
            return None
        v = self.params(arrows[0])
        body = arrows[0].child_by_field_name("body")
        if not (v and v[0] and body is not None and body.type == "array"):
            return None
        pair = [_text(c) for c in body.named_children]
        if pair != [f"{v[0]}.name", v[0]]:
            return None
        return self.dotted(fn.child_by_field_name("object"))

    def facts(self, root: Node) -> None:
        """Functions, name maps, aliases and draws, per function body and the module."""
        if self.lang is not TS:
            return
        bodies = [root] + [n for n in _walk(root) if n.type in self.lang.functions]
        for body in bodies:
            scope = self.scope_of.get(body.id, 0)
            func = self.func_of.get(body.id, "") if body is not root else ""
            if body is not root and func and self.function_name(body) == func:
                params = self.params(body)
                self.ir.functions.setdefault(
                    func, FuncDef(func, body.start_point[0] + 1, scope, params, params)
                )
            own = list(self.own(body))
            self.arrays(own, scope, func)
            local: dict[str, tuple[str, str]] = {}
            for n in own:
                if n.type != "variable_declarator":
                    continue
                target = n.child_by_field_name("name")
                value = n.child_by_field_name("value")
                if target is None or value is None or target.type != "identifier":
                    continue
                name = _text(target)
                source = self.name_map(value)
                drawn = self.drawn(value)
                if source:
                    self.ir.name_maps.append(NameMap(scope, name, source))
                elif drawn:
                    local[name] = drawn
                else:
                    sources = tuple(s for s in self.contained(value) if s != name)
                    if sources:
                        self.ir.aliases.append(Alias(scope, name, sources))
            seen: set[tuple[str, str]] = set()
            for n in own:
                if n.type == "call_expression":
                    for e in self.called_on(n):
                        d = self.drawn(e) or (
                            local.get(_text(e)) if e.type == "identifier" else None
                        )
                        if d and d not in seen:
                            seen.add(d)
                            self.ir.draws.append(Draw(scope, func, *d))
                elif n.type == "for_in_statement":
                    left = n.child_by_field_name("left")
                    base = self.dotted(n.child_by_field_name("right"))
                    loop_body = n.child_by_field_name("body")
                    var = _text(left) if left is not None and left.type == "identifier" else ""
                    if not (base and var and loop_body is not None):
                        continue
                    calls_on = any(
                        c.type == "call_expression"
                        and any(_text(e) == var for e in self.called_on(c))
                        for c in _walk(loop_body)
                    )
                    if (
                        calls_on
                        and self.compares_name(loop_body, var)
                        and (base, "name") not in seen
                    ):
                        seen.add((base, "name"))
                        self.ir.draws.append(Draw(scope, func, base, "name"))


_MEMBERS = ("member_expression", "selector_expression", "field_access")
_COMPARE = frozenset({"==", "===", "!=", "!=="})
_EQUALS = frozenset({"equals", "equalsIgnoreCase"})


_CLASSES = frozenset({"class_declaration", "class"})  # ADR-0043: TS/JS, Java and C#


def _folded(name: str) -> str:
    return name.replace("_", "").lower()


_LITERALS = frozenset(
    {"true", "false", "null", "undefined", "nil", "number", "decimal_integer_literal"}
    | {"null_literal", "int_literal", "float_literal", "decimal_floating_point_literal"}
)


def _is_literal(node: Node | None, lang: Lang) -> bool:
    return node is not None and (node.type in _LITERALS or node.type in lang.strings)


def _unparen(node: Node) -> tuple[Node, Node | None]:
    """The node with any parentheses around it, and the parent outside them."""
    up = node.parent
    while up is not None and up.type == "parenthesized_expression":
        node, up = up, up.parent
    return node, up


class _Dispatches:
    """ADR-0042 rule 3 for TypeScript/JavaScript, Go and Java: a loop over a collection whose
    body uses each element's name (compared, switched on, indexed with or passed to a call)."""

    def __init__(self, front: _Front) -> None:
        self.front = front

    def base(self, node: Node | None) -> str | None:
        """The collection as a dotted name; a call without arguments counts as its callee."""
        if node is None:
            return None
        d = self.front.dotted(node)
        if d:
            return d
        if node.type == "method_invocation":  # java: resp.toolCalls()
            obj, name = node.child_by_field_name("object"), node.child_by_field_name("name")
            args = node.child_by_field_name("arguments")
            base = self.front.dotted(obj) if obj is not None else None
            if base and name is not None and args is not None and not args.named_children:
                return f"{base}.{_text(name)}"
        if node.type == "call_expression":  # ts/go: resp.toolCalls()
            fn, args = node.child_by_field_name("function"), node.child_by_field_name("arguments")
            if fn is not None and args is not None and not args.named_children:
                return self.front.dotted(fn)
        return None

    def loop_var(self, n: Node) -> tuple[str, Node | None, Node | None] | None:
        if n.type == "for_in_statement":  # ts: for (const x of xs)
            left, op = n.child_by_field_name("left"), n.child_by_field_name("operator")
            if left is None or left.type != "identifier" or op is None or _text(op) != "of":
                return None
            return _text(left), n.child_by_field_name("right"), n.child_by_field_name("body")
        if n.type == "enhanced_for_statement":  # java: for (T x : xs)
            name = n.child_by_field_name("name")
            if name is None:
                return None
            return _text(name), n.child_by_field_name("value"), n.child_by_field_name("body")
        if n.type == "for_statement" and self.front.lang is GO:  # go: for _, x := range xs
            clause = next((c for c in n.named_children if c.type == "range_clause"), None)
            left = clause.child_by_field_name("left") if clause is not None else None
            if clause is None or left is None:
                return None
            names = [c for c in left.named_children if c.type == "identifier"]
            if len(names) != 2 or len(left.named_children) != 2:
                return None
            return (
                _text(names[1]),
                clause.child_by_field_name("right"),
                n.child_by_field_name("body"),
            )
        return None

    def reads_name(self, node: Node, var: str) -> bool:
        """``x.name``, ``x.Function.Name``, java ``x.name()`` / ``x.getName()``."""
        if node.type in _MEMBERS:
            d = self.front.dotted(node) or ""
            parts = d.split(".")
            return len(parts) > 1 and parts[0] == var and _folded(parts[-1]) in NAME_READS
        if node.type == "method_invocation":
            obj, name = node.child_by_field_name("object"), node.child_by_field_name("name")
            args = node.child_by_field_name("arguments")
            root = (self.front.dotted(obj) or "").split(".")[0] if obj is not None else ""
            return (
                root == var
                and name is not None
                and _folded(_text(name)) in NAME_READS
                and args is not None
                and not args.named_children
            )
        return False

    def literal(self, node: Node | None) -> bool:
        return node is not None and node.type in self.front.lang.strings

    def ends_loop(self, stmt: Node) -> bool:
        """``break``, ``continue``, ``return`` or ``flag = <literal>`` (ADR-0042 A1)."""
        if stmt.type in ("break_statement", "continue_statement", "return_statement"):
            return True
        if stmt.type == "expression_statement" and stmt.named_children:
            stmt = stmt.named_children[0]
        if stmt.type == "assignment_expression":  # ts, java
            return _is_literal(stmt.child_by_field_name("right"), self.front.lang)
        if stmt.type == "assignment_statement":  # go
            right = stmt.child_by_field_name("right")
            values = right.named_children if right is not None else []
            return len(values) == 1 and _is_literal(values[0], self.front.lang)
        return False

    def stop_check(self, cmp: Node) -> bool:
        """ADR-0042 A1: ``if (<name> == "literal") { <only ends the loop> }``, no ``else``; the
        comparison is the condition or one operand of an ``&&`` that forms it."""
        if cmp.type == "binary_expression":
            sides = (cmp.child_by_field_name("left"), cmp.child_by_field_name("right"))
            if not any(self.literal(x) for x in sides):
                return False
        else:  # java "x".equals(name) / name.equals("x")
            args = cmp.child_by_field_name("arguments")
            values = args.named_children if args is not None else []
            if not (
                self.literal(cmp.child_by_field_name("object"))
                or any(self.literal(v) for v in values)
            ):
                return False
        cond, up = _unparen(cmp)
        if up is not None and up.type == "binary_expression":
            op = up.child_by_field_name("operator")
            if op is not None and _text(op) == "&&":
                cond, up = _unparen(up)
        if up is None or up.type != "if_statement":
            return False
        test = up.child_by_field_name("condition")
        if test is None or test.id != cond.id or up.child_by_field_name("alternative"):
            return False
        body = up.child_by_field_name("consequence")
        if body is None:
            return False
        stmts = [body]
        while len(stmts) == 1 and stmts[0].type in ("statement_block", "block", "statement_list"):
            stmts = [c for c in stmts[0].named_children if "comment" not in c.type]
        return all(self.ends_loop(x) for x in stmts)

    def used(self, node: Node) -> bool:
        parent = node.parent
        if parent is not None and parent.type == "parenthesized_expression":
            node, parent = parent, parent.parent
        if parent is None:
            return False
        t = parent.type
        if t == "binary_expression":
            op = parent.child_by_field_name("operator")
            return op is not None and _text(op) in _COMPARE and not self.stop_check(parent)
        if t in ("arguments", "argument_list"):
            call = parent.parent  # java: "run".equals(x.getName())
            name = call.child_by_field_name("name") if call is not None else None
            if call is not None and call.type == "method_invocation" and _text(name) in _EQUALS:
                return not self.stop_check(call)
            return True
        if t in ("subscript_expression", "index_expression"):
            idx = parent.child_by_field_name("index")
            return idx is not None and idx.id == node.id
        if t in ("switch_statement", "expression_switch_statement"):
            value = parent.child_by_field_name("value")
            return value is not None and value.id == node.id
        if t == "switch_expression":
            cond = parent.child_by_field_name("condition")
            return cond is not None and cond.id == node.id
        if t == "method_invocation":  # java: x.getName().equals("run")
            obj, name = parent.child_by_field_name("object"), parent.child_by_field_name("name")
            return (
                obj is not None
                and obj.id == node.id
                and name is not None
                and (_text(name) in _EQUALS)
                and not self.stop_check(parent)
            )
        return False

    def body_dispatches(self, body: Node, var: str) -> bool:
        nodes = list(_walk(body))
        locals_: set[str] = set()
        for n in nodes:
            target = value = None
            if n.type == "variable_declarator":
                target, value = n.child_by_field_name("name"), n.child_by_field_name("value")
            elif n.type == "short_var_declaration":
                left, right = n.child_by_field_name("left"), n.child_by_field_name("right")
                lhs = left.named_children if left is not None else []
                rhs = right.named_children if right is not None else []
                if len(lhs) == 1 and len(rhs) == 1:
                    target, value = lhs[0], rhs[0]
            if (
                target is not None
                and value is not None
                and target.type == "identifier"
                and self.reads_name(value, var)
            ):
                locals_.add(_text(target))
        return any(
            (self.reads_name(n, var) or (n.type == "identifier" and _text(n) in locals_))
            and self.used(n)
            for n in nodes
        )

    def record(self, root: Node) -> None:
        if self.front.lang not in (TS, GO, JAVA):
            return
        for n in _walk(root):
            loop = self.loop_var(n)
            if loop is None:
                continue
            var, coll, body = loop
            base = self.base(coll)
            if base and body is not None and self.body_dispatches(body, var):
                scope = self.front.scope_of.get(n.id, 0)
                func = self.front.func_of.get(n.id, "")
                self.front.ir.dispatches.append(Dispatch(scope, func, base))


def parse_tree_sitter(source: bytes, path: str) -> FileIR | None:
    grammar = grammar_for(path)
    if grammar is None:
        return None
    lang = _LANG[grammar]
    tree = _parser(grammar).parse(source)
    ir = FileIR(language=lang.name, path=path)
    front = _Front(lang, ir)
    front.scopes(tree.root_node)
    front.imports(tree.root_node)
    front.calls(tree.root_node)
    front.facts(tree.root_node)
    front.objects(tree.root_node)  # ADR-0048 F15
    front.classes(tree.root_node)  # ADR-0043 F11a
    _Dispatches(front).record(tree.root_node)  # ADR-0042
    loop_flows(tree.root_node, front)  # ADR-0044 F17
    return ir
