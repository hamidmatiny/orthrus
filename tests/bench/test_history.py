"""P2-A5: labels are committed before any results for their corpus (§0.11, ADR-0007 O8)."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from bench.history import (
    HistoryError,
    check,
    corpora_in_result,
    label_commit_scope_problems,
    labels_path_for,
)
from tests.conftest import REPO


def test_real_repository_history_is_clean() -> None:
    assert check(REPO) == []


# ---------------------------------------------------------------- synthetic repositories
# Fixed dates make commit hashes (which appear in failure messages) identical on every run.
FIXED_DATES = {
    "GIT_AUTHOR_DATE": "2026-01-01T00:00:00Z",
    "GIT_COMMITTER_DATE": "2026-01-01T00:00:00Z",
}


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
        check=True,
        capture_output=True,
        env={**os.environ, **FIXED_DATES},
    )


def test_throwaway_commits_are_reproducible(tmp_path: Path) -> None:
    _git(tmp_path, "init", "-q", "-b", "main")
    _commit(tmp_path, "docs: start", {"README.md": "x\n"})
    head = subprocess.run(
        ["git", "-C", str(tmp_path), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    # A fixed message keeps the evidence file stable even when the hash is wrong (ADR-0009 O3).
    assert head == "0b52a70fec9ad75202e12609cf7e626552605ad4", (
        "throwaway commit hash not reproducible"
    )


def _commit(repo: Path, message: str, files: dict[str, str]) -> None:
    for rel, text in files.items():
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message)


LABELS = {"bench/dev/x/labels.yaml": "corpus: dev/x\n"}
RESULT = {"bench/results/r.json": json.dumps({"reports": [{"corpus": "dev/x"}]})}


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    _git(tmp_path, "init", "-q", "-b", "main")
    _commit(tmp_path, "docs: start", {"README.md": "x\n"})
    return tmp_path


def test_labels_then_results_is_clean(repo: Path) -> None:
    _commit(repo, "bench(labels): dev x", LABELS)
    _commit(repo, "feat: results", RESULT)
    assert check(repo) == []


def test_results_in_the_same_commit_as_labels_fail(repo: Path) -> None:
    _commit(repo, "bench(labels): dev x", {**LABELS, **RESULT})
    problems = check(repo)
    assert any("not after label commit" in p for p in problems)


def test_results_before_labels_fail(repo: Path) -> None:
    _commit(repo, "feat: results", RESULT)
    _commit(repo, "bench(labels): dev x", LABELS)
    assert any("not after label commit" in p for p in check(repo))


def test_labels_added_by_a_non_label_commit_fail(repo: Path) -> None:
    _commit(repo, "feat: everything", LABELS)
    _commit(repo, "feat: results", RESULT)
    assert any("non-label commit" in p for p in check(repo))


def test_results_for_an_untracked_corpus_fail(repo: Path) -> None:
    _commit(repo, "feat: results", RESULT)
    assert any("no tracked" in p for p in check(repo))


def test_uncommitted_results_need_committed_labels(repo: Path) -> None:
    _commit(repo, "bench(labels): dev x", LABELS)
    (repo / "bench" / "results").mkdir(parents=True)
    (repo / "bench" / "results" / "r.json").write_text(
        RESULT["bench/results/r.json"], encoding="utf-8"
    )
    assert check(repo) == []


GROWING = "bench/results/l.jsonl"
OTHER = {"bench/dev/y/labels.yaml": "corpus: dev/y\n"}


def _ledger(*corpora: str) -> dict[str, str]:
    return {GROWING: "".join(json.dumps({"corpus": c}) + "\n" for c in corpora)}


def test_a_growing_ledger_may_gain_a_corpus_after_its_labels(repo: Path) -> None:
    """ADR-0026 O5: the ledger predates a corpus's labels; its first line naming it comes after."""
    _commit(repo, "bench(labels): dev x", LABELS)
    _commit(repo, "feat: ledger", _ledger("dev/x"))
    _commit(repo, "bench(labels): dev y", OTHER)
    _commit(repo, "feat: grow", _ledger("dev/x", "dev/y"))
    assert check(repo) == []


def test_a_growing_ledger_naming_a_corpus_before_its_labels_fails(repo: Path) -> None:
    _commit(repo, "bench(labels): dev x", LABELS)
    _commit(repo, "feat: ledger", _ledger("dev/x"))
    _commit(repo, "feat: grow", _ledger("dev/x", "dev/y"))
    _commit(repo, "bench(labels): dev y", OTHER)
    assert [p for p in check(repo) if "dev/y" in p and "not after label commit" in p]


def test_label_commit_touching_outside_its_set_fails(repo: Path) -> None:
    _commit(repo, "bench(labels): dev x", {**LABELS, "bench/scorer/score.py": "x\n"})
    problems = label_commit_scope_problems(repo)
    assert len(problems) == 1 and "one bench/<set>/" in problems[0]


def test_label_commit_touching_two_sets_fails(repo: Path) -> None:
    _commit(repo, "bench(labels): two", {**LABELS, "bench/synthetic_holdout/labels.yaml": "x\n"})
    assert len(label_commit_scope_problems(repo)) == 1


def test_label_commit_spanning_strata_of_one_set_is_fine(repo: Path) -> None:
    _commit(repo, "bench(labels): dev", {**LABELS, "bench/dev/y/labels.yaml": "corpus: dev/y\n"})
    assert label_commit_scope_problems(repo) == []


