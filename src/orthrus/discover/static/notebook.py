"""Jupyter notebooks read as Python (ADR-0047 F14, pattern P3).

A notebook (nbformat 4) is JSON. Its Python code cells are joined into one module, in order, so an
import in an earlier cell resolves a call in a later one, as in the running kernel. Each line of
that module is mapped back to the line of the notebook file that holds its JSON string, so findings
are reported at the notebook's own lines. Markdown and raw cells and every cell's outputs are never
read (ADR-0002 D2). Nothing in the notebook is executed.
"""

from __future__ import annotations

import ast
import bisect
import json
import re
from dataclasses import dataclass
from typing import Any

from orthrus.errors import ParseError
from orthrus.safety.limits import Limits, load_json

_WS = re.compile(r"[ \t\n\r]*")
_STRING = re.compile(r'"(?:[^"\\]|\\.)*"')
_NUMBER = re.compile(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][-+]?[0-9]+)?")
_PIECES = re.compile(r"[^\n]*\n|[^\n]+")  # a source string's lines, each keeping its "\n"
_IPYTHON = ("%", "!")  # line magics and shell escapes: read as blank lines


class _Str(str):
    """A JSON string with the 1-based line of the file it starts on."""

    line: int


@dataclass(frozen=True)
class Notebook:
    source: str  # the joined Python module
    lines: tuple[int, ...]  # lines[i] is the notebook file's line for module line i + 1

    def file_line(self, line: int) -> int:
        """The notebook line for a module line (1-based)."""
        return self.lines[line - 1]


class _Positions:
    """A JSON reader for text already validated by ``load_json``; strings carry their line."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.breaks = [i for i, ch in enumerate(text) if ch == "\n"]

    def line(self, at: int) -> int:
        return bisect.bisect_right(self.breaks, at - 1) + 1

    def _skip(self, at: int) -> int:
        match = _WS.match(self.text, at)
        return match.end() if match else at

    def value(self, at: int) -> tuple[Any, int]:
        at = self._skip(at)
        ch = self.text[at]
        if ch == '"':
            token = _STRING.match(self.text, at)
            if token is None:
                raise ParseError("invalid JSON")
            out, end = _Str(json.loads(token.group())), token.end()
            out.line = self.line(at)
            return out, end
        if ch == "{":
            obj: dict[str, Any] = {}
            at = self._skip(at + 1)
            if self.text[at] == "}":
                return obj, at + 1
            while True:
                key, at = self.value(at)
                at = self._skip(at) + 1  # the ':'
                obj[str(key)], at = self.value(at)
                at = self._skip(at)
                if self.text[at] == "}":
                    return obj, at + 1
                at += 1  # the ','
        if ch == "[":
            items: list[Any] = []
            at = self._skip(at + 1)
            if self.text[at] == "]":
                return items, at + 1
            while True:
                item, at = self.value(at)
                items.append(item)
                at = self._skip(at)
                if self.text[at] == "]":
                    return items, at + 1
                at += 1
        for word, val in (("true", True), ("false", False), ("null", None)):
            if self.text.startswith(word, at):
                return val, at + len(word)
        match = _NUMBER.match(self.text, at)
        if match is None:
            raise ParseError("invalid JSON")
        return match.group(), match.end()


def _language(meta: Any) -> str | None:
    """The kernel's language: ``kernelspec.language``, else ``language_info.name``."""
    if not isinstance(meta, dict):
        return None
    for key, field in (("kernelspec", "language"), ("language_info", "name")):
        part = meta.get(key)
        value = part.get(field) if isinstance(part, dict) else None
        if isinstance(value, str) and value.strip():
            return value.strip().lower()
    return None


def _cell_lines(source: Any) -> list[tuple[str, int]]:
    """A cell's lines, each with the file line of the JSON string it starts in."""
    parts = source if isinstance(source, list) else [source]
    out: list[tuple[str, int]] = []
    current, at = "", 0
    for part in parts:
        if not isinstance(part, _Str):
            return []  # not nbformat: the cell is left out
        for piece in _PIECES.findall(part):
            if not current:
                at = part.line
            current += piece
            if piece.endswith("\n"):
                out.append((current[:-1], at))
                current = ""
    if current:
        out.append((current, at))
    return out


def _python_cell(lines: list[tuple[str, int]]) -> list[tuple[str, int]] | None:
    """The cell as Python lines, or None when it is a cell magic or does not parse alone."""
    first = next((text for text, _ in lines if text.strip()), "")
    if first.lstrip().startswith("%%"):
        return None
    kept = [("" if text.lstrip().startswith(_IPYTHON) else text, at) for text, at in lines]
    try:
        ast.parse("\n".join(text for text, _ in kept) + "\n")
    except (SyntaxError, ValueError):
        return None
    return kept


def read_notebook(data: bytes, limits: Limits) -> Notebook | None:
    """The notebook's Python code cells as one module, or None for a notebook in another language.

    Raises ParseError on invalid JSON and LimitExceeded past the JSON limits (load_json).
    """
    if not isinstance(load_json(data, limits), dict):
        return None
    doc, _ = _Positions(data.decode("utf-8")).value(0)
    language = _language(doc.get("metadata"))
    if language not in (None, "python"):
        return None
    cells = doc.get("cells")
    module: list[tuple[str, int]] = []
    for cell in cells if isinstance(cells, list) else []:
        if not isinstance(cell, dict) or cell.get("cell_type") != "code":
            continue
        kept = _python_cell(_cell_lines(cell.get("source", [])))
        if kept:
            module += kept
    return Notebook(
        source="\n".join(text for text, _ in module) + "\n",
        lines=tuple(at for _, at in module),
    )
