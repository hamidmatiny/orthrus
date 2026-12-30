"""P4-A2 / ADR-0012 O8: pinned corpora are verified before extraction and refused on mismatch."""

from __future__ import annotations

import functools
import hashlib
import json
import re
from dataclasses import replace
from pathlib import Path

import pytest

from bench import corpora
from bench.corpora import MARKER, Entry, FetchError, extracted_root, fetch
from orthrus.errors import PathEscape
from orthrus.policy.loader import load_policy
from orthrus.safety.limits import Limits
from tests.bench.tarballs import gz_tarball
from tests.conftest import REPO

COMMIT = "a" * 40


@functools.cache
def _limits() -> Limits:
    # Loaded lazily: a policy that fails to load must fail tests, not abort collection.
    return load_policy(REPO / "policy").limits()


def _tarball(path: Path, members: dict[str, bytes]) -> bytes:
    blob = gz_tarball(members)
    path.write_bytes(blob)
    return blob


def _tree(members: dict[str, bytes]) -> str:
    pairs = sorted([n.split("/", 1)[1], hashlib.sha256(d).hexdigest()] for n, d in members.items())
    return hashlib.sha256(json.dumps(pairs, separators=(",", ":")).encode()).hexdigest()


def _entry(blob: bytes, members: dict[str, bytes] | None = None) -> Entry:
    return Entry(
        set_name="oss_holdout",
        repo="acme/bot",
        stratum="python",
        commit=COMMIT,
        tarball_url=f"https://codeload.github.com/acme/bot/tar.gz/{COMMIT}",
        tarball_sha256=hashlib.sha256(blob).hexdigest(),
        tarball_bytes=len(blob),
        tree_sha256=_tree(members) if members is not None else "f" * 64,
    )


class FakeDownload:
    def __init__(self, blob: bytes) -> None:
        self.blob = blob
        self.calls = 0
        self.max_bytes: list[int] = []

    def __call__(self, url: str, dest: Path, max_bytes: int) -> None:
        self.calls += 1
        self.max_bytes.append(max_bytes)
        assert url.startswith(corpora.ALLOWED_URL_PREFIX)
        dest.write_bytes(self.blob)


GOOD = {
    "bot-aaaa/app.py": b"print('hi')\n",
    "bot-aaaa/fixtures/data.zip": b"PK\x05\x06" + b"\0" * 18,
}


@pytest.fixture
def good(tmp_path: Path) -> tuple[Entry, FakeDownload]:
    blob = _tarball(tmp_path / "src.tar.gz", GOOD)
    return _entry(blob, GOOD), FakeDownload(blob)


def test_fetch_verifies_extracts_and_marks(
    tmp_path: Path, good: tuple[Entry, FakeDownload]
) -> None:
    entry, dl = good
    cache = tmp_path / "cache"
    root = fetch(entry, cache, _limits(), dl)
    assert (
        root == extracted_root(entry, cache) == cache / "corpora" / entry.tree_sha256 / "bot-aaaa"
    )
    assert (root / "app.py").read_bytes() == b"print('hi')\n"
    assert (root.parent / MARKER).read_text(encoding="utf-8") == "bot-aaaa\n"
    # inner archives stay files, exactly as in the repository
    assert (root / "fixtures" / "data.zip").is_file()
    assert not (root / "fixtures" / "data.zip.d").exists()
    assert fetch(entry, cache, _limits(), dl) == root
    assert dl.calls == 1
    assert dl.max_bytes == [_limits().max_total_bytes]


def test_a_completed_tree_is_reused_without_reading_the_tarball(
    tmp_path: Path, good: tuple[Entry, FakeDownload]
) -> None:
    """ADR-0022 (E291): a fetched, marked tree is returned as is; nothing is re-extracted."""
    entry, dl = good
    cache = tmp_path / "cache"
    root = fetch(entry, cache, _limits(), dl)
    for tarball in (cache / "tarballs").iterdir():
        tarball.unlink()
    (root / "local-note.txt").write_text("kept\n", encoding="utf-8")
    assert fetch(entry, cache, _limits(), dl) == root
    assert dl.calls == 1
    assert (root / "local-note.txt").read_text(encoding="utf-8") == "kept\n"


