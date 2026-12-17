"""The guard that keeps tests from writing to the committed bench/results/ (tests/conftest.py)."""

from __future__ import annotations

from pathlib import Path

from tests.conftest import RESULTS, results_changes, results_fingerprint


def test_the_guard_sees_an_edit_an_addition_and_a_removal(tmp_path: Path) -> None:
    (tmp_path / "ledger.jsonl").write_text("{}\n")
    (tmp_path / "old.json").write_text("{}")
    before = results_fingerprint(tmp_path)
    (tmp_path / "ledger.jsonl").write_text("{}\n{}\n")
    (tmp_path / "new.json").write_text("{}")
    (tmp_path / "old.json").unlink()
    after = results_fingerprint(tmp_path)
    assert results_changes(before, after) == ["ledger.jsonl", "new.json", "old.json"]
    assert results_changes(after, after) == []


def test_the_guard_watches_the_committed_results() -> None:
    assert RESULTS.parts[-2:] == ("bench", "results")
    assert "runtime_holdout_ledger.jsonl" in results_fingerprint()
