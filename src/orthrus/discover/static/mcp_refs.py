"""K2 MCP client configs named by an explicit reference (ADR-0046 F13, pattern P5).

A JSON file is read as an MCP client config when a reference in the same scan names it:

- F13a: a shell command running a listed client with its config flag
  (``claude --mcp-config "$HERE/servers.json"``, ``copilot --additional-mcp-config @cfg.json``).
  ``$NAME`` is replaced by the script's own earlier simple assignment; a name bound to the
  script's directory (``$(dirname "$0")``, ``$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)``)
  stands for it. A relative path not under the script's directory is tried against the scan root
  first, then the script's directory.
- F13b: a plugin manifest (``.claude-plugin/plugin.json``, ``.cursor-plugin/plugin.json``) whose
  field names a path, or an array of paths, relative to the plugin root.

This module only names candidate files; the scan reads those that exist in the walk. Every
candidate is a relative, normalised path that stays inside the scan root (CLAUDE.md §0.8).
Per-reference knowledge is data (``policy/surfaces/mcp_references.yaml``).
"""

from __future__ import annotations

import posixpath
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from orthrus.discover.static.agent_cli import _strip_prefix, expand_arrays, program
from orthrus.discover.static.shell import Word, array_assigns, commands
from orthrus.policy.loader import PolicySet
from orthrus.safety.limits import Limits, check_file_size, load_json

POLICY = "surfaces/mcp_references.yaml"
_DIR = "\0dir"  # stands for the script's own directory while a path is being resolved
_ASSIGN = re.compile(
    r"^\s*(?:export\s+|local\s+|readonly\s+|declare\s+)?([A-Za-z_][A-Za-z0-9_]*)=(.*?)\s*$"
)
_VAR = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}|\$([A-Za-z_][A-Za-z0-9_]*)")
_SELF = r'"?\$(?:0|\{0\}|BASH_SOURCE|\{BASH_SOURCE\}|\{BASH_SOURCE\[0\]\})"?'
_SCRIPT_DIR = re.compile(
    rf'\$\(\s*(?:cd\s+"?\$\(\s*dirname\s+{_SELF}\s*\)"?\s*(?:&&|;)\s*pwd(?:\s+-P)?'
    rf"|dirname\s+{_SELF})\s*\)"
)


@dataclass(frozen=True)
class FlagRef:
    id: str
    executable: str
    flag: str
    prefix: str
    multiple: bool
    client: str


@dataclass(frozen=True)
class ManifestRef:
    id: str
    manifest: str
    field: str
    client: str

    def matches(self, relpath: str) -> bool:
        return relpath == self.manifest or relpath.endswith("/" + self.manifest)


@dataclass(frozen=True)
class Reference:
    """A file named by a reference: candidate paths in the order they are tried."""

    candidates: tuple[str, ...]
    ref_id: str
    client: str


def load_refs(policy: PolicySet) -> tuple[tuple[FlagRef, ...], tuple[ManifestRef, ...]]:
    entries = policy.get(POLICY).entries
    flags = tuple(
        FlagRef(e["id"], e["executable"], e["flag"], e["prefix"], bool(e["multiple"]), e["client"])
        for e in entries
        if e["kind"] == "cli_flag"
    )
    manifests = tuple(
        ManifestRef(e["id"], e["manifest"], e["field"], e["client"])
        for e in entries
        if e["kind"] == "manifest"
    )
    return flags, manifests


def inside(path: str) -> str | None:
    """``path`` normalised, or None when it is absolute or leaves the scan root."""
    if not path or path.startswith("/") or "\\" in path or "://" in path:
        return None
    norm = posixpath.normpath(path)
    if norm == "." or norm == ".." or norm.startswith("../"):
        return None
    return norm


