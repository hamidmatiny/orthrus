"""bench/label_chunks.py (ADR-0053): the mechanical split and the merge."""

from __future__ import annotations

import json
import re

import pytest

from bench import label_chunks as lc
from tests.bench.test_fresh_kit import kit
from tests.conftest import REPO


def _names(pieces: list[lc.Piece]) -> list[tuple[tuple[str, ...], tuple[str, ...]]]:
    return [(p.groups, p.files) for p in pieces]


def test_a_tree_that_fits_is_one_piece() -> None:
    pieces = lc.split([("b.py", 3), ("a.py", 3)], 10)
    assert _names(pieces) == [((lc.ROOT_GROUP,), ("a.py", "b.py"))]
    assert pieces[0].index == 1


def test_top_level_directories_are_packed_in_path_order() -> None:
    files = [("c/z.py", 5), ("a/x.py", 5), ("b/y.py", 5)]
    assert _names(lc.split(files, 10)) == [
        (("a/", "b/"), ("a/x.py", "b/y.py")),
        (("c/",), ("c/z.py",)),
    ]


def test_a_directory_over_the_budget_is_split_by_its_subdirectories() -> None:
    files = [("a/p/x.py", 6), ("a/q/y.py", 6), ("a/r.txt", 1)]
    assert _names(lc.split(files, 8)) == [
        (("a/ (files directly in it)", "a/p/"), ("a/r.txt", "a/p/x.py")),
        (("a/q/",), ("a/q/y.py",)),
    ]


def test_files_directly_in_a_directory_split_into_consecutive_runs() -> None:
    files = [("f1", 4), ("f2", 4), ("f3", 4)]
    assert _names(lc.split(files, 8)) == [
        ((lc.ROOT_GROUP,), ("f1", "f2")),
        ((lc.ROOT_GROUP,), ("f3",)),
    ]


def test_one_file_over_the_budget_is_a_piece_by_itself() -> None:
    """ADR-0055: the file is a single-file piece, never merged with another file."""
    pieces = lc.split([("big.py", 11), ("a/x.py", 1), ("c.py", 1)], 10)
    assert _names(pieces) == [
        (("big.py (one file)",), ("big.py",)),
        ((lc.ROOT_GROUP, "a/"), ("c.py", "a/x.py")),
    ]
    assert [p.single for p in pieces] == [True, False]
    with pytest.raises(lc.ChunkError, match="no room"):
        lc.split([("a.py", 1)], 0)


def test_a_file_named_alone_is_a_piece_by_itself_even_if_it_fits() -> None:
    pieces = lc.split([("a.py", 1), ("b.py", 1), ("c.py", 1)], 10, frozenset({"b.py"}))
    assert _names(pieces) == [
        ((lc.ROOT_GROUP,), ("a.py",)),
        (("b.py (one file)",), ("b.py",)),
        ((lc.ROOT_GROUP,), ("c.py",)),
    ]
    assert _names(lc.split([("d/a.py", 1), ("d/b.py", 1)], 10, frozenset({"d/b.py"}))) == [
        (("d/ (files directly in it)",), ("d/a.py",)),
        (("d/b.py (one file)",), ("d/b.py",)),
    ]


def test_a_single_file_piece_note_names_its_one_file() -> None:
    note = lc.piece_note(lc.Piece(2, ("x/big.py (one file)",), ("x/big.py",)), 3)
    assert "This piece is one file by itself, `x/big.py`:" in note
    assert "holds every included file of these groups" not in note
    plain = lc.piece_note(lc.Piece(1, ("x/",), ("x/a.py",)), 3)
    assert "one file by itself" not in plain


def test_the_split_reads_sizes_not_contents() -> None:
    """ADR-0053: same paths and sizes give the same pieces, whatever the files say."""
    agentish = ["from openai import OpenAI", "llm.bind_tools([search])", "agent.run(task)"]
    plain = ["x" * len(line) for line in agentish]
    sizes_a = [(f"d{i}/f.py", len(lc.file_block(f"d{i}/f.py", agentish))) for i in range(4)]
    sizes_b = [(f"d{i}/f.py", len(lc.file_block(f"d{i}/f.py", plain))) for i in range(4)]
    assert sizes_a == sizes_b
    assert lc.split(sizes_a, 250) == lc.split(sizes_b, 250)


def test_the_module_uses_nothing_of_the_detectors_or_policy() -> None:
    source = (REPO / "bench" / "label_chunks.py").read_text(encoding="utf-8")
    imports = re.findall(r"^\s*(?:from|import)\s+([\w.]+)", source, re.MULTILINE)
    assert sorted(set(imports)) == [
        "__future__",
        "collections.abc",
        "dataclasses",
        "json",
        "re",
        "typing",
    ]


def test_a_piece_request_lists_every_path_and_holds_only_its_files() -> None:
    piece = lc.Piece(2, ("pkg/",), ("pkg/b.py",))
    blocks = {
        "app.py": lc.file_block("app.py", ["a = 1"]),
        "pkg/b.py": lc.file_block("pkg/b.py", ["b = 2"]),
    }
    text = lc.piece_text(
        "PROMPT\n", piece, 3, ["app.py", "pkg/b.py"], blocks, [("x.png", "binary")]
    )
    assert text.startswith("PROMPT\n\n# This request is piece 2 of 3 of the repository (ADR-0053)")
    assert "# All paths in the repository\n\n- app.py\n- pkg/b.py\n" in text
    assert "=== FILE: pkg/b.py ===\n1: b = 2\n" in text
    assert "=== FILE: app.py ===" not in text
    assert 'label it `uncertain`, rule `D3`, with a note that starts "crosses pieces:"' in text
    assert text.endswith("# Files not included\n\n- x.png: binary\n")


def test_a_label_outside_its_piece_is_a_problem() -> None:
    doc = json.dumps(
        {"labels": [{"id": "L0001", "file": "pkg/b.py"}, {"id": "L0002", "file": "app.py"}]}
    )
    problems = lc.outside_piece(doc, ["pkg/b.py"])
    assert len(problems) == 1 and problems[0].startswith("L0002: app.py is not in this piece")
    assert lc.outside_piece("not json", ["a"]) == []


def test_the_merge_renumbers_in_piece_order_and_changes_nothing_else() -> None:
    one = json.dumps({"labels": [{"id": "L0001", "file": "a.py", "note": "n1"}]})
    two = json.dumps({"labels": [{"id": "L0001", "file": "b.py"}, {"id": "L0002", "file": "c.py"}]})
    merged = json.loads(lc.merge("acme/bot", "fresh", [one, two]))
    assert merged == {
        "corpus": "fresh",
        "repo": "acme/bot",
        "labels": [
            {"id": "L0001", "file": "a.py", "note": "n1"},
            {"id": "L0002", "file": "b.py"},
            {"id": "L0003", "file": "c.py"},
        ],
    }


def test_the_merged_turn_has_exactly_one_json_block() -> None:
    pieces = [lc.Piece(1, ("a/",), ("a/x",)), lc.Piece(2, ("b/",), ("b/y",))]
    answers = ['log\n```json\n{"labels": [1]}\n```\n', 'log\n```json\n{"labels": [2]}\n```\n']
    merged = '{"corpus": "fresh", "labels": []}\n'
    text = lc.merged_answer(pieces, answers, merged)
    assert kit.extract_json(text).strip() == merged.strip()
    assert text.count("```json-piece") == 2 and "## Piece 2: b/" in text
