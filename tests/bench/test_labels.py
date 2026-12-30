"""Label files are valid and every anchor sits at its declared lines (ADR-0002 D3-D5, P2-A1/A4)."""

from __future__ import annotations

import copy
import re
import shutil
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest

from bench.labels import (
    CORPUS_LIMITS,
    REMOTE_SETS,
    UNCERTAIN_CAP,
    WINDOW,
    Label,
    LabelError,
    _schema_validator,
    anchor_lines,
    check_anchors,
    check_semantics,
    label_files,
    language_of,
    load_label_file,
    resolve_anchor,
)
from tests.conftest import REPO

DEV = REPO / "bench" / "dev"
DEV_STRATA = ["ci", "csharp", "go", "iac", "java", "k8s", "mcp_config", "python", "ts_js"]
FILES = label_files()


def test_label_files_discovered() -> None:
    names = [p.relative_to(REPO / "bench").as_posix() for p in FILES]
    remote = re.compile(
        r"(oss_holdout|clean|dev2|author_dev|author_holdout|dev3|fresh)/[^/]+__[^/]+/labels\.yaml"
    )
    local = [n for n in names if not remote.fullmatch(n)]
    # ADR-0032: every runtime labels file on disk is listed, after the local sets.
    runtime = [
        n
        for n in ("runtime/dev/labels.yaml", "runtime/holdout/labels.yaml")
        if (REPO / "bench" / n).is_file()
    ]
    assert (
        local
        == [f"dev/{s}/labels.yaml" for s in DEV_STRATA]
        + ["synthetic_holdout/labels.yaml"]
        + runtime
    )
    assert all(n.split("/")[0] in REMOTE_SETS for n in names if n not in local)


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.parent.name)
def test_label_file_is_valid(path: Path) -> None:
    lf = load_label_file(path)
    # ADR-0012 O11: a remote repository may have no labels (a clean repo with no hard negatives).
    assert lf.labels or lf.corpus in REMOTE_SETS


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.parent.name)
def test_every_anchor_is_at_its_lines(path: Path) -> None:
    assert check_anchors(load_label_file(path)) == []


@pytest.mark.parametrize("stratum", DEV_STRATA)
def test_dev_stratum_has_positives_and_negatives(stratum: str) -> None:
    lf = load_label_file(DEV / stratum / "labels.yaml")
    assert lf.corpus == f"dev/{stratum}"
    polarities = {lab.polarity for lab in lf.labels}
    assert {"positive", "negative"} <= polarities


def test_language_of_follows_adr_0007_table() -> None:
    cases = {
        "a/b.py": "python",
        "n.ipynb": "python",
        "x.TS": "ts_js",
        "y.mjs": "ts_js",
        "m.go": "go",
        "J.java": "java",
        "P.cs": "csharp",
        ".mcp.json": "config_only",
        "w.yml": "config_only",
        "main.tf": "config_only",
        "README.md": "config_only",
    }
    assert {k: language_of(k) for k in cases} == cases


# ---------------------------------------------------------------- anchor window (A4)
def _label(start: int, end: int, anchor_line: int, anchor: str = "Agent(") -> Label:
    return Label(
        "L0001", "f.py", start, end, anchor_line, anchor, "positive", "framework_agent", "D1.K1"
    )


def test_anchor_window_is_three_lines_around_anchor_line() -> None:
    lines = ["x"] * 20
    lines[9] = "a = Agent("  # line 10
    assert WINDOW == 3
    assert anchor_lines(_label(13, 13, 13), lines) == [10]
    assert anchor_lines(_label(7, 7, 7), lines) == [10]
    assert anchor_lines(_label(14, 14, 14), lines) == []
    assert anchor_lines(_label(6, 6, 6), lines) == []


def test_window_is_not_widened_by_a_long_span() -> None:
    """A 6-line label gets the same slack as a 1-line label: only anchor_line ± 3 counts."""
    lines = ["x"] * 30
    lines[9] = "a = Agent("  # line 10
    assert anchor_lines(_label(5, 10, 5), lines) == []
    assert anchor_lines(_label(5, 10, 7), lines) == [10]


def test_resolve_anchor_needs_exactly_one_hit() -> None:
    lines = ["x"] * 20
    lines[9] = lines[11] = "a = Agent("  # lines 10 and 12
    assert resolve_anchor(_label(10, 10, 10), lines) is None
    assert resolve_anchor(_label(15, 15, 15), lines) == 12


