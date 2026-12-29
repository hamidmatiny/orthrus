"""ADR-0037 O6: the detectors and policy stay as tagged while the fresh set exists."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from bench.freeze import FREEZE_TAG, FROZEN_PATHS, freeze_problems, frozen_changes
from tests.conftest import REPO


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
        check=True,
        capture_output=True,
    )


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A repository with a detector file, a policy file and another file, tagged."""
    _git(tmp_path, "init", "-q", "-b", "main")
    for rel in ("src/orthrus/discover/static/scan.py", "policy/limits.yaml", "README.md"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text("v1\n", encoding="utf-8")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-q", "-m", "init")
    _git(tmp_path, "tag", "-a", FREEZE_TAG, "-m", "freeze")
    (tmp_path / "bench" / "fresh").mkdir(parents=True)
    return tmp_path


def test_the_frozen_paths_are_the_detectors_and_policy() -> None:
    assert FREEZE_TAG == "detector-frozen-phase13"
    assert FROZEN_PATHS == ("src/orthrus/discover", "policy")


def test_unchanged_tree_has_no_problems(repo: Path) -> None:
    assert freeze_problems(repo) == []


def test_a_changed_detector_file_is_reported(repo: Path) -> None:
    (repo / "src/orthrus/discover/static/scan.py").write_text("v2\n", encoding="utf-8")
    assert frozen_changes(repo) == ["src/orthrus/discover/static/scan.py"]


def test_a_committed_policy_change_is_reported(repo: Path) -> None:
    (repo / "policy/limits.yaml").write_text("v2\n", encoding="utf-8")
    _git(repo, "commit", "-q", "-am", "change")
    assert frozen_changes(repo) == ["policy/limits.yaml"]


def test_a_deleted_file_is_reported(repo: Path) -> None:
    (repo / "policy/limits.yaml").unlink()
    assert frozen_changes(repo) == ["policy/limits.yaml"]


def test_a_new_untracked_file_is_reported(repo: Path) -> None:
    (repo / "policy/new.yaml").write_text("x\n", encoding="utf-8")
    assert frozen_changes(repo) == ["policy/new.yaml"]


def test_changes_elsewhere_are_ignored(repo: Path) -> None:
    (repo / "README.md").write_text("v2\n", encoding="utf-8")
    assert freeze_problems(repo) == []


def test_problems_name_the_path_and_the_consequence(repo: Path) -> None:
    (repo / "policy/limits.yaml").write_text("v2\n", encoding="utf-8")
    assert freeze_problems(repo) == [
        f"policy/limits.yaml: differs from {FREEZE_TAG}; this voids the fresh set (ADR-0037 O6)"
    ]


def test_nothing_is_checked_before_the_fresh_set_exists(repo: Path) -> None:
    (repo / "bench" / "fresh").rmdir()
    (repo / "policy/limits.yaml").write_text("v2\n", encoding="utf-8")
    assert freeze_problems(repo) == []


def test_a_missing_tag_fails_closed(repo: Path) -> None:
    _git(repo, "tag", "-d", FREEZE_TAG)
    problems = freeze_problems(repo)
    assert len(problems) == 1
    assert problems[0].startswith(f"tag {FREEZE_TAG} not found")


def test_this_repository_matches_the_freeze() -> None:
    assert freeze_problems(REPO) == []
