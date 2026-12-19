"""README holdout rows come from the ledger, totals only (BUILD_PROMPT §0.4, §0.11)."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

from tests.conftest import REPO


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("metrics", REPO / "scripts" / "metrics.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["metrics"] = module
    spec.loader.exec_module(module)
    return module


metrics = _load()


def _entry(phase: str, commit: str, recall: str) -> dict[str, Any]:
    prf = {"precision": "0.5000", "recall": recall, "f1": "0.2500"}
    return {
        "phase": phase,
        "commit": commit,
        "sets": [
            {"corpus": "oss_holdout", "micro": prf, "per_repo_average": dict(prf, f1="0.3000")},
            {"corpus": "clean", "findings": 3},
            {"corpus": "synthetic_holdout", "micro": dict(prf, f1="0.9000")},
        ],
    }


def test_no_ledger_gives_no_rows_and_says_so(tmp_path: Path) -> None:
    entries = metrics.ledger_entries(tmp_path / "missing.jsonl")
    assert entries == []
    assert metrics.holdout_rows(entries) == []
    assert metrics.holdout_note(entries) == "No holdout has been scored yet."


def test_baseline_rows_come_from_the_first_ledger_line(tmp_path: Path) -> None:
    ledger = tmp_path / "ledger.jsonl"
    ledger.write_text(json.dumps(_entry("phase-4", "a" * 40, "0.1000")) + "\n", "utf-8")
    rows = metrics.holdout_rows(metrics.ledger_entries(ledger))
    assert [(name, value) for name, value, _ in rows] == [
        (
            "OSS holdout micro P / R / F1 (sealed baseline, phase-4 at `aaaaaaa`)",
            "0.5000 / 0.1000 / 0.2500",
        ),
        (
            "OSS holdout per-repository average P / R / F1 (sealed baseline, phase-4 at `aaaaaaa`)",
            "0.5000 / 0.1000 / 0.3000",
        ),
        ("Clean-corpus findings (sealed baseline, phase-4 at `aaaaaaa`)", "3"),
        (
            "Synthetic holdout P / R / F1 (sealed baseline, phase-4 at `aaaaaaa`)",
            "0.5000 / 0.1000 / 0.9000",
        ),
    ]
    assert "never published" in metrics.holdout_note([_entry("phase-4", "a" * 40, "0.1000")])


def test_later_phases_add_latest_rows_and_keep_the_baseline() -> None:
    entries = [_entry("phase-4", "a" * 40, "0.1000"), _entry("phase-5", "b" * 40, "0.2000")]
    values = {name: value for name, value, _ in metrics.holdout_rows(entries)}
    assert values["OSS holdout micro P / R / F1 (sealed baseline, phase-4 at `aaaaaaa`)"] == (
        "0.5000 / 0.1000 / 0.2500"
    )
    assert values["OSS holdout micro P / R / F1 (latest, phase-5 at `bbbbbbb`)"] == (
        "0.5000 / 0.2000 / 0.2500"
    )
    assert len(values) == 8


def test_failed_attempt_lines_are_not_holdout_results(tmp_path: Path) -> None:
    """ADR-0022: a failed line carries no totals and never becomes a 'latest' result."""
    ledger = tmp_path / "ledger.jsonl"
    failed = {"phase": "phase-5", "commit": "c" * 40, "outcome": "failed", "error": "not_fetched"}
    scored = dict(_entry("phase-4", "a" * 40, "0.1000"), outcome="scored")
    lines = [_entry("phase-4", "a" * 40, "0.1000"), failed, scored]
    ledger.write_text("".join(json.dumps(x) + "\n" for x in lines), "utf-8")
    entries = metrics.ledger_entries(ledger)
    assert [e.get("outcome") for e in entries] == [None, "scored"]
    assert all("failed" not in name for name, _, _ in metrics.holdout_rows(entries))


# ---------------------------------------------------------------- ADR-0026: the author sets
def _counts(tp: int, fp: int) -> dict[str, int]:
    return {"labels_positive": 3, "tp": tp, "fp": fp, "fn": 3 - tp}


def test_author_rows_come_from_the_start_the_ledger_and_the_author_holdout(tmp_path: Path) -> None:
    start = tmp_path / "author_dev_v1.json"
    start.write_text(json.dumps({"micro": _counts(0, 0)}), encoding="utf-8")
    deltas = tmp_path / "dev_deltas.jsonl"
    lines = [
        {"fix": "R01", "strata": {"dev": {}}},
        {"fix": "F09a", "strata": {"author_dev": {"all": {"after": _counts(1, 0)}}}},
        {"fix": "F09c", "strata": {"author_dev": {"all": {"after": _counts(3, 1)}}}},
        {"fix": "F10", "strata": {"dev": {}}},
    ]
    deltas.write_text("".join(json.dumps(x) + "\n" for x in lines), encoding="utf-8")
    ledger = tmp_path / "author_holdout_ledger.jsonl"
    sets = [{"corpus": "author_holdout", "corpora": 3, "findings": 2, "false_alarms": 2,
             "repos_with_findings": 1}]  # fmt: skip
    entry = {"phase": "author-baseline", "commit": "a" * 40, "sets": sets}
    ledger.write_text(json.dumps(entry) + "\n", encoding="utf-8")
    rows = metrics.author_rows(start, deltas, ledger)
    assert [(a, b) for a, b, _ in rows] == [
        ("Author-dev positives (dev set, frozen start before F09)",
         "0 / 3 found, 0 false positives"),
        ("Author-dev positives (dev set, after F09c)", "3 / 3 found, 1 false positives"),
        ("Author holdout false alarms (author-baseline at `aaaaaaa`)",
         "2 of 2 findings, 1 of 3 repositories"),
    ]  # fmt: skip


def test_no_author_files_give_no_author_rows(tmp_path: Path) -> None:
    assert metrics.author_rows(tmp_path / "a", tmp_path / "b", tmp_path / "c") == []


def test_runtime_rows_are_counts_with_their_caveat_and_never_an_f1(tmp_path: Path) -> None:
    ledger = tmp_path / "runtime.jsonl"
    failed = {"phase": "phase-10", "commit": "b" * 40, "outcome": "failed", "error": "dirty_tree"}
    totals = {"tp": 67, "fp": 0, "fn": 13, "labels_positive": 80, "f1": "0.9116"}
    scored = {"phase": "phase-10", "commit": "c" * 40, "outcome": "scored", "totals": totals}
    ledger.write_text("".join(json.dumps(x) + "\n" for x in (failed, scored)), "utf-8")
    rows = metrics.runtime_rows(ledger)
    assert [(name, value) for name, value, _ in rows] == [
        (
            "Runtime holdout positives found (simple synthetic cases, labels by an independent AI;"
            " phase-10 at `ccccccc`)",
            "67 of 80 found, 0 false positives",
        )
    ]
    assert "0.9116" not in str(rows) and "F1" not in str(rows)
    assert metrics.runtime_rows(tmp_path / "missing.jsonl") == []


# ADR-0036 O8: the release-gate preview row and the supported-surfaces table.


def _gate_entry(phase: str, recall: str, repo_recall: str, precision: str) -> dict[str, Any]:
    micro = {"precision": precision, "recall": recall, "f1": "0.5000"}
    per_repo = {"precision": precision, "recall": repo_recall, "f1": "0.5000"}
    return {
        "phase": phase,
        "commit": "c" * 40,
        "sets": [{"corpus": "oss_holdout", "micro": micro, "per_repo_average": per_repo}],
    }


def test_gate_bar_is_the_smaller_of_double_and_half_the_gap() -> None:
    from decimal import Decimal

    assert metrics._bar(Decimal("0.3190")) == Decimal("0.6380")  # 2R is smaller
    assert metrics._bar(Decimal("0.6000")) == Decimal("0.8000")  # R + (1 - R) / 2 is smaller


def test_gate_row_needs_a_scoring_after_the_baseline() -> None:
    assert metrics.gate_row([]) == []
    assert metrics.gate_row([_gate_entry("phase-4", "0.3190", "0.3824", "0.8387")]) == []


def test_gate_row_fails_below_either_recall_bar_or_the_precision_floor() -> None:
    base = _gate_entry("phase-4", "0.3190", "0.3824", "0.8387")
    ((_, value, _),) = metrics.gate_row([base, _gate_entry("p", "0.6380", "0.6912", "0.8000")])
    assert value.startswith("pass: micro recall 0.6380 (bar 0.6380, pass)")
    for latest in (
        _gate_entry("p", "0.6379", "0.6912", "0.9000"),
        _gate_entry("p", "0.6380", "0.6911", "0.9000"),
        _gate_entry("p", "0.9000", "0.9000", "0.7999"),
    ):
        ((_, value, _),) = metrics.gate_row([base, latest])
        assert value.startswith("fail:"), latest


def test_gate_row_in_the_readme_matches_the_ledger() -> None:
    ((label, value, source),) = metrics.gate_row(metrics.ledger_entries())
    readme = (REPO / "README.md").read_text("utf-8")
    assert f"| {label} | {value} | {source} |" in readme


def test_surfaces_table_in_the_readme_is_generated() -> None:
    readme = (REPO / "README.md").read_text("utf-8")
    body = readme.split(metrics.SURFACES_START, 1)[1].split(metrics.SURFACES_END, 1)[0]
    assert body == f"\n{metrics.surfaces_block()}\n"
    rows = metrics.surfaces_block().splitlines()[2:]
    assert sum(int(r.split(" | ")[2]) for r in rows) == metrics.surfaces()


def test_a_surfaces_file_without_a_label_stops_metrics(tmp_path: Path) -> None:
    import pytest

    (tmp_path / "policy" / "surfaces").mkdir(parents=True)
    (tmp_path / "policy" / "surfaces" / "new.yaml").write_text("entries: []\n", "utf-8")
    with pytest.raises(SystemExit, match=r"new\.yaml has no line"):
        metrics.surfaces_block(tmp_path)