@pytest.mark.parametrize(
    ("relpath", "label_id"),
    [("support_bot/agent.py", "L0001"), ("strands_app/agent.py", "L0018")],
    ids=["L0001-six-line-span", "L0018-one-line-span"],
)
def test_shifting_a_fixture_breaks_the_anchor_test(
    tmp_path: Path, relpath: str, label_id: str
) -> None:
    """P2-A4: four inserted lines move the anchor outside anchor_line ± 3; three do not."""
    copy3, copy4 = tmp_path / "three", tmp_path / "four"
    for dest, n in ((copy3, 3), (copy4, 4)):
        shutil.copytree(DEV / "python", dest)
        target = dest / relpath
        target.write_text("# shifted\n" * n + target.read_text("utf-8"), encoding="utf-8")
    assert check_anchors(load_label_file(copy3 / "labels.yaml")) == []
    problems = check_anchors(load_label_file(copy4 / "labels.yaml"))
    assert len(problems) == 1
    assert f"dev/python:{label_id}: anchor" in problems[0]
    assert "not found" in problems[0]


def test_duplicate_anchor_in_window_is_ambiguous(tmp_path: Path) -> None:
    shutil.copytree(DEV / "python", tmp_path / "py")
    target = tmp_path / "py" / "strands_app" / "agent.py"
    lines = target.read_text("utf-8").split("\n")
    lines.insert(9, "# agent = Agent(tools=[word_count]")
    target.write_text("\n".join(lines), encoding="utf-8")
    problems = check_anchors(load_label_file(tmp_path / "py" / "labels.yaml"))
    assert len(problems) == 1
    assert "dev/python:L0018" in problems[0]
    assert "ambiguous" in problems[0]


def test_missing_corpus_file_is_reported(tmp_path: Path) -> None:
    shutil.copytree(DEV / "go", tmp_path / "go")
    (tmp_path / "go" / "cmd" / "mcpserver" / "main.go").unlink()
    problems = check_anchors(load_label_file(tmp_path / "go" / "labels.yaml"))
    assert len(problems) == 1
    assert "cannot read cmd/mcpserver/main.go" in problems[0]


