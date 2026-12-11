"""A small POSIX-shell word splitter for static discovery (ADR-0016).

It never runs, expands or evaluates anything. It splits text into commands at ``;``, ``&``,
``|``, newlines, parentheses (so ``$(…)`` starts a new command) and backticks, keeping quoted
text inside one word, joining backslash-newline continuations and dropping ``#`` comments. Each
word records the line it starts on. Quoting inside ``"$(…)"`` is not parsed: such a word ends up
as one opaque word, which is enough to find the command it belongs to.
"""

from __future__ import annotations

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
