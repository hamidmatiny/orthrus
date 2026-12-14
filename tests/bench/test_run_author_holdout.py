"""ADR-0026 O2: make bench-author-holdout, on throwaway corpora built here, never the real set."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from bench.history import corpora_in_result
from bench.scorer.run_author_holdout import IDS, build, false_alarms, main
from bench.scorer.run_holdout import HoldoutError
from tests.bench.test_run_holdout import AGENT, PLAIN, _git, _remote_set
from tests.conftest import REPO

ENV = {"ORTHRUS_HOLDOUT_UNSEAL": "author-baseline"}
SECRET_NAMES = ("acme", "loud", "quiet", "app.py", "L0001")


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A committed throwaway repository whose author holdout has no positive labels: one repo
    with an agent the detector reports (a false alarm under its negative label), one without."""
    root = tmp_path / "repo"
    cache = tmp_path / "cache"
    monkeypatch.setenv("ORTHRUS_CACHE", str(cache))
    repos = {"acme/loud": ("python", AGENT, "negative"), "acme/quiet": ("python", PLAIN, None)}
    _remote_set(root / "bench", "author_holdout", repos, cache)
    _git(root, "init", "-q")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "x")
    return root


def _main(repo: Path, environ: dict[str, str] = ENV, argv: list[str] | None = None) -> int:
    return main(argv or [], environ, bench=repo / "bench", repo=repo, policy_dir=REPO / "policy")


def _lines(repo: Path) -> list[dict[str, Any]]:
    ledger = repo / "bench/results/author_holdout_ledger.jsonl"
    return [json.loads(x) for x in ledger.read_text(encoding="utf-8").splitlines()]


def test_line_reports_false_alarms_only(repo: Path) -> None:
    line, ledger = build(ENV, bench=repo / "bench", repo=repo, policy_dir=REPO / "policy")
    assert ledger.name == "author_holdout_ledger.jsonl"
    assert (line["phase"], line["outcome"], line["continue_on_limit"]) == (
        "author-baseline",
        "scored",
        True,
    )
    assert line["sets"] == [
        {
            "corpus": "author_holdout",
            "corpora": 2,
            "files_skipped_limit": 0,
            "labels_positive": 0,
            "labels_negative": 1,
            "findings": 1,
            "false_alarms": 1,
            "repos_with_findings": 1,
        }
    ]


def test_no_repo_file_or_label_name_reaches_the_line(repo: Path) -> None:
    line, _ = build(ENV, bench=repo / "bench", repo=repo, policy_dir=REPO / "policy")
    text = json.dumps(line)
    assert not [s for s in SECRET_NAMES if s in text]


def test_false_alarms_counts_findings_and_repos() -> None:
    def rep(tp: int, fp: int) -> dict[str, Any]:
        totals = {"tp": tp, "fp": fp, "fn": 0, "uncertain_matched": 0}
        totals |= {"labels_positive": 0, "labels_negative": 2, "labels_uncertain": 0}
        return {"totals": totals, "files_skipped_limit": 1}

    entry = false_alarms([rep(0, 2), rep(0, 0), rep(0, 1)])
    assert (entry["findings"], entry["false_alarms"], entry["repos_with_findings"]) == (3, 3, 2)
    assert (entry["corpora"], entry["files_skipped_limit"], entry["labels_negative"]) == (3, 3, 6)


@pytest.mark.parametrize("value", ["", "phase-4", "phase-5", "author-other", "baseline"])
def test_refuses_any_other_scoring_id(repo: Path, value: str) -> None:
    with pytest.raises(HoldoutError, match="author-baseline, phase-13"):
        build({"ORTHRUS_HOLDOUT_UNSEAL": value}, bench=repo / "bench", repo=repo)
    assert _main(repo, {"ORTHRUS_HOLDOUT_UNSEAL": value}) == 2
    assert not (repo / "bench/results/author_holdout_ledger.jsonl").exists()


def test_each_id_is_scored_once(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert IDS == ("author-baseline", "phase-13")
    assert _main(repo, ENV, ["--extra"]) == 2
    assert _main(repo) == 0
    ledger = repo / "bench/results/author_holdout_ledger.jsonl"
    assert capsys.readouterr().out.encode() == ledger.read_bytes()
    assert corpora_in_result(ledger) == ["author_holdout"]
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "ledger")
    assert _main(repo) == 2
    assert "author-baseline is already in the ledger" in capsys.readouterr().err
    assert _lines(repo)[-1]["error"] == "already_scored"
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "failed line")
    assert _main(repo, {"ORTHRUS_HOLDOUT_UNSEAL": "phase-13"}) == 0
    assert [x["phase"] for x in _lines(repo) if x["outcome"] == "scored"] == [
        "author-baseline",
        "phase-13",
    ]


def test_refuses_a_dirty_tree_and_records_the_attempt(repo: Path) -> None:
    (repo / "stray.txt").write_text("x", encoding="utf-8")
    assert _main(repo) == 2
    (line,) = _lines(repo)
    assert (line["outcome"], line["error"]) == ("failed", "dirty_tree")
    assert "sets" not in line


def test_refuses_an_unlabelled_manifest_repo(repo: Path) -> None:
    (repo / "bench/author_holdout/acme__quiet/labels.yaml").unlink()
    _git(repo, "commit", "-q", "-am", "drop labels")
    with pytest.raises(HoldoutError, match="has no labels file") as exc:
        build(ENV, bench=repo / "bench", repo=repo, policy_dir=REPO / "policy")
    assert exc.value.code == "missing_labels"