def test_shallow_clone_is_an_error(repo: Path, tmp_path_factory: pytest.TempPathFactory) -> None:
    _commit(repo, "bench(labels): dev x", LABELS)
    _commit(repo, "feat: results", RESULT)
    shallow = tmp_path_factory.mktemp("shallow")
    subprocess.run(
        ["git", "clone", "-q", "--depth", "1", f"file://{repo}", str(shallow / "c")],
        check=True,
        capture_output=True,
    )
    with pytest.raises(HistoryError, match="shallow"):
        check(shallow / "c")


def test_corpus_names_and_paths(tmp_path: Path) -> None:
    jsonl = tmp_path / "l.jsonl"
    jsonl.write_text('{"corpus": "dev/a"}\n{"x": {"corpus": "dev/b"}}\n', encoding="utf-8")
    assert corpora_in_result(jsonl) == ["dev/a", "dev/b"]
    empty = tmp_path / "e.json"
    empty.write_text("{}", encoding="utf-8")
    with pytest.raises(HistoryError, match="names no corpus"):
        corpora_in_result(empty)
    assert labels_path_for("synthetic_holdout") == Path("bench/synthetic_holdout/labels.yaml")
    for bad in ("../x", "/abs", ""):
        with pytest.raises(HistoryError):
            labels_path_for(bad)


def test_a_ledger_of_failed_attempts_only_names_no_corpus_and_is_fine(tmp_path: Path) -> None:
    """ADR-0022: a failed attempt carries no results, so there is nothing to order."""
    failed = tmp_path / "f.jsonl"
    failed.write_text('{"outcome": "failed", "phase": "phase-10", "error": "dirty_tree"}\n')
    assert corpora_in_result(failed) == []
    mixed = tmp_path / "m.jsonl"
    mixed.write_text('{"outcome": "failed", "phase": "phase-10"}\n{"outcome": "scored"}\n')
    with pytest.raises(HistoryError, match="names no corpus"):
        corpora_in_result(mixed)


# ---------------------------------------------------------------- remote sets (ADR-0012 O8)
LEDGER = {"bench/results/holdout_ledger.jsonl": json.dumps({"corpus": "oss_holdout"}) + "\n"}


def test_remote_set_needs_every_repo_labelled_before_results(repo: Path) -> None:
    _commit(
        repo,
        "bench(labels): oss a",
        {"bench/oss_holdout/a__x/labels.yaml": "corpus: oss_holdout\n"},
    )
    _commit(
        repo,
        "bench(labels): oss b",
        {"bench/oss_holdout/b__y/labels.yaml": "corpus: oss_holdout\n"},
    )
    _commit(repo, "feat: ledger", LEDGER)
    assert check(repo) == []


def test_remote_set_repo_labelled_after_results_is_caught(repo: Path) -> None:
    _commit(
        repo,
        "bench(labels): oss a",
        {"bench/oss_holdout/a__x/labels.yaml": "corpus: oss_holdout\n"},
    )
    _commit(repo, "feat: ledger", LEDGER)
    _commit(
        repo,
        "bench(labels): oss b",
        {"bench/oss_holdout/b__y/labels.yaml": "corpus: oss_holdout\n"},
    )
    problems = check(repo)
    assert len(problems) == 1
    assert "results for oss_holdout added in" in problems[0]
    assert problems[0].endswith("not after label commit " + problems[0].split()[-1])


def test_remote_set_with_no_labels_is_caught(repo: Path) -> None:
    _commit(repo, "feat: ledger", LEDGER)
    assert check(repo) == [
        "bench/results/holdout_ledger.jsonl: corpus oss_holdout has no tracked labels"
    ]


def test_dev2_is_a_remote_set_and_its_labels_must_precede_its_results(repo: Path) -> None:
    deltas = {"bench/results/dev_deltas.jsonl": json.dumps({"corpus": "dev2"}) + "\n"}
    _commit(repo, "feat: deltas", deltas)
    assert check(repo) == ["bench/results/dev_deltas.jsonl: corpus dev2 has no tracked labels"]


def test_dev2_labels_then_results_is_clean(repo: Path) -> None:
    _commit(repo, "bench(labels): dev2", {"bench/dev2/a__x/labels.yaml": "corpus: dev2\n"})
    deltas = {"bench/results/dev_deltas.jsonl": json.dumps({"corpus": "dev2"}) + "\n"}
    _commit(repo, "feat: deltas", deltas)
    assert check(repo) == []


@pytest.mark.parametrize("corpus", ["author_dev", "author_holdout"])
def test_author_sets_are_remote_and_their_labels_must_precede_results(
    repo: Path, corpus: str
) -> None:
    ledger = {"bench/results/author_holdout_ledger.jsonl": json.dumps({"corpus": corpus}) + "\n"}
    _commit(repo, "feat: results", ledger)
    assert check(repo) == [
        f"bench/results/author_holdout_ledger.jsonl: corpus {corpus} has no tracked labels"
    ]


@pytest.mark.parametrize("corpus", ["author_dev", "author_holdout"])
def test_author_set_labels_then_results_is_clean(repo: Path, corpus: str) -> None:
    _commit(repo, f"bench(labels): {corpus}", {f"bench/{corpus}/a__x/labels.yaml": "{}\n"})
    ledger = {"bench/results/author_holdout_ledger.jsonl": json.dumps({"corpus": corpus}) + "\n"}
    _commit(repo, "feat: results", ledger)
    assert check(repo) == []