def test_tree_sha256_is_jcs_of_sorted_path_and_file_hash_pairs(tmp_path: Path) -> None:
    members = {"t/b.py": b"b", "t/a/z.txt": b"z", "t/a.py": b"\xc3\xa9"}
    blob = _tarball(tmp_path / "x.tar.gz", members)
    expected = _tree(members)
    # an independent spelling of JCS for these plain strings
    pairs = sorted([n.split("/", 1)[1], hashlib.sha256(d).hexdigest()] for n, d in members.items())
    assert json.dumps(pairs, separators=(",", ":")).encode() == corpora.canonicalize(pairs)
    assert corpora.archive_tree_sha256(tmp_path / "x.tar.gz", _limits()) == expected
    reordered = dict(reversed(list(members.items())))
    other = _tarball(tmp_path / "y.tar.gz", reordered)
    assert other != blob
    assert corpora.archive_tree_sha256(tmp_path / "y.tar.gz", _limits()) == expected


def test_tree_sha256_sorts_pairs_whatever_order_files_arrive_in(tmp_path: Path) -> None:
    for name, data in {"b.py": b"b", "a.py": b"a", "c/d.txt": b"d"}.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_bytes(data)
    in_order = corpora.tree_sha256(tmp_path, ["a.py", "b.py", "c/d.txt"])
    assert corpora.tree_sha256(tmp_path, ["c/d.txt", "b.py", "a.py"]) == in_order


def test_renamed_top_folder_still_verifies(
    tmp_path: Path, good: tuple[Entry, FakeDownload]
) -> None:
    entry, _ = good
    renamed = {n.replace("bot-aaaa/", "renamed-aaaa/"): d for n, d in GOOD.items()}
    blob = gz_tarball(renamed)
    assert hashlib.sha256(blob).hexdigest() != entry.tarball_sha256
    root = fetch(entry, tmp_path / "cache", _limits(), FakeDownload(blob))
    assert root.name == "renamed-aaaa"
    assert (root / "app.py").read_bytes() == GOOD["bot-aaaa/app.py"]


@pytest.mark.parametrize(
    "change",
    [
        {"bot-aaaa/app.py": b"print('pwned')\n"},
        {"bot-aaaa/extra.py": b"x"},
        {"bot-aaaa/app.py": None},
    ],
    ids=["changed-file", "added-file", "removed-file"],
)
def test_changed_content_is_refused_deleted_and_never_marked(
    tmp_path: Path, good: tuple[Entry, FakeDownload], change: dict[str, bytes | None]
) -> None:
    entry, _ = good
    members = {**GOOD, **change}
    blob = gz_tarball({n: d for n, d in members.items() if d is not None})
    cache = tmp_path / "cache"
    with pytest.raises(FetchError, match=r"tree SHA-256 .* does not match the pinned"):
        fetch(entry, cache, _limits(), FakeDownload(blob))
    assert list((cache / "tarballs").iterdir()) == []
    assert list((cache / "corpora").iterdir()) == []
    assert extracted_root(entry, cache).name == "NOT-FETCHED-run-make-fetch-corpora"


def test_tarball_hash_and_size_are_informational(
    tmp_path: Path, good: tuple[Entry, FakeDownload]
) -> None:
    entry, dl = good
    info_only = replace(entry, tarball_sha256="0" * 64, tarball_bytes=entry.tarball_bytes + 1)
    assert fetch(info_only, tmp_path / "c", _limits(), dl).name == "bot-aaaa"


def test_cached_tarball_is_rechecked_before_extraction(
    tmp_path: Path, good: tuple[Entry, FakeDownload]
) -> None:
    entry, dl = good
    cache = tmp_path / "cache"
    fetch(entry, cache, _limits(), dl)
    tarball = cache / "tarballs" / f"{entry.tree_sha256}.tar.gz"
    tarball.write_bytes(gz_tarball({**GOOD, "bot-aaaa/app.py": b"print('ho')\n"}))
    (cache / "corpora" / entry.tree_sha256 / MARKER).unlink()  # force re-extraction
    with pytest.raises(FetchError, match="does not match the pinned"):
        fetch(entry, cache, _limits(), dl)
    assert not tarball.exists()
    assert dl.calls == 1


