"""A small POSIX-shell word splitter for static discovery (ADR-0016).

It never runs, expands or evaluates anything. It splits text into commands at ``;``, ``&``,
``|``, newlines, parentheses (so ``$(…)`` starts a new command) and backticks, keeping quoted
text inside one word, joining backslash-newline continuations and dropping ``#`` comments. Each
word records the line it starts on. Quoting inside ``"$(…)"`` is not parsed: such a word ends up
as one opaque word, which is enough to find the command it belongs to.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_SEPARATORS = frozenset(";&|()`\n")


@dataclass(frozen=True)
class Word:
    text: str
    line: int


@dataclass(frozen=True)
class Command:
    words: tuple[Word, ...]
    piped: bool  # the command reads the previous command's output (``a | b``)


def commands(text: str) -> list[Command]:
    out: list[Command] = []
    words: list[Word] = []
    buf: list[str] = []
    in_word = False
    word_line = line = 1
    piped = False
    i, n = 0, len(text)

    def end_word() -> None:
        nonlocal in_word
        if in_word:
            words.append(Word("".join(buf), word_line))
            buf.clear()
            in_word = False

    def end_command(next_piped: bool) -> None:
        nonlocal piped
        end_word()
        if words:
            out.append(Command(tuple(words), piped))
            words.clear()
        piped = next_piped

    while i < n:
        c = text[i]
        if c == "\\" and i + 1 < n:
            if text[i + 1] == "\n":  # continuation
                line += 1
                i += 2
                continue
            if not in_word:
                in_word, word_line = True, line
            buf.append(text[i + 1])
            i += 2
            continue
        if c in ("'", '"'):
            if not in_word:
                in_word, word_line = True, line
            j = i + 1
            while j < n and text[j] != c:
                if c == '"' and text[j] == "\\" and j + 1 < n:
                    j += 1
                if text[j] == "\n":
                    line += 1
                buf.append(text[j])
                j += 1
            i = j + 1
            continue
        if c == "#" and not in_word:
            while i < n and text[i] != "\n":
                i += 1
            continue
        if c in _SEPARATORS:
            if c == "(" and in_word and buf and buf[-1] == "$":
                buf.pop()  # `X=$(cmd …)`: the substitution starts a new command
                if not buf:
                    in_word = False
            single_pipe = c == "|" and text[i + 1 : i + 2] != "|" and text[i - 1 : i] != "|"
            end_command(single_pipe)
            if c == "\n":
                line += 1
            i += 1
            continue
        if c in (" ", "\t", "\r"):
            end_word()
            i += 1
            continue
        if not in_word:
            in_word, word_line = True, line
        buf.append(c)
        i += 1
    end_command(False)
    return out


@dataclass(frozen=True)
class ArrayAssign:
    """ADR-0045 F12b: ``name=( … )`` (``resets``) or ``name+=( … )`` and its words."""

    name: str
    line: int
    resets: bool
    words: tuple[Word, ...]


_ARRAY_OPEN = re.compile(r"(?m)(?:^|(?<=[;&|\s]))([A-Za-z_][A-Za-z0-9_]*)(\+?)=\(")


def _close(text: str, start: int) -> int | None:
    """Index of the ``)`` closing the array opened just before ``start``, quotes respected."""
    depth, i, quote = 1, start, ""
    while i < len(text):
        c = text[i]
        if c == "\\":
            i += 2
            continue
        if quote:
            if c == quote:
                quote = ""
        elif c in ("'", '"'):
            quote = c
        elif c == "#" and (i == 0 or text[i - 1] in " \t\n"):
            while i < len(text) and text[i] != "\n":
                i += 1
            continue
        elif c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return None


def array_assigns(text: str) -> list[ArrayAssign]:
    """Every bash array assignment in ``text``, in order. Nothing is expanded or evaluated."""
    out: list[ArrayAssign] = []
    for m in _ARRAY_OPEN.finditer(text):
        end = _close(text, m.end())
        if end is None:
            continue
        line = text.count("\n", 0, m.start()) + 1
        body_line = text.count("\n", 0, m.end()) + 1
        words = tuple(
            Word(w.text, w.line + body_line - 1)
            for cmd in commands(text[m.end() : end])
            for w in cmd.words
        )
        out.append(ArrayAssign(m.group(1), line, m.group(2) != "+", words))
    return out
