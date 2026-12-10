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

    @property
    def is_nonempty(self) -> bool:
        return not self.empty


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


@dataclass
class FileIR:
    language: str
    path: str
    imports: dict[str, str] = field(default_factory=dict)  # local name -> qualified module.name
    modules: set[str] = field(default_factory=set)  # every imported module / namespace / path
    calls: list[Call] = field(default_factory=list)
    decorators: list[Decorator] = field(default_factory=list)
    env_reads: set[str] = field(default_factory=set)

    def imports_any(self, prefixes: tuple[str, ...] | list[str]) -> bool:
        return any(
            m == p or m.startswith(p + ".") or m.startswith(p + "/")
            for m in self.modules
            for p in prefixes
        )


def resolve(callee: str, imports: dict[str, str]) -> str:
    root, _, rest = callee.partition(".")
    if root in imports:
        return imports[root] + ("." + rest if rest else "")
    return callee
