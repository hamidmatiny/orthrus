"""S2 (path parts) and walker limits (BUILD_PROMPT §0.8)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from orthrus.errors import LimitExceeded, PathEscape
from orthrus.safety.paths import _check_relative, _ensure_contained, resolve_within, walk
from tests.conftest import small


@pytest.mark.parametrize(
    "candidate",
    [
        "../etc/passwd",
        "a/../../b",
        "a/..",
        "..",
        "a\\..\\..\\b",
        "/etc/passwd",
        "\\\\server\\x",
        "C:\\Windows",
        "c:/x",
        "a\x00b",
    ],
)
def test_traversal_absolute_and_nul_rejected(tmp_path: Path, candidate: str) -> None:
    with pytest.raises(PathEscape):
        resolve_within(tmp_path, candidate)


def test_plain_relative_path_resolves_inside(tmp_path: Path) -> None:
    assert resolve_within(tmp_path, "a/b.txt") == tmp_path.resolve() / "a" / "b.txt"


def test_symlink_escaping_root_rejected(tmp_path: Path) -> None:
    root = tmp_path / "root"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    (root / "link").symlink_to(outside, target_is_directory=True)
    with pytest.raises(PathEscape):
        resolve_within(root, "link/secret.txt")


def test_symlink_inside_root_allowed(tmp_path: Path) -> None:
    (tmp_path / "real").mkdir()
    (tmp_path / "alias").symlink_to(tmp_path / "real", target_is_directory=True)
    assert resolve_within(tmp_path, "alias/x") == tmp_path.resolve() / "real" / "x"


def _tree(root: Path) -> None:
    (root / "b").mkdir(parents=True)
    (root / "a.txt").write_text("a")
    (root / "b" / "c.txt").write_text("c")


def test_walk_is_sorted_and_relative(tmp_path: Path) -> None:
    _tree(tmp_path)
    (tmp_path / "0.txt").write_text("0")
    result = walk(tmp_path, small())
    assert [e.relpath for e in result.entries] == ["0.txt", "a.txt", "b/c.txt"]
    assert result.skipped == []


def test_walk_skips_escaping_file_symlink_and_does_not_enter_symlinked_dirs(
    tmp_path: Path,
) -> None:
    root = tmp_path / "root"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    (outside / "secret.txt").write_text("s")
    (root / "ok.txt").write_text("ok")
    (root / "leak.txt").symlink_to(outside / "secret.txt")
    (root / "dirlink").symlink_to(outside, target_is_directory=True)
    (root / "inner.txt").symlink_to(root / "ok.txt")
    result = walk(root, small())
    assert [e.relpath for e in result.entries] == ["inner.txt", "ok.txt"]
    assert ("leak.txt", "symlink escapes scan root") in result.skipped
    assert ("dirlink", "symlinked directory not followed") in result.skipped


def test_walk_skips_files_over_max_file_bytes(tmp_path: Path) -> None:
    (tmp_path / "big.bin").write_bytes(b"x" * 1001)
    (tmp_path / "fits.bin").write_bytes(b"x" * 1000)
    result = walk(tmp_path, small(max_file_bytes=1000))
    assert [e.relpath for e in result.entries] == ["fits.bin"]
    assert result.skipped == [("big.bin", "file larger than max_file_bytes")]


def test_walk_dir_depth_boundary(tmp_path: Path) -> None:
    deep = tmp_path.joinpath("1", "2", "3")
    deep.mkdir(parents=True)
    (deep / "f").write_text("f")
    assert [e.relpath for e in walk(tmp_path, small(max_dir_depth=3)).entries] == ["1/2/3/f"]
    with pytest.raises(LimitExceeded) as exc:
        walk(tmp_path, small(max_dir_depth=2))
    assert exc.value.limit_id == "max_dir_depth"


def test_walk_file_count_limit(tmp_path: Path) -> None:
    for i in range(3):
        (tmp_path / f"{i}.txt").write_text("x")
    with pytest.raises(LimitExceeded) as exc:
        walk(tmp_path, small(max_file_count=2))
    assert exc.value.limit_id == "max_file_count"


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="needs mkfifo")
def test_walk_skips_special_files(tmp_path: Path) -> None:
    os.mkfifo(tmp_path / "fifo")
    result = walk(tmp_path, small())
    assert result.entries == []
    assert result.skipped == [("fifo", "not a regular file")]


@pytest.mark.parametrize("candidate", ["..", "../x", "a/../../x", "a/.."])
def test_lexical_guard_alone_rejects_parent_refs(candidate: str) -> None:
    """Guard 1 of 2 (M24): the lexical check, before anything touches the filesystem."""
    with pytest.raises(PathEscape, match="parent"):
        _check_relative(candidate)


def test_containment_guard_alone_rejects_resolved_paths_outside(tmp_path: Path) -> None:
    """Guard 2 of 2 (M25): containment after resolution, given a path with no '..' in it."""
    root = tmp_path / "root"
    root.mkdir()
    r = root.resolve()
    with pytest.raises(PathEscape, match="outside the root"):
        _ensure_contained(r, tmp_path.resolve() / "sibling", "sibling")
    assert _ensure_contained(r, r / "inside", "inside") == r / "inside"
