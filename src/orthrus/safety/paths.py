"""Path confinement and a limit-enforcing directory walker (BUILD_PROMPT §0.8)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath, PureWindowsPath

from orthrus.errors import LimitExceeded, PathEscape
from orthrus.safety.limits import Limits, ScanBudget


def _check_relative(candidate: str) -> PurePosixPath:
    """First guard, lexical only: no NUL, no absolute forms, no ``..`` components."""
    if "\x00" in candidate:
        raise PathEscape("path contains a NUL byte")
    normalised = candidate.replace("\\", "/")
    win = PureWindowsPath(candidate)
    if win.drive or win.root or normalised.startswith("/"):
        raise PathEscape(f"absolute path not allowed: {candidate!r}")
    rel = PurePosixPath(normalised)
    if ".." in rel.parts:
        raise PathEscape(f"parent reference not allowed: {candidate!r}")
    return rel


def resolve_within(root: Path, candidate: str) -> Path:
    """Resolve ``candidate`` (relative) under ``root``; raise PathEscape if it leaves ``root``.

    Rejects absolute paths (POSIX and Windows forms), ``..`` components, NUL bytes, and
    symlinks anywhere on the path that point outside ``root``.
    """
    root_resolved = root.resolve(strict=True)
    rel = _check_relative(candidate)
    full = root_resolved.joinpath(*rel.parts).resolve(strict=False)
    return _ensure_contained(root_resolved, full, candidate)


def _ensure_contained(root_resolved: Path, full: Path, candidate: str) -> Path:
    """Second, independent guard: after resolving symlinks, the path must still be inside."""
    if not full.is_relative_to(root_resolved):
        raise PathEscape(f"{candidate!r} resolves outside the root")
    return full


@dataclass(frozen=True)
class WalkEntry:
    relpath: str  # POSIX separators, relative to the scan root
    path: Path
    size: int


@dataclass
class WalkResult:
    entries: list[WalkEntry] = field(default_factory=list)
    skipped: list[tuple[str, str]] = field(default_factory=list)  # (relpath, reason)


def walk(root: Path, limits: Limits, budget: ScanBudget | None = None) -> WalkResult:
    """Deterministic walk of regular files under ``root``.

    - directories are visited in sorted order and symlinked directories are never entered;
    - symlinked files are followed only if they resolve inside ``root``; others are skipped;
    - files over ``max_file_bytes`` are skipped (recorded), not read;
    - ``max_dir_depth``, ``max_file_count`` and ``max_total_bytes`` raise LimitExceeded.
    """
    root_resolved = root.resolve(strict=True)
    budget = budget if budget is not None else ScanBudget(limits)
    result = WalkResult()
    for dirpath, dirnames, filenames in os.walk(root_resolved, followlinks=False):
        here = Path(dirpath)
        depth = len(here.relative_to(root_resolved).parts)
        if depth > limits.max_dir_depth:
            raise LimitExceeded("max_dir_depth", f"{depth} > {limits.max_dir_depth}")
        kept_dirs = []
        for name in sorted(dirnames):
            sub = here / name
            if sub.is_symlink():
                rel = sub.relative_to(root_resolved).as_posix()
                result.skipped.append((rel, "symlinked directory not followed"))
            else:
                kept_dirs.append(name)
        dirnames[:] = kept_dirs
        for name in sorted(filenames):
            path = here / name
            rel = path.relative_to(root_resolved).as_posix()
            if path.is_symlink():
                target = path.resolve(strict=False)
                if not target.is_relative_to(root_resolved):
                    result.skipped.append((rel, "symlink escapes scan root"))
                    continue
                if not target.is_file():
                    result.skipped.append((rel, "symlink target is not a regular file"))
                    continue
            elif not path.is_file():
                result.skipped.append((rel, "not a regular file"))
                continue
            size = path.stat().st_size
            if size > limits.max_file_bytes:
                result.skipped.append((rel, "file larger than max_file_bytes"))
                continue
            budget.add_file(size)
            result.entries.append(WalkEntry(relpath=rel, path=path, size=size))
    return result
