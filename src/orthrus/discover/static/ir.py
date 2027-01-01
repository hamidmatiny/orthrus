"""The small IR every language front-end produces (ADR-0010 O2).

Comments, strings and docstrings never produce IR, so they can never produce a finding.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Value:
    """What a front-end can see in an argument: identifiers, string literals, mapping keys."""

    identifiers: tuple[str, ...] = ()
    strings: tuple[str, ...] = ()
    keys: tuple[str, ...] = ()  # property/field keys when the value is an object/dict literal
    empty: bool = False  # an empty list/array/object literal
    # ADR-0019: an object initializer's or literal's key/value pairs, nested; a boolean literal.
    members: tuple[tuple[str, Value], ...] = ()
    truth: bool | None = None
    # ADR-0027: the dotted name when the value is written as a bare name, and the names a list or
    # spread written in it contains (``[*tools, extra]`` -> tools, extra).
    ref: str = ""
    contains: tuple[str, ...] = ()
    values: tuple[str, ...] = ()  # ADR-0027 F09b: string literals among a mapping's values
    # ADR-0045 F12a: the names read in a template or f-string's substitutions, and an f-string's
    # literal text (a TS template's text is already in ``strings``).
    interpolated: tuple[str, ...] = ()
    template: str = ""
    # ADR-0048 F15: the callee's last name, generics dropped, when the value is a call or a
    # constructor with no arguments, no elements and no members (``list()``, ``new List<T>()``).
    bare_call: str = ""

    @property
    def is_nonempty(self) -> bool:
        return not self.empty

    def member(self, path: str) -> Value | None:
        """The value at a dotted member path (``ChatOptions.Tools``), if written literally."""
        v: Value | None = self
        for part in path.split("."):
            v = next((m for k, m in v.members if k == part), None) if v is not None else None
        return v


@dataclass(frozen=True)
class ObjectBind:
    """ADR-0048 F15: in one function (``scope``), a local bound to an object literal or
    initializer (``var o = new Options { A = x }``) at ``line``."""

    scope: int
    name: str
    line: int
    value: Value


@dataclass(frozen=True)
class Call:
    callee: str  # dotted text as written, e.g. "client.messages.create", "Agent"
    qualname: str  # callee with its root resolved through imports, e.g. "agents.Agent"
    line_start: int
    line_end: int
    keys: dict[str, Value] = field(default_factory=dict)  # kwargs / object keys / named args
    args: tuple[Value, ...] = ()  # positional arguments
    chain: tuple[str, ...] = ()  # fluent chain method names (outermost call of a chain only)
    chain_root: str = ""  # dotted receiver at the root of the chain, resolved through imports
    chain_args: dict[str, Value] = field(default_factory=dict)  # method name -> its first arg
    outermost: bool = True  # False for an inner link of a fluent chain
    assigned: str | None = None  # variable the result is assigned to, if any
    in_loop: bool = False
    scope: int = 0  # first line of the outermost enclosing function or method; 0 = module level
    func: str = ""  # ADR-0027: the innermost enclosing named function; "" = module level

    def path(self) -> tuple[str, ...]:
        """The dotted call path as written: a fluent chain's root and links, else the callee.

        ``client.chat().completions().create(p)`` -> ``client.chat.completions.create``.
        """
        if self.chain and self.outermost:
            root = tuple(p for p in self.chain_root.split(".") if p)
            return root + self.chain
        return tuple(p for p in self.callee.split(".") if p and p != "<expr>")

    @property
    def last(self) -> str:
        return self.callee.rsplit(".", 1)[-1]

    def anchor_token(self) -> str:
        """The token on ``line_start`` an anchor ends at: the chain's first link or the callee."""
        return self.chain[0] if self.chain else self.last

    def name_value(self) -> str | None:
        v = self.keys.get("name") or self.keys.get("Name")
        return v.strings[0] if v and v.strings else None


@dataclass(frozen=True)
class Decorator:
    target: str  # the decorated function's name
    name: str  # dotted decorator text, e.g. "agent.tool", "function_tool", "Tool"
    line: int


@dataclass(frozen=True)
class FuncDef:
    """A named function or method (ADR-0027): its scope and its parameters, ``self`` dropped."""

    name: str
    line: int
    scope: int
    params: tuple[str, ...]  # positional, in order
    keywords: tuple[str, ...] = ()  # every parameter a caller may name


@dataclass(frozen=True)
class NameMap:
    """``target = {v.name: v for v in source}`` (ADR-0027 O3)."""

    scope: int
    target: str
    source: str


@dataclass(frozen=True)
class Alias:
    """``target = <a value containing sources>``, one assignment (ADR-0027 O3)."""

    scope: int
    target: str
    sources: tuple[str, ...]


@dataclass(frozen=True)
class Draw:
    """A value drawn from ``base`` is called on, as receiver or argument, directly or through one
    local assignment (ADR-0027 O3). ``how``: ``key`` (non-literal key or ``.get``), ``index``
    (literal subscript) or ``name`` (iteration comparing ``.name``)."""

    scope: int
    func: str
    base: str
    how: str


@dataclass(frozen=True)
class Dispatch:
    """A loop over ``base`` whose body uses each element's name (ADR-0042 rule 3): compares it,
    switches on it, indexes with it or passes it to a call, directly or through one local."""

    scope: int
    func: str
    base: str


@dataclass(frozen=True)
class ClassDef:
    """A class declared in the file (ADR-0043 F11a): its base classes, each as written and
    resolved through the file's imports, and the base-constructor call inside it, if any
    (``super().__init__(...)``, ``super(...)``, ``base(...)``)."""

    name: str
    line: int
    bases: tuple[tuple[str, str], ...]
    base_call: Call | None = None