def _unquote(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def _substitute(value: str, known: Mapping[str, str]) -> str | None:
    """``value`` with each ``$NAME`` replaced, or None when a name has no known value."""
    missing = False

    def sub(m: re.Match[str]) -> str:
        nonlocal missing
        name = m.group(1) or m.group(2)
        if name not in known:
            missing = True
            return ""
        return known[name]

    out = _VAR.sub(sub, value)
    return None if missing or "$" in out else out


def _assignments(text: str) -> list[tuple[int, str, str]]:
    """(line, name, value) for the script's simple assignments, values resolved top-down."""
    out: list[tuple[int, str, str]] = []
    known: dict[str, str] = {}
    for i, line in enumerate(text.split("\n"), 1):
        m = _ASSIGN.match(line)
        if m is None or m.group(2).startswith("("):
            continue
        name, raw = m.group(1), m.group(2)
        if raw.startswith("'"):
            value: str | None = _unquote(raw) if "$" not in raw else None
        else:
            body = _unquote(raw)
            value = _DIR if _SCRIPT_DIR.fullmatch(body) else _substitute(body, known)
        if value is None:
            known.pop(name, None)
        else:
            known[name] = value
            out.append((i, name, value))
    return out


def _known_at(assigns: Sequence[tuple[int, str, str]], line: int) -> dict[str, str]:
    known: dict[str, str] = {}
    for at, name, value in assigns:
        if at < line:
            known[name] = value
    return known


def _candidates(value: str, script_dir: str) -> tuple[str, ...]:
    if value.startswith(_DIR):
        rest = value[len(_DIR) :]
        if _DIR in rest or not rest.startswith("/"):
            return ()
        path = inside(posixpath.join(script_dir, rest[1:]) if script_dir else rest[1:])
        return (path,) if path else ()
    if _DIR in value:
        return ()
    out = [inside(value)]
    if script_dir:
        out.append(inside(posixpath.join(script_dir, value)))
    return tuple(dict.fromkeys(p for p in out if p))


def _values(ref: FlagRef, args: Sequence[Word]) -> list[Word]:
    out: list[Word] = []
    for i, w in enumerate(args):
        if w.text.startswith(ref.flag + "="):
            out.append(Word(w.text[len(ref.flag) + 1 :], w.line))
        elif w.text == ref.flag:
            for v in args[i + 1 :]:
                if v.text.startswith("-"):
                    break
                out.append(v)
                if not ref.multiple:
                    break
    return out


def shell_refs(relpath: str, text: str, flags: Sequence[FlagRef]) -> list[Reference]:
    """F13a: config files named by a listed client's flag in a shell script."""
    assigns = _assignments(text)
    arrays = array_assigns(text)
    script_dir = posixpath.dirname(relpath)
    out: list[Reference] = []
    for cmd in commands(text):
        rest = _strip_prefix(expand_arrays(cmd.words, arrays))
        if not rest:
            continue
        name = program(rest[0].text)
        for ref in flags:
            if ref.executable != name:
                continue
            for v in _values(ref, rest[1:]):
                raw = v.text
                if raw.startswith("{") or not raw.startswith(ref.prefix):
                    continue  # an inline JSON config, or not a path for this flag
                value = _substitute(raw[len(ref.prefix) :], _known_at(assigns, v.line))
                if value is None or not value.endswith(".json"):
                    continue
                found = _candidates(value, script_dir)
                if found:
                    out.append(Reference(found, ref.id, ref.client))
    return out


def manifest_refs(
    relpath: str, data: bytes, manifests: Sequence[ManifestRef], limits: Limits
) -> list[Reference]:
    """F13b: config files a plugin manifest names in its field (a path or an array of paths)."""
    ref = next((m for m in manifests if m.matches(relpath)), None)
    if ref is None:
        return []
    check_file_size(len(data), limits)
    doc = load_json(data, limits)
    value = doc.get(ref.field) if isinstance(doc, Mapping) else None
    items = value if isinstance(value, list) else [value]
    plugin_root = posixpath.dirname(posixpath.dirname(relpath))
    out: list[Reference] = []
    for item in items:
        if not isinstance(item, str) or not item.endswith(".json"):
            continue  # an inline config, a bundle or a URL: not a file named by reference
        if ".." in item.split("/") or item.startswith("/"):
            continue
        path = inside(posixpath.join(plugin_root, item) if plugin_root else item)
        if path:
            out.append(Reference((path,), ref.id, ref.client))
    return out
