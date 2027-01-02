"""Mechanical chunking of a kit folder that is over the input limit (ADR-0053).

The split reads only the paths and estimated sizes of the included files, never their contents,
and nothing of ORTHRUS's detection rules: files of the same sizes at the same paths give the same
pieces whatever they contain. The merge concatenates the pieces' checked labels in piece order and
renumbers them; it changes nothing else.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

ROOT_GROUP = "(files at the repository root)"
_JSON_FENCE = re.compile(r"^```json[ \t]*$", re.MULTILINE)


class ChunkError(Exception):
    """The folder cannot be chunked: label it by hand (ADR-0041 O4)."""


ONE_FILE = " (one file)"  # ADR-0055: the group of a single-file piece is its path and this


@dataclass(frozen=True)
class Piece:
    index: int  # 1-based
    groups: tuple[str, ...]  # "src/", "src/ (files directly in it)", ROOT_GROUP, ...
    files: tuple[str, ...]  # repository paths, in path order

    @property
    def single(self) -> bool:
        """ADR-0055: a piece that is one file by itself, never merged with another file."""
        return len(self.groups) == 1 and self.groups[0].endswith(ONE_FILE)


def file_block(rel: str, lines: Sequence[str]) -> str:
    """How one file is written in a request: a header line, then ``<n>: <line>`` lines."""
    body = "".join(f"{n}: {line}\n" for n, line in enumerate(lines, start=1))
    return f"=== FILE: {rel} ===\n{body}\n"


def _direct_label(prefix: str) -> str:
    return ROOT_GROUP if not prefix else f"{prefix} (files directly in it)"


def _groups(
    prefix: str, items: Sequence[tuple[str, int]], budget: int, alone: frozenset[str]
) -> list[tuple[str, list[str], int]]:
    """ADR-0053 steps 1 and 2 for the directory ``prefix`` (``""`` is the root, else ends in /).

    ADR-0055: a file over the budget, or named in ``alone``, is a group by itself.
    """
    total = sum(t for _, t in items)
    if total <= budget and not any(r in alone for r, _ in items):
        return [(prefix or ROOT_GROUP, [r for r, _ in items], total)]
    direct = [(r, t) for r, t in items if "/" not in r[len(prefix) :]]
    subdirs: dict[str, list[tuple[str, int]]] = {}
    for r, t in items:
        rest = r[len(prefix) :]
        if "/" in rest:
            subdirs.setdefault(rest.split("/", 1)[0], []).append((r, t))
    out: list[tuple[str, list[str], int]] = []
    run: list[str] = []
    size = 0
    for r, t in direct:
        if t > budget or r in alone:
            if run:
                out.append((_direct_label(prefix), run, size))
                run, size = [], 0
            out.append((r + ONE_FILE, [r], t))
            continue
        if run and size + t > budget:
            out.append((_direct_label(prefix), run, size))
            run, size = [], 0
        run.append(r)
        size += t
    if run:
        out.append((_direct_label(prefix), run, size))
    for name in sorted(subdirs):
        out += _groups(f"{prefix}{name}/", subdirs[name], budget, alone)
    return out


def split(
    files: Sequence[tuple[str, int]], budget: int, alone: frozenset[str] = frozenset()
) -> list[Piece]:
    """ADR-0053: pieces of at most ``budget`` estimated tokens of file blocks, in path order.

    ``files`` holds (path, estimated tokens of its file block). ADR-0055: a file over the budget,
    or named in ``alone``, is a single-file piece, never merged with another file; whether it
    fits a request is decided by its exact count.
    """
    if budget <= 0:
        raise ChunkError("the fixed part of a piece request leaves no room for files")
    ordered = sorted(files)
    pieces: list[tuple[list[str], list[str], int]] = []
    for label, rels, size in _groups("", ordered, budget, alone):
        single = label.endswith(ONE_FILE) or (bool(pieces) and pieces[-1][0][-1].endswith(ONE_FILE))
        if pieces and not single and pieces[-1][2] + size <= budget:
            pieces[-1][0].append(label)
            pieces[-1][1].extend(rels)
            pieces[-1] = (pieces[-1][0], pieces[-1][1], pieces[-1][2] + size)
        else:
            pieces.append(([label], list(rels), size))
    return [Piece(i, tuple(g), tuple(r)) for i, (g, r, _) in enumerate(pieces, start=1)]


def piece_note(piece: Piece, count: int) -> str:
    groups = "".join(f"  - `{g}`\n" for g in piece.groups)
    holds = (
        f"This piece is one file by itself, `{piece.files[0]}`:\n\n"
        if piece.single
        else "This piece holds every included file of these groups:\n\n"
    )
    return (
        f"# This request is piece {piece.index} of {count} of the repository (ADR-0053)\n\n"
        "The repository is too large for one request, so it is sent in pieces, split "
        f"mechanically by directory. {holds}"
        f"{groups}\n"
        "- The list of every included path in the repository comes first, so you know what "
        "exists elsewhere; only this piece's files follow it.\n"
        "- Label only sites in the files of this piece. Never label a file that is not in "
        "this piece.\n"
        "- If deciding a site needs a file that is in another piece (for example the model "
        "client, the tools or the loop are defined there), label it `uncertain`, rule `D3`, with "
        'a note that starts "crosses pieces:" and names the other file. Do not guess.\n'
        "- Number your labels from L0001; they are renumbered when the pieces are merged.\n"
        "- Your search log and decisions cover this piece only. The 10% limit on uncertain "
        "labels applies to the merged set, not to one piece.\n"
    )


def piece_text(
    delivered: str,
    piece: Piece,
    count: int,
    all_paths: Sequence[str],
    blocks: dict[str, str],
    left_out: Sequence[tuple[str, str]],
) -> str:
    """The first user turn of one piece."""
    parts = [
        delivered.rstrip("\n"),
        "",
        piece_note(piece, count),
        "# All paths in the repository",
        "",
    ]
    parts += [f"- {p}" for p in all_paths]
    parts += ["", f"# The files of piece {piece.index}", ""]
    text = "\n".join(parts) + "\n"
    text += "".join(blocks[r] for r in piece.files)
    tail = ["# Files not included", ""]
    tail += [f"- {rel}: {why}" for rel, why in left_out] or ["none"]
    return text + "\n".join(tail) + "\n"


def outside_piece(labels_json: str, files: Sequence[str]) -> list[str]:
    """The in-piece rule: every label's file is one of the piece's files."""
    allowed = set(files)
    try:
        raw = json.loads(labels_json)
    except json.JSONDecodeError:
        return []  # the checker reports the parse error itself
    labels = raw.get("labels") if isinstance(raw, dict) else None
    out = []
    for lab in labels if isinstance(labels, list) else []:
        if isinstance(lab, dict) and lab.get("file") not in allowed:
            out.append(
                f"{lab.get('id')}: {lab.get('file')} is not in this piece; label only the files "
                "of this piece, and use uncertain (D3, note 'crosses pieces:') for a site that "
                "needs another piece"
            )
    return out


def merge(repo: str, corpus: str, piece_jsons: Sequence[str]) -> str:
    """The pieces' labels concatenated in piece order and renumbered; nothing else changes."""
    labels: list[dict[str, Any]] = []
    for text in piece_jsons:
        labels += json.loads(text)["labels"]
    merged = [{**lab, "id": f"L{i:04d}"} for i, lab in enumerate(labels, start=1)]
    return json.dumps({"corpus": corpus, "repo": repo, "labels": merged}, indent=1) + "\n"


def merged_answer(pieces: Sequence[Piece], answers: Sequence[str], merged_json: str) -> str:
    """The folder's merged turn: each piece's answer (its JSON fence renamed) and one JSON block."""
    parts = [f"# Merged answer of {len(pieces)} pieces (ADR-0053)", ""]
    for piece, answer in zip(pieces, answers, strict=True):
        parts += [f"## Piece {piece.index}: {', '.join(piece.groups)}", ""]
        parts += [_JSON_FENCE.sub("```json-piece", answer).rstrip("\n"), ""]
    parts += ["## Merged labels", "", "```json", merged_json.rstrip("\n"), "```", ""]
    return "\n".join(parts)