def _pad_go_main(tmp_path: Path, size: int) -> Path:
    shutil.copytree(DEV / "go", tmp_path / "go")
    target = tmp_path / "go" / "cmd" / "mcpserver" / "main.go"
    body = target.read_bytes()
    target.write_bytes(body + b"// pad\n" * ((size - len(body)) // 7 + 1))
    return tmp_path / "go" / "labels.yaml"


def test_anchor_in_file_over_scan_limit_is_checked(tmp_path: Path) -> None:
    # ADR-0012 O8: a label may sit in a file larger than the scanner's max_file_bytes.
    labels = _pad_go_main(tmp_path, CORPUS_LIMITS.max_file_bytes + 1)
    assert check_anchors(load_label_file(labels)) == []


def test_anchor_file_over_anchor_cap_is_refused(tmp_path: Path) -> None:
    # ADR-0012 O8 fixes the cap at 16 MiB; a fixed size keeps a broken cap from padding forever.
    labels = _pad_go_main(tmp_path, 16 * 1024 * 1024 + 1)
    problems = check_anchors(load_label_file(labels))
    assert len(problems) == 1
    assert "cannot read cmd/mcpserver/main.go" in problems[0]
    assert "max_file_bytes" in problems[0]


# ---------------------------------------------------------------- schema and semantics
def _doc() -> dict[str, Any]:
    return {
        "corpus": "dev/python",
        "labels": [
            {
                "id": "L0001",
                "file": "a.py",
                "line_start": 3,
                "line_end": 5,
                "anchor_line": 3,
                "anchor": "Agent(",
                "polarity": "positive",
                "kind": "framework_agent",
                "attributes": {"framework": "openai-agents", "tools": ["a", "b"]},
                "rule": "D1.K1",
            },
            {
                "id": "L0002",
                "file": "b.py",
                "line_start": 1,
                "line_end": 1,
                "anchor_line": 1,
                "anchor": "Agent(",
                "polarity": "negative",
                "kind": "framework_agent",
                "rule": "D2",
                "note": "test path",
            },
        ],
    }


def test_reference_document_is_clean() -> None:
    assert list(_schema_validator().iter_errors(_doc())) == []
    assert check_semantics(_doc(), "t") == []


@pytest.mark.parametrize(
    ("index", "key", "value", "message"),
    [
        (1, "id", "L0001", "duplicate id"),
        (0, "line_end", 2, "line_end before line_start"),
        (0, "anchor_line", 6, "anchor_line outside"),
        (0, "rule", "D1.K2", "must cite D1.K1"),
        (0, "attributes", None, "needs attributes"),
        (1, "attributes", {"framework": "crewai"}, "only positive labels carry attributes"),
        (1, "rule", "D3", "must cite D2"),
        (1, "note", "", "needs a note"),
        (0, "attributes", {"tools": ["b", "a"]}, "must be sorted"),
        (0, "attributes", {"enabled": True}, "only for mcp_server_config"),
    ],
    ids=[
        "dup-id",
        "lines",
        "anchor-line",
        "rule-kind",
        "pos-attrs",
        "neg-attrs",
        "neg-rule",
        "note",
        "sorted",
        "enabled",
    ],
)
def test_semantic_rules(index: int, key: str, value: Any, message: str) -> None:
    doc = copy.deepcopy(_doc())
    if value is None:
        doc["labels"][index].pop(key)
    else:
        doc["labels"][index][key] = value
    problems = check_semantics(doc, "t")
    assert len(problems) == 1
    assert message in problems[0]


def test_mcp_positive_needs_enabled() -> None:
    doc = copy.deepcopy(_doc())
    doc["labels"][0].update(kind="mcp_server_config", rule="D1.K2", attributes={"tools": ["x"]})
    assert check_semantics(doc, "t") == ["t:L0001: mcp_server_config needs attributes.enabled"]


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("file", "../outside.py"),
        ("file", "/abs.py"),
        ("file", "./rel.py"),
        ("anchor", "x" * 121),
        ("anchor", "two\nlines"),
        ("polarity", "maybe"),
        ("kind", "chatbot"),
        ("rule", "D9"),
        ("id", "L1"),
        ("extra", 1),
    ],
)
def test_schema_rejects(key: str, value: Any) -> None:
    doc = copy.deepcopy(_doc())
    doc["labels"][1][key] = value
    assert list(_schema_validator().iter_errors(doc))


def test_schema_rejects_unknown_framework() -> None:
    doc = copy.deepcopy(_doc())
    doc["labels"][0]["attributes"]["framework"] = "made-up"
    assert list(_schema_validator().iter_errors(doc))


def _write_labels(tmp_path: Path, uncertain: int, total: int) -> Path:
    lines = ["corpus: dev/python", "labels:"]
    for n in range(1, total + 1):
        pol, rule = ("uncertain", "D3") if n <= uncertain else ("negative", "D2")
        lines += [
            f"- id: L{n:04d}",
            "  file: a.py",
            f"  line_start: {n}",
            f"  line_end: {n}",
            f"  anchor_line: {n}",
            "  anchor: Agent(",
            f"  polarity: {pol}",
            "  kind: framework_agent",
            f"  rule: {rule}",
            "  note: why",
        ]
    path = tmp_path / "labels.yaml"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def test_uncertain_cap_allows_ten_percent(tmp_path: Path) -> None:
    assert Fraction(1, 10) == UNCERTAIN_CAP
    assert len(load_label_file(_write_labels(tmp_path, 1, 10)).labels) == 10


def test_uncertain_cap_rejects_more_than_ten_percent(tmp_path: Path) -> None:
    with pytest.raises(LabelError, match="over the 10% cap"):
        load_label_file(_write_labels(tmp_path, 2, 10))


def test_invalid_file_raises_with_location(tmp_path: Path) -> None:
    path = _write_labels(tmp_path, 0, 2)
    path.write_text(path.read_text("utf-8").replace("kind: framework_agent", "kind: bot", 1))
    with pytest.raises(LabelError, match="schema violation at labels/0/kind"):
        load_label_file(path)


def test_semantic_problem_raises(tmp_path: Path) -> None:
    path = _write_labels(tmp_path, 0, 2)
    path.write_text(path.read_text("utf-8").replace("id: L0002", "id: L0001"))
    with pytest.raises(LabelError, match="duplicate id"):
        load_label_file(path)