def test_tarball_cached_under_its_old_name_is_adopted_and_verified(
    tmp_path: Path, good: tuple[Entry, FakeDownload]
) -> None:
    entry, dl = good
    cache = tmp_path / "cache"
    (cache / "tarballs").mkdir(parents=True)
    (cache / "tarballs" / f"{entry.tarball_sha256}.tar.gz").write_bytes(dl.blob)
    assert fetch(entry, cache, _limits(), dl).name == "bot-aaaa"
    assert dl.calls == 0
    assert sorted(p.name for p in (cache / "tarballs").iterdir()) == [f"{entry.tree_sha256}.tar.gz"]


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
            f'    tarball_url: "{url}"\n    tarball_sha256: "{"0" * 64}"\n    tarball_bytes: 1\n'
            f'    tree_sha256: "{"0" * 64}"\n',
            encoding="utf-8",
        )
        with pytest.raises(FetchError, match="not a pinned codeload URL"):
            corpora.load_manifest("oss_holdout", bench)


def test_committed_manifests_are_pinned() -> None:
    # ADR-0037: the fresh manifest exists only once the walk has pinned its first batch.
    walked = (REPO / "bench" / "fresh" / "manifest.yaml").is_file()
    for set_name in (s for s in corpora.REMOTE_SETS if s != "fresh" or walked):
        entries = corpora.load_manifest(set_name)
        assert entries
        assert all(len(e.commit) == 40 and len(e.tree_sha256) == 64 for e in entries)
        # informational, but still a full SHA-256: a truncated pin is a corrupt manifest
        assert all(re.fullmatch(r"[0-9a-f]{64}", e.tarball_sha256) for e in entries)
        assert len({e.repo for e in entries}) == len(entries)


@pytest.mark.parametrize("tree", ["", "0" * 63, "G" * 64])
def test_manifest_entry_without_a_valid_tree_hash_is_refused(tmp_path: Path, tree: str) -> None:
    bench = tmp_path / "bench"
    (bench / "oss_holdout").mkdir(parents=True)
    url = f"https://codeload.github.com/acme/bot/tar.gz/{COMMIT}"
    line = f'    tree_sha256: "{tree}"\n' if tree else ""
    (bench / "oss_holdout" / "manifest.yaml").write_text(
        f'repos:\n  - repo: "acme/bot"\n    stratum: "python"\n    commit: "{COMMIT}"\n'
        f'    tarball_url: "{url}"\n    tarball_sha256: "{"0" * 64}"\n    tarball_bytes: 1\n'
        + line,
        encoding="utf-8",
    )
    with pytest.raises(FetchError, match="no valid tree_sha256 pinned"):
        corpora.load_manifest("oss_holdout", bench)


def test_present_sets_leave_out_fresh_until_it_is_walked(tmp_path: Path) -> None:
    others = ("oss_holdout", "clean", "dev2", "author_dev", "author_holdout", "dev3")
    assert corpora.present_sets(tmp_path) == others
    (tmp_path / "fresh").mkdir()
    assert corpora.present_sets(tmp_path) == others
    (tmp_path / "fresh" / "manifest.yaml").write_text("repos: []\n", encoding="utf-8")
    assert corpora.present_sets(tmp_path) == (*others, "fresh")


def test_scripts_default_to_the_present_sets() -> None:
    # CI runs `make fetch-corpora` with no --set; before the walk there is no fresh manifest.
    for rel in ("scripts/fetch_corpus.py", "scripts/tree_hashes.py"):
        text = (REPO / rel).read_text(encoding="utf-8")
        assert "args.sets or present_sets()" in text
        assert "args.sets or REMOTE_SETS" not in text
