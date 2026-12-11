"""ADR-0014: per-fix deltas on dev and dev-2, the 0.02 F1 rule and the ledger's consistency."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from bench.scorer import deltas
from bench.scorer.deltas import DeltaError


def _totals(pos: int, tp: int, fp: int, fn: int) -> dict[str, int]:
    return {
        "labels_positive": pos,
        "labels_negative": 0,
        "labels_uncertain": 0,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "uncertain_matched": 0,
    }


def _reports(dev: dict[str, tuple[int, int, int, int]], dev2: dict[str, tuple[int, ...]]) -> Any:
    d = {"reports": [{"corpus": f"dev/{k}", "totals": _totals(*v)} for k, v in dev.items()]}
    d2 = {"by_stratum": {k: _totals(*v) for k, v in dev2.items()}}
    return d, d2


BASE_DEV = {
    "python": (10, 8, 1, 2),
    "java": (4, 4, 0, 0),
    "csharp": (6, 2, 0, 4),
    "ci": (5, 5, 0, 0),
}
BASE_DEV2 = {"python": (20, 10, 0, 10), "jvm_dotnet": (30, 3, 0, 27), "config_only": (4, 3, 0, 1)}


def _counts(dev: Any = None, dev2: Any = None) -> deltas.Counts:
    return deltas.strata_counts(*_reports(dev or BASE_DEV, dev2 or BASE_DEV2))


def test_pooled_groups_join_the_two_sets_by_language_family() -> None:
    c = _counts()
    assert c["pooled"]["jvm_dotnet"] == {"labels_positive": 40, "tp": 9, "fp": 0, "fn": 31}
    assert c["pooled"]["python"] == {"labels_positive": 30, "tp": 18, "fp": 1, "fn": 12}
    assert c["pooled"]["config_only"] == {"labels_positive": 9, "tp": 8, "fp": 0, "fn": 1}
    assert c["dev"]["all"] == {"labels_positive": 25, "tp": 19, "fp": 1, "fn": 6}
    assert c["dev2"]["all"]["tp"] == 16
    assert c["pooled"]["all"]["tp"] == 35


def test_a_stratum_without_a_pooled_group_is_refused() -> None:
    with pytest.raises(DeltaError, match="stratum rust has no pooled group"):
        _counts(dev={**BASE_DEV, "rust": (1, 1, 0, 0)})


def test_delta_rows_are_signed_and_undefined_metrics_have_no_delta() -> None:
    before = _counts(dev2={**BASE_DEV2, "config_only": (4, 0, 0, 4)})
    after = _counts(dev2={**BASE_DEV2, "python": (20, 15, 0, 5), "config_only": (4, 0, 0, 4)})
    rows = deltas.delta_rows(before, after)
    py = rows["dev2"]["python"]
    assert (py["dR"], py["dP"], py["R"]) == ("+0.2500", "+0.0000", "0.7500")
    assert rows["dev2"]["config_only"]["dP"] is None  # no findings before or after
    assert rows["dev2"]["config_only"]["dF1"] == "+0.0000"
    assert rows["dev"]["python"]["corpus"] == "dev/python"
    assert rows["dev2"]["python"]["corpus"] == "dev2"
    assert "corpus" not in rows["pooled"]["python"]
    assert "corpus" not in rows["dev"]["all"]


def test_a_loss_of_more_than_002_in_any_group_is_a_violation() -> None:
    before = _counts()
    # dev/csharp F1 2/3*... falls from 0.5000 to 0.2857: a violation in dev and in pooled.
    worse = _counts(dev={**BASE_DEV, "csharp": (6, 1, 0, 5)})
    bad = deltas.violations(before, worse)
    assert "dev/csharp: dF1 -0.2143" in bad
    assert any(b.startswith("pooled/jvm_dotnet") for b in bad)


def test_a_loss_of_exactly_002_is_allowed() -> None:
    # F1 1.0 -> 0.98 exactly: tp 49, fp 0, fn 2 gives R = 49/51, F1 = 98/100.
    before = _counts(dev={**BASE_DEV, "ci": (50, 50, 0, 0)})
    after = _counts(dev={**BASE_DEV, "ci": (51, 49, 0, 2)})
    assert deltas.violations(before, after) == []
    after = _counts(dev={**BASE_DEV, "ci": (52, 50, 1, 2)})
    assert [v for v in deltas.violations(before, after) if v.startswith("dev/ci")] == [
        "dev/ci: dF1 -0.0291"
    ]


def test_helps_only_dev2_flags_a_fix_that_leaves_dev_unchanged() -> None:
    before = _counts()
    after = _counts(dev2={**BASE_DEV2, "jvm_dotnet": (30, 20, 0, 10)})
    assert deltas.helps_only_dev2(before, after)
    both = _counts(
        dev={**BASE_DEV, "csharp": (6, 6, 0, 0)}, dev2={**BASE_DEV2, "jvm_dotnet": (30, 20, 0, 10)}
    )
    assert not deltas.helps_only_dev2(before, both)
    assert not deltas.helps_only_dev2(before, before)


def test_fix_ids_are_checked() -> None:
    c = _counts()
    with pytest.raises(DeltaError, match="fix id must look like F01"):
        deltas.make_line("fix-1", "t", c, c, "static-v2")


@pytest.fixture
def ledger(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "dev_deltas.jsonl"
    monkeypatch.setattr(deltas, "LEDGER", path)
    monkeypatch.setattr(deltas, "BENCH", tmp_path)
    monkeypatch.setattr(deltas, "previous_counts", lambda _ledger: _counts())
    return path


def test_main_refuses_a_violating_fix_and_appends_nothing(
    ledger: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    worse = _counts(dev={**BASE_DEV, "csharp": (6, 1, 0, 5)})
    monkeypatch.setattr(deltas, "current_counts", lambda: (worse, "static-v2"))
    assert deltas.main(["--fix", "F01", "--title", "t", "--append"]) == 1
    assert not ledger.exists()
    assert "dev/csharp: dF1 -0.2143" in capsys.readouterr().err


def test_main_appends_one_canonical_line(ledger: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    better = _counts(dev2={**BASE_DEV2, "python": (20, 18, 0, 2)})
    monkeypatch.setattr(deltas, "current_counts", lambda: (better, "static-v2"))
    assert deltas.main(["--fix", "F01", "--title", "t", "--append"]) == 0
    lines = ledger.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    line = json.loads(lines[0])
    assert (line["fix"], line["detector"], line["helps_only_dev2"]) == ("F01", "static-v2", True)
    assert line["strata"]["dev2"]["python"]["dR"] == "+0.4000"
    assert deltas.main(["--fix", "F01", "--title", "again", "--append"]) == 2


def test_main_without_append_prints_only(ledger: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(deltas, "current_counts", lambda: (_counts(), "static-v1"))
    assert deltas.main(["--fix", "F01", "--title", "t"]) == 0
    assert not ledger.exists()


def test_previous_counts_chain_from_the_last_line() -> None:
    first = deltas.make_line("F01", "t", _counts(), _counts(dev2={**BASE_DEV2}), "static-v2")
    later = copy.deepcopy(first)
    later["strata"]["dev2"]["python"]["after"]["tp"] = 19
    assert deltas.previous_counts([first, later])["dev2"]["python"]["tp"] == 19


# ---------------------------------------------------------------- the committed ledger
def test_committed_ledger_chains_and_matches_a_fresh_run() -> None:
    """Each line's before is the previous after (the starting points for the first line), and the
    last after is what the current detectors score now (ADR-0014 O4)."""
    lines = deltas.read_ledger()
    expected = deltas.starting_counts()
    for line in lines:
        before = {
            g: {n: dict(r["before"]) for n, r in line["strata"][g].items()} for g in deltas.GROUPS
        }
        assert before == expected, line["fix"]
        assert deltas.violations(before, deltas.after_of(line)) == [], line["fix"]
        expected = deltas.after_of(line)
    now, _detector = deltas.current_counts()
    assert now == expected
