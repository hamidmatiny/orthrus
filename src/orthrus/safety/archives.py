"""Guarded archive extraction (zip, tar, tar.gz) with nesting, ratio and path limits."""

from __future__ import annotations

import posixpath
import stat
import tarfile
import zipfile
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
from typing import IO

from orthrus.errors import LimitExceeded, ParseError, PathEscape
from orthrus.safety.limits import Limits
from orthrus.safety.paths import resolve_within

_CHUNK = 64 * 1024
_ARCHIVE_SUFFIXES = (".zip", ".tar", ".tar.gz", ".tgz")


@dataclass
class _Budget:
    limits: Limits
    allowed_out: int
    written: int = 0
    files: int = 0

    def add_bytes(self, n: int) -> None:
        self.written += n
        if self.written > self.limits.max_total_bytes:
            raise LimitExceeded("max_total_bytes", "archive expands past max_total_bytes")
        if self.written > self.allowed_out:
            raise LimitExceeded(
                "max_decompression_ratio",
                f"expanded size exceeds {self.limits.max_decompression_ratio}x the archive size",
            )

    def add_file(self) -> None:
        self.files += 1
        if self.files > self.limits.max_file_count:
            raise LimitExceeded("max_file_count", "archive holds too many members")


def _member_target(dest: Path, name: str) -> Path:
    return resolve_within(dest, name)


def _check_link(dest: Path, target: Path, member: tarfile.TarInfo) -> None:
    """Raise PathEscape if a tar link's target would leave ``dest``."""
    if member.linkname.startswith("/") or PureWindowsPath(member.linkname).drive:
        raise PathEscape(f"absolute link target: {member.name!r} -> {member.linkname!r}")
    if member.issym():
        base = target.parent.relative_to(dest.resolve()).as_posix()
        joined = posixpath.normpath(posixpath.join(base, member.linkname))
    else:
        joined = posixpath.normpath(member.linkname)
    if joined == ".." or joined.startswith("../"):
        raise PathEscape(f"link escapes destination: {member.name!r} -> {member.linkname!r}")


def _refuse_git(name: str) -> None:
    """ADR-0051 H1: a member inside a ``.git`` directory, in any letter case, is refused."""
    if any(part.lower() == ".git" for part in name.replace("\\", "/").split("/")):
        raise PathEscape(f"git metadata member not allowed: {name!r}")


def _copy(src: IO[bytes], target: Path, budget: _Budget) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("xb") as out:
        while chunk := src.read(_CHUNK):
            budget.add_bytes(len(chunk))
            out.write(chunk)


def _is_archive_name(name: str) -> bool:
    return name.lower().endswith(_ARCHIVE_SUFFIXES)


def safe_extract(
    archive: Path,
    dest: Path,
    limits: Limits,
    _depth: int = 1,
    *,
    nested: bool = True,
    forbid_git: bool = False,
) -> list[str]:
    """Extract ``archive`` into ``dest`` (created if missing). Returns extracted relpaths, sorted.

    Links, devices and FIFOs are never extracted; a link whose target escapes ``dest`` raises
    PathEscape. Archives inside the archive are extracted into ``<member>.d/`` while the
    nesting stays within ``max_archive_nesting``. With ``nested=False`` (a repository tarball,
    ADR-0012 O8) inner archives stay ordinary files, exactly as in the repository. With
    ``forbid_git`` (a corpus tarball, ADR-0051 H1) any member under a ``.git`` directory raises
    PathEscape before anything of it is written.
    """
    if _depth > limits.max_archive_nesting:
        raise LimitExceeded("max_archive_nesting", f"nesting depth {_depth}")
    dest.mkdir(parents=True, exist_ok=True)
    compressed = max(archive.stat().st_size, 1)
    budget = _Budget(limits, allowed_out=compressed * limits.max_decompression_ratio)
    extracted: list[str] = []

    if zipfile.is_zipfile(archive):
        with zipfile.ZipFile(archive) as zf:
            for info in zf.infolist():
                if forbid_git:
                    _refuse_git(info.filename)
                target = _member_target(dest, info.filename)
                mode = info.external_attr >> 16
                if stat.S_ISLNK(mode):
                    raise PathEscape(f"symlink member not allowed: {info.filename!r}")
                if info.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                budget.add_file()
                with zf.open(info) as src:
                    _copy(src, target, budget)
                extracted.append(target.relative_to(dest.resolve()).as_posix())
    elif tarfile.is_tarfile(archive):
        with tarfile.open(archive, "r:*") as tf:
            for member in tf:
                if forbid_git:
                    _refuse_git(member.name)
                target = _member_target(dest, member.name)
                if member.issym() or member.islnk():
                    _check_link(dest, target, member)
                    continue  # links are never extracted
                if member.isdir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                if not member.isfile():
                    continue  # devices, FIFOs
                budget.add_file()
                member_stream = tf.extractfile(member)
                if member_stream is None:
                    continue
                with member_stream:
                    _copy(member_stream, target, budget)
                extracted.append(target.relative_to(dest.resolve()).as_posix())
    else:
        raise ParseError(f"not a zip or tar archive: {archive.name}")

    for rel in list(extracted) if nested else []:
        if _is_archive_name(rel):
            inner = dest.resolve() / rel
            inner_rels = safe_extract(inner, inner.with_name(inner.name + ".d"), limits, _depth + 1)
            extracted.extend(f"{rel}.d/{n}" for n in inner_rels)
    return sorted(extracted)
