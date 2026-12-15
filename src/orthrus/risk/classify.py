"""Permission evidence and approval gates for scanned agents (ADR-0029 O4, O5).

Runs at scan time, where the code is available. Every rule is policy data:
``policy/risk/permission_taxonomy.yaml`` and ``policy/risk/hitl.yaml``.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

from orthrus.discover.static.finding import StaticFinding, ToolRef
from orthrus.discover.static.ir import Call, FileIR
from orthrus.policy.loader import PolicySet

Perm = tuple[str, str]  # (class, evidence)
_RANK = {"possible": 1, "confirmed": 2}
_WRITE_MODES = ("w", "a", "x", "+")


@dataclass(frozen=True)
class Taxonomy:
    calls: Mapping[str, tuple[Mapping[str, Any], ...]]  # language -> call entries
    packages: tuple[Mapping[str, Any], ...]
    remote: tuple[Mapping[str, Any], ...]
    words: Mapping[str, tuple[Perm, ...]]
    builtins: Mapping[str, tuple[tuple[str, Perm], ...]]  # framework -> (tool, perm)
    gates: tuple[Mapping[str, Any], ...]

    @classmethod
    def from_policy(cls, policy: PolicySet) -> Taxonomy:
        entries = list(policy.get("risk/permission_taxonomy.yaml").entries)
        calls: dict[str, list[Mapping[str, Any]]] = {"python": [], "ts": []}
        words: dict[str, list[Perm]] = {}
        builtins: dict[str, list[tuple[str, Perm]]] = {}
        for e in entries:
            perm = (str(e["class"]), str(e["evidence"]))
            if e["kind"] == "call":
                calls[str(e["language"])].append(e)
            elif e["kind"] == "name":
                words.setdefault(str(e["word"]), []).append(perm)
            elif e["kind"] == "builtin":
                builtins.setdefault(str(e["framework"]), []).append((str(e["tool"]), perm))
        return cls(
            calls={k: tuple(v) for k, v in calls.items()},
            packages=tuple(e for e in entries if e["kind"] == "mcp_package"),
            remote=tuple(e for e in entries if e["kind"] == "mcp_remote"),
            words={k: tuple(v) for k, v in words.items()},
            builtins={k: tuple(sorted(v)) for k, v in builtins.items()},
            gates=tuple(policy.get("risk/hitl.yaml").entries),
        )


def strongest(perms: Iterable[Perm]) -> tuple[Perm, ...]:
    """One entry per class, keeping the strongest evidence; sorted."""
    best: dict[str, str] = {}
    for cls, ev in perms:
        if _RANK[ev] > _RANK.get(best.get(cls, ""), 0):
            best[cls] = ev
    return tuple(sorted(best.items()))


# ---------------------------------------------------------------- names
def words_of(name: str) -> tuple[str, ...]:
    """``sendEmail`` / ``send_email`` / ``send-email`` -> ("send", "email")."""
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", name)
    spaced = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", spaced)
    return tuple(w.lower() for w in re.split(r"[^A-Za-z0-9]+", spaced) if w)


def by_name(name: str, tax: Taxonomy) -> list[Perm]:
    return [p for w in words_of(name) for p in tax.words.get(w, ())]


# ---------------------------------------------------------------- tool bodies
def _qualname(call: Call) -> str:
    q = call.qualname or call.callee
    return q[len("node:") :] if q.startswith("node:") else q


def call_matches(call: Call, entry: Mapping[str, Any]) -> bool:
    match = str(entry["match"])
    if match.startswith("."):
        hit = call.callee.endswith(match)
    elif match.endswith((".", "/")):
        hit = _qualname(call).startswith(match)
    else:
        hit = _qualname(call) == match
    if hit and entry.get("write_mode"):
        mode = call.keys.get("mode")
        strings = (mode.strings if mode else ()) + (
            call.args[1].strings if len(call.args) > 1 else ()
        )
        hit = any(m in s for s in strings for m in _WRITE_MODES)
    return hit


def _spans(ir: FileIR, tool: str) -> list[tuple[int, int]]:
    """Line spans of the calls that define ``tool`` inline: assigned to it, or naming it."""
    out = []
    for c in ir.calls:
        named = c.keys.get("name")
        if c.assigned == tool or (named is not None and tool in named.strings):
            out.append((c.line_start, c.line_end))
    return out


def body_calls(ir: FileIR, tool: str) -> list[Call]:
    """Calls in the tool's body: inside a function named ``tool``, or inside an inline
    definition (``tool({ name, execute })``, ``x = StructuredTool.from_function(...)``)."""
    spans = _spans(ir, tool)
    return [
        c
        for c in ir.calls
        if c.func == tool or any(a <= c.line_start and c.line_end <= b for a, b in spans)
    ]


def by_body(ir: FileIR, tool: str, tax: Taxonomy) -> list[Perm]:
    rules = tax.calls.get(ir.language if ir.language == "python" else "ts", ())
    return [
        (str(e["class"]), str(e["evidence"]))
        for c in body_calls(ir, tool)
        for e in rules
        if call_matches(c, e)
    ]


# ---------------------------------------------------------------- gates
def _language(ir: FileIR) -> str:
    return "python" if ir.language == "python" else "ts"


def gates_in(ir: FileIR, tools: Sequence[str], tax: Taxonomy) -> tuple[str, ...]:
    """``<signature id>:<tool>`` for tool-level gates, ``<signature id>:*`` for agent-level."""
    found: set[str] = set()
    lang = _language(ir)
    for sig in tax.gates:
        if sig["language"] != lang:
            continue
        if sig["kind"] == "compile_kwarg":
            for c in ir.calls:
                v = c.keys.get(str(sig["keyword"]))
                if c.callee.endswith(".compile") and v is not None and not v.empty:
                    found.add(f"{sig['id']}:*")
            continue
        for tool in tools:
            if sig["kind"] == "kwarg_true":
                for c in ir.calls:
                    v = c.keys.get(str(sig["keyword"]))
                    if (
                        _qualname(c) == sig["match"]
                        and v is not None
                        and v.truth is True
                        and (c.func == tool or c.assigned == tool or _names(c, tool))
                    ):
                        found.add(f"{sig['id']}:{tool}")
            elif any(_qualname(c) == sig["match"] for c in body_calls(ir, tool)):
                found.add(f"{sig['id']}:{tool}")
    return tuple(sorted(found))


def _names(call: Call, tool: str) -> bool:
    named = call.keys.get("name")
    return named is not None and tool in named.strings


# ---------------------------------------------------------------- findings
def classify(f: StaticFinding, tax: Taxonomy, ir: FileIR | None = None) -> StaticFinding:
    """The finding with permission evidence on each tool, and its gates. Detected tools only:
    CLI built-ins are added to the inventory agent (``builtin_tools``), so the benchmark's
    ``tools`` attribute keeps measuring what detectors found."""
    tools = []
    for t in f.tools:
        perms = list(t.permissions) + by_name(t.name, tax)  # keeps evidence already found
        if t.source == "mcp_server":
            perms += [
                (str(e["class"]), str(e["evidence"]))
                for e in tax.packages
                if str(e["package"]) in t.packages
            ]
            if t.remote:
                perms += [(str(e["class"]), str(e["evidence"])) for e in tax.remote]
        elif t.source == "function" and ir is not None:
            perms += by_body(ir, t.name, tax)
        tools.append(replace(t, permissions=strongest(perms)))
    merged: dict[tuple[str, str], ToolRef] = {}
    for t in tools:
        key = (t.name, t.source)
        prev = merged.get(key)
        merged[key] = (
            t
            if prev is None
            else replace(t, permissions=strongest(prev.permissions + t.permissions))
        )
    found = gates_in(ir, [t.name for t in f.tools if t.source == "function"], tax) if ir else ()
    gates = tuple(sorted(set(f.gates) | set(found)))
    return replace(f, tools=tuple(merged[k] for k in sorted(merged)), gates=gates)


def package_names(tokens: Iterable[object]) -> tuple[str, ...]:
    """Package names among an MCP server's command and args, without a version suffix.

    Only used for matching; never written to any output (an arg may hold a secret, S1)."""
    out = []
    for tok in tokens:
        if not isinstance(tok, str) or tok.startswith("-") or "=" in tok:
            continue
        base = tok.rsplit("/", 1)[-1] if tok.startswith(("/", ".")) else tok
        at = base.find("@", 1)
        out.append(base[:at] if at > 0 else base)
    return tuple(sorted(set(out)))


def builtin_tools(kind: str, framework: str | None, tax: Taxonomy) -> tuple[ToolRef, ...]:
    """A coding-agent CLI's built-in tools (ADR-0029 O4(d)). An MCP entry's framework is its
    client, not an agent that runs the client's tools, so MCP entries get none."""
    if kind == "mcp_server_config":
        return ()
    return tuple(
        ToolRef(tool, "builtin", permissions=(perm,))
        for tool, perm in tax.builtins.get(framework or "", ())
    )