@dataclass(frozen=True)
class ArrayBind:
    """ADR-0045 F12a: in one function, an array bound to ``name`` (its literal), a later addition
    to it (push, append, extend, ``+=``, concat), or a local derived from other names (a call on
    them, a spread). ``items`` keeps order: ``("w", word)`` for a string literal, ``("n", name)``
    for a name spread or read there."""

    scope: int
    func: str
    name: str
    line: int
    items: tuple[tuple[str, str], ...]
    resets: bool = True  # a binding starts the array afresh; an addition extends it


# ADR-0044 F17: a lookup key's reads, sel and inner calls.
Key = tuple[tuple[str, ...], tuple[str, ...], tuple[int, ...]]


@dataclass(frozen=True)
class FlowEvent:
    """ADR-0044 F17: one effect inside a loop statement, with the values it reads.

    ``kind`` is ``call`` (a call; ``targets`` are the names its result is assigned to),
    ``assign`` (``targets`` get a value, including a loop variable from its collection) or ``add``
    (``targets`` is the one collection an item is appended, pushed, added or extended to).
    ``reads``: dotted names read in the value (for a call, its receiver, callee name and
    arguments), never inside a nested call; ``inner``: ids of the calls written directly in the
    value; ``sel``: dotted bases whose name, action or type field is read there (rule 5);
    ``lookups``: per lookup with a non-literal key (index, get, getattr, reflection), the key's
    reads, sel and inner calls; ``role``: the value carries a message role (rule 1c);
    ``cond_reads``, ``cond_sel`` and ``cond_inner``: what the enclosing branch conditions
    inside the loop read."""

    id: int
    kind: str
    line: int
    line_end: int = 0
    callee: str = ""
    targets: tuple[str, ...] = ()
    reads: tuple[str, ...] = ()
    sel: tuple[str, ...] = ()
    inner: tuple[int, ...] = ()
    lookups: tuple[Key, ...] = ()
    role: bool = False
    cond_reads: tuple[str, ...] = ()
    cond_sel: tuple[str, ...] = ()
    cond_inner: tuple[int, ...] = ()


@dataclass(frozen=True)
class LoopFlow:
    """ADR-0044 F17: the events of one outermost loop statement of a function (nested loops
    included), and the function's span."""

    scope: int
    func: str
    line: int
    func_start: int
    func_end: int
    events: tuple[FlowEvent, ...]


# ADR-0042: the folded member and accessor names that read a tool call's name.
NAME_READS = frozenset({"name", "toolname", "functionname", "getname", "gettoolname"})


@dataclass
class FileIR:
    language: str
    path: str
    imports: dict[str, str] = field(default_factory=dict)  # local name -> qualified module.name
    modules: set[str] = field(default_factory=set)  # every imported module / namespace / path
    calls: list[Call] = field(default_factory=list)
    decorators: list[Decorator] = field(default_factory=list)
    env_reads: set[str] = field(default_factory=set)
    # ADR-0015: per scope (see Call.scope), the member names, call names, literal keys and short
    # identifier-like string literals written in code there. Comments and docstrings add nothing.
    scope_names: dict[int, set[str]] = field(default_factory=dict)
    scope_keys: dict[int, set[str]] = field(default_factory=dict)  # object/dict/struct keys

    # ADR-0016: name (last dotted segment) -> string literals bound to it anywhere in the file, by
    # assignment, a keyed field or a call holding strings (an env default: getenv("X", "codex")).
    bindings: dict[str, set[str]] = field(default_factory=dict)

    # ADR-0027: what a bound-model tool loop needs; front-ends without them leave them empty.
    functions: dict[str, FuncDef] = field(default_factory=dict)  # first definition of each name
    name_maps: list[NameMap] = field(default_factory=list)
    aliases: list[Alias] = field(default_factory=list)
    draws: list[Draw] = field(default_factory=list)
    dispatches: list[Dispatch] = field(default_factory=list)  # ADR-0042
    classes: dict[str, ClassDef] = field(default_factory=dict)  # ADR-0043: first of each name
    arrays: list[ArrayBind] = field(default_factory=list)  # ADR-0045 F12a
    objects: list[ObjectBind] = field(default_factory=list)  # ADR-0048 F15
    loops: list[LoopFlow] = field(default_factory=list)  # ADR-0044 F17

    def local_object(self, scope: int, name: str, line: int) -> Value | None:
        """The object literal last bound to local ``name`` before ``line`` in the same function
        (ADR-0048 F15); None when there is none. Other functions' locals are never read."""
        found = [o for o in self.objects if o.scope == scope and o.name == name and o.line < line]
        return max(found, key=lambda o: o.line).value if found else None

    def bind(self, name: str, values: tuple[str, ...]) -> None:
        last = name.rsplit(".", 1)[-1]
        if last and values:
            self.bindings.setdefault(last, set()).update(values)

    def add_name(self, scope: int, name: str) -> None:
        if name:
            self.scope_names.setdefault(scope, set()).add(name)

    def add_key(self, scope: int, key: str) -> None:
        if key:
            self.scope_keys.setdefault(scope, set()).add(key)

    def imports_any(self, prefixes: tuple[str, ...] | list[str]) -> bool:
        return any(m == p or under(m, p) for m in self.modules for p in prefixes)


def under(name: str, prefix: str) -> bool:
    """``name`` is inside the module or package ``prefix``: the prefix followed by ``.`` or
    ``/``. A name that only starts with the same characters is another module."""
    return name.startswith(prefix + ".") or name.startswith(prefix + "/")


def resolve(callee: str, imports: dict[str, str]) -> str:
    root, _, rest = callee.partition(".")
    if root in imports:
        return imports[root] + ("." + rest if rest else "")
    return callee
