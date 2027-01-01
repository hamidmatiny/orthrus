"""No git runs inside a corpus tree, and no corpus tarball may carry a ``.git`` (ADR-0051 H1).

A ``.git/config`` planted in a corpus could name a command (``core.fsmonitor``) that
``git status`` runs. The dev runner runs git only from the bench's own repository, with system and
global config off and fsmonitor and hooks disabled; extraction refuses any ``.git`` member.
"""

from __future__ import annotations

import io
import subprocess
import tarfile
import zipfile
from pathlib import Path

import pytest

from bench.corpora import extract_and_hash
from bench.scorer import run_dev
from orthrus.errors import PathEscape
from orthrus.policy.loader import load_policy
from orthrus.safety.archives import safe_extract
from orthrus.safety.limits import Limits
from tests.conftest import REPO


def default_limits() -> Limits:
    return load_policy(REPO / "policy").limits()


def _git(*args: str) -> None:
    subprocess.run(["git", *args], check=True, capture_output=True)


def _repo(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    _git("init", "-q", str(path))
    for k, v in (("user.email", "t@example.invalid"), ("user.name", "t")):
        _git("-C", str(path), "config", k, v)
    return path


def _plant(repo: Path, marker: Path) -> None:
    """A corpus's own git config naming a command for ``git status`` to run."""
    _git("-C", str(repo), "config", "core.fsmonitor", f"touch '{marker}'; false")


def test_a_planted_git_config_in_a_fetched_corpus_runs_nothing(tmp_path: Path) -> None:
    bench_repo = _repo(tmp_path / "repo")
    (bench_repo / "bench").mkdir()
    corpus = _repo(tmp_path / "cache" / "corpora" / "abc" / "top")  # outside the bench repository
    (corpus / "agent.py").write_text("x = 1\n", encoding="utf-8")
    marker = tmp_path / "ran"
    _plant(corpus, marker)
    assert run_dev.uncommitted(bench_repo, [corpus]) == []
    assert not marker.exists()


def test_a_git_directory_planted_in_a_bench_corpus_is_never_read(tmp_path: Path) -> None:
    bench_repo = _repo(tmp_path / "repo")
    corpus = bench_repo / "bench" / "dev" / "python"
    corpus.mkdir(parents=True)
    (corpus / "agent.py").write_text("x = 1\n", encoding="utf-8")
    _repo(corpus)
    marker = tmp_path / "ran"
    _plant(corpus, marker)
    run_dev.uncommitted(bench_repo, [corpus])
    assert not marker.exists()


def test_the_bench_repository_s_own_fsmonitor_is_disabled(tmp_path: Path) -> None:
    bench_repo = _repo(tmp_path / "repo")
    corpus = bench_repo / "bench" / "dev" / "python"
    corpus.mkdir(parents=True)
    (corpus / "new.py").write_text("x = 1\n", encoding="utf-8")
    marker = tmp_path / "ran"
    _plant(bench_repo, marker)
    assert run_dev.uncommitted(bench_repo, [corpus]) == ["bench/dev/python/new.py"]
    assert not marker.exists()


@pytest.mark.parametrize("var", ["GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM"])
def test_global_and_system_config_do_not_change_the_answer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, var: str
) -> None:
    ignore_all = tmp_path / "ignore-all"
    ignore_all.write_text("*\n", encoding="utf-8")
    config = tmp_path / "gitconfig"
    config.write_text(f"[core]\n\texcludesFile = {ignore_all}\n", encoding="utf-8")
    monkeypatch.setenv(var, str(config))
    bench_repo = _repo(tmp_path / "repo")
    corpus = bench_repo / "bench" / "dev" / "python"
    corpus.mkdir(parents=True)
    (corpus / "new.py").write_text("x = 1\n", encoding="utf-8")
    assert run_dev.uncommitted(bench_repo, [corpus]) == ["bench/dev/python/new.py"]


def _tar(path: Path, names: list[str]) -> Path:
    with tarfile.open(path, "w:gz") as tf:
        for name in names:
            info = tarfile.TarInfo(name)
            info.size = 2
            tf.addfile(info, io.BytesIO(b"x\n"))
    return path


def _zip(path: Path, names: list[str]) -> Path:
    with zipfile.ZipFile(path, "w") as zf:
        for name in names:
            zf.writestr(name, "x\n")
    return path


@pytest.mark.parametrize("git", ["top/.git/config", "top/sub/.GIT/config", "top/.Git/hooks/x"])
@pytest.mark.parametrize("make", [_tar, _zip])
def test_a_git_member_is_refused_at_extraction(tmp_path: Path, git: str, make: object) -> None:
    archive = make(tmp_path / "a.archive", ["top/agent.py", git])  # type: ignore[operator]
    with pytest.raises(PathEscape, match="git metadata"):
        safe_extract(archive, tmp_path / "out", default_limits(), nested=False, forbid_git=True)
    assert not any(p.name.lower() == ".git" for p in (tmp_path / "out").rglob("*"))


def test_a_corpus_tarball_with_a_git_member_is_refused(tmp_path: Path) -> None:
    tarball = _tar(tmp_path / "t.tar.gz", ["top/agent.py", "top/.git/config"])
    with pytest.raises(PathEscape, match="git metadata"):
        extract_and_hash(tarball, tmp_path / "staging", default_limits())


def test_a_corpus_tarball_without_git_extracts(tmp_path: Path) -> None:
    tarball = _tar(tmp_path / "t.tar.gz", ["top/agent.py", "top/.github/workflows/ci.yml"])
    top, _ = extract_and_hash(tarball, tmp_path / "staging", default_limits())
    assert top == "top"
