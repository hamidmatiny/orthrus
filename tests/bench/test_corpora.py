"""P4-A2 / ADR-0012 O8: pinned corpora are verified before extraction and refused on mismatch."""

from __future__ import annotations

import functools
import hashlib
import io
import tarfile
from dataclasses import replace
from pathlib import Path

import pytest

from bench import corpora
from bench.corpora import MARKER, Entry, FetchError, extracted_root, fetch
from orthrus.errors import PathEscape
from orthrus.policy.loader import load_policy
from orthrus.safety.limits import Limits
from tests.conftest import REPO

COMMIT = "a" * 40


@functools.cache
def _limits() -> Limits:
    # Loaded lazily: a policy that fails to load must fail tests, not abort collection.
    return load_policy(REPO / "policy").limits()


def _tarball(path: Path, members: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name, data in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
    path.write_bytes(buf.getvalue())
    return buf.getvalue()


def _entry(blob: bytes) -> Entry:
    return Entry(
        set_name="oss_holdout",
        repo="acme/bot",
        stratum="python",
        commit=COMMIT,
        tarball_url=f"https://codeload.github.com/acme/bot/tar.gz/{COMMIT}",
        tarball_sha256=hashlib.sha256(blob).hexdigest(),
        tarball_bytes=len(blob),
    )


class FakeDownload:
    def __init__(self, blob: bytes) -> None:
        self.blob = blob
        self.calls = 0

    def __call__(self, url: str, dest: Path, max_bytes: int) -> None:
        self.calls += 1
        assert url.startswith(corpora.ALLOWED_URL_PREFIX)
        dest.write_bytes(self.blob)


GOOD = {
    "bot-aaaa/app.py": b"print('hi')\n",
    "bot-aaaa/fixtures/data.zip": b"PK\x05\x06" + b"\0" * 18,
}


@pytest.fixture
def good(tmp_path: Path) -> tuple[Entry, FakeDownload]:
    blob = _tarball(tmp_path / "src.tar.gz", GOOD)
    return _entry(blob), FakeDownload(blob)


def test_fetch_verifies_extracts_and_marks(
    tmp_path: Path, good: tuple[Entry, FakeDownload]
) -> None:
    entry, dl = good
    cache = tmp_path / "cache"
    root = fetch(entry, cache, _limits(), dl)
    assert (
        root
        == extracted_root(entry, cache)
        == cache / "corpora" / entry.tarball_sha256 / "bot-aaaa"
    )
    assert (root / "app.py").read_bytes() == b"print('hi')\n"
    assert (root.parent / MARKER).read_text(encoding="utf-8") == "bot-aaaa\n"
    # inner archives stay files, exactly as in the repository
    assert (root / "fixtures" / "data.zip").is_file()
    assert not (root / "fixtures" / "data.zip.d").exists()
    assert fetch(entry, cache, _limits(), dl) == root
    assert dl.calls == 1


def test_tampered_hash_is_refused_deleted_and_never_extracted(
    tmp_path: Path, good: tuple[Entry, FakeDownload]
) -> None:
    entry, dl = good
    tampered = replace(entry, tarball_sha256="0" * 64)
    cache = tmp_path / "cache"
    with pytest.raises(FetchError, match="does not match the pinned"):
        fetch(tampered, cache, _limits(), dl)
    assert list((cache / "tarballs").iterdir()) == []
    assert not (cache / "corpora").exists()
    assert extracted_root(tampered, cache).name == "NOT-FETCHED-run-make-fetch-corpora"


def test_size_mismatch_is_refused(tmp_path: Path, good: tuple[Entry, FakeDownload]) -> None:
    entry, dl = good
    with pytest.raises(FetchError, match="manifest pins"):
        fetch(replace(entry, tarball_bytes=entry.tarball_bytes + 1), tmp_path / "c", _limits(), dl)
    assert list((tmp_path / "c" / "tarballs").iterdir()) == []


def test_cached_tarball_is_rechecked_before_extraction(
    tmp_path: Path, good: tuple[Entry, FakeDownload]
) -> None:
    entry, dl = good
    cache = tmp_path / "cache"
    fetch(entry, cache, _limits(), dl)
    tarball = cache / "tarballs" / f"{entry.tarball_sha256}.tar.gz"
    data = bytearray(tarball.read_bytes())
    data[-1] ^= 0xFF  # same size, different bytes
    tarball.write_bytes(bytes(data))
    (cache / "corpora" / entry.tarball_sha256 / MARKER).unlink()  # force re-extraction
    with pytest.raises(FetchError, match="does not match the pinned"):
        fetch(entry, cache, _limits(), dl)
    assert not tarball.exists()


def test_failed_download_leaves_nothing(tmp_path: Path, good: tuple[Entry, FakeDownload]) -> None:
    entry, _ = good

    def broken(url: str, dest: Path, max_bytes: int) -> None:
        dest.write_bytes(b"partial")
        raise FetchError("connection reset")

    with pytest.raises(FetchError, match="connection reset"):
        fetch(entry, tmp_path / "c", _limits(), broken)
    assert list((tmp_path / "c" / "tarballs").iterdir()) == []


def test_hostile_member_refused_and_no_partial_tree(tmp_path: Path) -> None:
    blob = _tarball(tmp_path / "bad.tar.gz", {"bot/ok.py": b"x", "bot/../../escape.py": b"x"})
    entry = _entry(blob)
    cache = tmp_path / "cache"
    with pytest.raises(PathEscape):
        fetch(entry, cache, _limits(), FakeDownload(blob))
    assert list((cache / "corpora").iterdir()) == []
    assert not (tmp_path / "escape.py").exists()


def test_tarball_must_hold_one_top_directory(tmp_path: Path) -> None:
    blob = _tarball(tmp_path / "two.tar.gz", {"a/x.py": b"x", "b/y.py": b"y"})
    cache = tmp_path / "cache"
    with pytest.raises(FetchError, match="exactly one top directory"):
        fetch(_entry(blob), cache, _limits(), FakeDownload(blob))
    assert list((cache / "corpora").iterdir()) == []


def test_cache_inside_the_repository_is_refused(tmp_path: Path) -> None:
    assert corpora.cache_dir({"ORTHRUS_CACHE": str(tmp_path)}) == tmp_path
    with pytest.raises(FetchError, match="inside the repository"):
        corpora.cache_dir({"ORTHRUS_CACHE": str(REPO / "bench" / "cache")})


def test_only_pinned_codeload_urls(tmp_path: Path) -> None:
    with pytest.raises(FetchError, match="refusing to download"):
        corpora.http_download("https://example.com/x.tar.gz", tmp_path / "x", 10)
    bench = tmp_path / "bench"
    (bench / "oss_holdout").mkdir(parents=True)
    for url in (
        "https://example.com/acme/bot/tar.gz/" + COMMIT,
        "https://codeload.github.com/acme/bot/tar.gz/main",
    ):
        (bench / "oss_holdout" / "manifest.yaml").write_text(
            f'repos:\n  - repo: "acme/bot"\n    stratum: "python"\n    commit: "{COMMIT}"\n'
            f'    tarball_url: "{url}"\n    tarball_sha256: "{"0" * 64}"\n    tarball_bytes: 1\n',
            encoding="utf-8",
        )
        with pytest.raises(FetchError, match="not a pinned codeload URL"):
            corpora.load_manifest("oss_holdout", bench)


def test_committed_manifests_are_pinned() -> None:
    for set_name in corpora.REMOTE_SETS:
        entries = corpora.load_manifest(set_name)
        assert entries
        assert all(len(e.commit) == 40 and len(e.tarball_sha256) == 64 for e in entries)
        assert len({e.repo for e in entries}) == len(entries)
