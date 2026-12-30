"""ADR-0040 O5: every scoring run on dev-2 and dev3 during the recall round is recorded."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

import pytest

from bench import scoring_runs

REPORT = {
    "corpus_set": "dev3",
    "detector": "static-v2",
    "micro": {"labels_positive": 4, "tp": 3, "fp": 1, "fn": 1, "precision": "0.7500"},
}


def _repo(tmp_path: Path) -> Path:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    for k, v in (("user.email", "t@example.invalid"), ("user.name", "t")):
        subprocess.run(["git", "-C", str(tmp_path), "config", k, v], check=True)
    (tmp_path / "bench").mkdir()
    (tmp_path / "bench" / "x.txt").write_text("x\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(tmp_path), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "commit", "-q", "-m", "x"], check=True)
    return tmp_path / "bench"


def _lines(bench: Path) -> list[dict[str, object]]:
    log = bench / "results" / scoring_runs.LOG_NAME
    return [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()]


def test_a_dev3_run_is_recorded_with_its_commit_and_totals(tmp_path: Path) -> None:
    bench = _repo(tmp_path)
    head = subprocess.run(
        ["git", "-C", str(tmp_path), "rev-parse", "HEAD"], capture_output=True, text=True
    ).stdout.strip()
    line = scoring_runs.record(bench, REPORT)
    assert line == {
        "run": 1,
        "corpus": "dev3",
        "commit": head,
        "dirty": False,
        "detector": "static-v2",
        "totals": {"labels_positive": 4, "tp": 3, "fp": 1, "fn": 1},
    }
    assert _lines(bench) == [line]


def test_runs_are_numbered_and_never_rewritten(tmp_path: Path) -> None:
    bench = _repo(tmp_path)
    scoring_runs.record(bench, REPORT)
    scoring_runs.record(bench, {**REPORT, "corpus_set": "dev2"})
    assert [(x["run"], x["corpus"]) for x in _lines(bench)] == [(1, "dev3"), (2, "dev2")]


def test_the_log_itself_does_not_make_the_tree_dirty(tmp_path: Path) -> None:
    bench = _repo(tmp_path)
    scoring_runs.record(bench, REPORT)
    assert scoring_runs.record(bench, REPORT)["dirty"] is False  # type: ignore[index]
    (bench / "x.txt").write_text("changed\n", encoding="utf-8")
    assert scoring_runs.record(bench, REPORT)["dirty"] is True  # type: ignore[index]


def test_a_dirty_run_records_the_sha256_of_its_diff(tmp_path: Path) -> None:
    bench = _repo(tmp_path)
    assert "diff_sha256" not in scoring_runs.record(bench, REPORT)  # type: ignore[operator]
    (bench / "x.txt").write_text("changed\n", encoding="utf-8")
    diff = subprocess.run(
        ["git", "-C", str(tmp_path), "diff", "HEAD", "--binary", "--", "bench/x.txt"],
        capture_output=True,
        check=True,
    ).stdout
    line = scoring_runs.record(bench, REPORT)
    assert line["diff_sha256"] == hashlib.sha256(diff).hexdigest()  # type: ignore[index]
    (bench / "x.txt").write_text("changed again\n", encoding="utf-8")
    again = scoring_runs.record(bench, REPORT)
    assert again["diff_sha256"] != line["diff_sha256"]  # type: ignore[index]
    assert _lines(bench)[-1] == again


def test_untracked_files_are_in_the_diff_hash(tmp_path: Path) -> None:
    bench = _repo(tmp_path)
    (bench / "new_fixture.py").write_text("agent = 1\n", encoding="utf-8")
    first = scoring_runs.record(bench, REPORT)
    assert first["dirty"] is True  # type: ignore[index]
    assert first["diff_sha256"] != hashlib.sha256(b"").hexdigest()  # type: ignore[index]
    (bench / "new_fixture.py").write_text("agent = 2\n", encoding="utf-8")
    second = scoring_runs.record(bench, REPORT)
    assert second["diff_sha256"] != first["diff_sha256"]  # type: ignore[index]


@pytest.mark.parametrize("corpus_set", ["dev", "author_dev"])
def test_other_sets_are_not_recorded(tmp_path: Path, corpus_set: str) -> None:
    bench = _repo(tmp_path)
    assert scoring_runs.record(bench, {**REPORT, "corpus_set": corpus_set}) is None
    assert not (bench / "results" / scoring_runs.LOG_NAME).exists()


def test_test_runs_on_the_repository_bench_are_not_recorded() -> None:
    assert scoring_runs.record(scoring_runs.REPO_BENCH, REPORT) is None


def test_counts_are_per_set(tmp_path: Path) -> None:
    bench = _repo(tmp_path)
    scoring_runs.record(bench, REPORT)
    scoring_runs.record(bench, {**REPORT, "corpus_set": "dev2"})
    scoring_runs.record(bench, REPORT)
    assert scoring_runs.counts(bench) == {"dev2": 1, "dev3": 2}
