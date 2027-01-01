"""Pinned remote corpora: manifest, cache, verified download and guarded extraction (ADR-0012 O8).

The OSS holdout, the clean corpus and dev-2 are not vendored. Each manifest entry pins a GitHub
tarball URL by commit SHA and the content of its tree by ``tree_sha256`` (ADR-0012 O12): the
SHA-256 of the JCS list of ``[path, file SHA-256]`` pairs, sorted by path, paths relative to the
archive's top folder. ``fetch`` downloads into a cache outside the repository, extracts into
staging with the §0.8 limits, and refuses (deleting tarball and staging) when the tree hash
differs. ``tarball_sha256`` and ``tarball_bytes`` are informational. A completion marker is
written last, so a partly extracted or unverified tree is never used.

No ORTHRUS detector, scanner or scorer is called here.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import tempfile
import urllib.request
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from orthrus.errors import OrthrusError
from orthrus.report.canonical_json import canonicalize
from orthrus.safety.archives import safe_extract
from orthrus.safety.limits import BOOTSTRAP, Limits, load_yaml

BENCH = Path(__file__).resolve().parent
# dev2: ADR-0013; author_dev, author_holdout: ADR-0026; dev3: ADR-0039; fresh: ADR-0037 O5
REMOTE_SETS = ("oss_holdout", "clean", "dev2", "author_dev", "author_holdout", "dev3", "fresh")
MARKER = ".orthrus-complete"
_CHUNK = 1 << 20
ALLOWED_URL_PREFIX = "https://codeload.github.com/"


class FetchError(OrthrusError):
    exit_code = 2


@dataclass(frozen=True)
class Entry:
    set_name: str
    repo: str
    stratum: str
    commit: str
    tarball_url: str
    tarball_sha256: str  # informational (ADR-0012 O12)
    tarball_bytes: int  # informational (ADR-0012 O12)
    tree_sha256: str

    @property
    def dirname(self) -> str:
        return self.repo.replace("/", "__")


def cache_dir(environ: Mapping[str, str] = os.environ) -> Path:
    """$ORTHRUS_CACHE, else ~/.cache/orthrus. Always outside the repository."""
    base = environ.get("ORTHRUS_CACHE")
    path = Path(base) if base else Path.home() / ".cache" / "orthrus"
    repo = BENCH.parent.resolve()
    resolved = path.resolve()
    if resolved == repo or repo in resolved.parents:
        raise FetchError(f"cache {path} is inside the repository; corpora are never vendored")
    return path


def present_sets(bench: Path = BENCH) -> tuple[str, ...]:
    """REMOTE_SETS, without ``fresh`` until the walk writes its manifest (ADR-0037 O4).

    Every other set must have a manifest: a missing one still fails when it is loaded.
    """
    walked = (bench / "fresh" / "manifest.yaml").is_file()
    return tuple(s for s in REMOTE_SETS if s != "fresh" or walked)


def load_manifest(set_name: str, bench: Path = BENCH) -> list[Entry]:
    doc = load_yaml((bench / set_name / "manifest.yaml").read_bytes(), BOOTSTRAP)
    entries = []
    for raw in doc["repos"]:
        e = Entry(
            set_name=set_name,
            repo=str(raw["repo"]),
            stratum=str(raw["stratum"]),
            commit=str(raw["commit"]),
            tarball_url=str(raw["tarball_url"]),
            tarball_sha256=str(raw["tarball_sha256"]),
            tarball_bytes=int(raw["tarball_bytes"]),
            tree_sha256=str(raw.get("tree_sha256", "")),
        )
        if len(e.tree_sha256) != 64 or not all(c in "0123456789abcdef" for c in e.tree_sha256):
            raise FetchError(f"{set_name}/{e.repo}: no valid tree_sha256 pinned (ADR-0012 O12)")
        if not e.tarball_url.startswith(ALLOWED_URL_PREFIX) or e.commit not in e.tarball_url:
            raise FetchError(f"{set_name}/{e.repo}: tarball URL is not a pinned codeload URL")
        entries.append(e)
    return entries


def entry_for(set_name: str, repo: str, bench: Path = BENCH) -> Entry:
    for e in load_manifest(set_name, bench):
        if e.repo == repo:
            return e
    raise FetchError(f"{set_name}: {repo} is not in the manifest")


def extracted_root(entry: Entry, cache: Path) -> Path:
    """The repository tree for ``entry``: the tarball's single top directory.

    Returns a path under the cache even when the corpus is not fetched, so readers fail with a
    clear "cannot read" rather than silently reading something else.
    """
    tree = cache / "corpora" / entry.tree_sha256
    marker = tree / MARKER
    if not marker.is_file():
        return tree / "NOT-FETCHED-run-make-fetch-corpora"
    return tree / marker.read_text(encoding="utf-8").strip()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


Downloader = Callable[[str, Path, int], None]


def http_download(url: str, dest: Path, max_bytes: int) -> None:
    """Stream ``url`` to ``dest``; stop with FetchError past ``max_bytes``."""
    if not url.startswith(ALLOWED_URL_PREFIX):
        raise FetchError(f"refusing to download from {url}")
    size = 0
    with urllib.request.urlopen(url, timeout=300) as resp, dest.open("wb") as out:  # noqa: S310
        while chunk := resp.read(_CHUNK):
            size += len(chunk)
            if size > max_bytes:
                raise FetchError(f"{url}: more than the pinned {max_bytes} bytes")
            out.write(chunk)


def tree_sha256(root: Path, files: Iterable[str]) -> str:
    """ADR-0012 O12: SHA-256 of the JCS list of [path, file SHA-256], sorted by path.

    ``files`` are the regular files under ``root`` as paths relative to ``root``.
    """
    pairs = sorted([rel, sha256_file(root / rel)] for rel in files)
    return hashlib.sha256(canonicalize(pairs)).hexdigest()


def extract_and_hash(tarball: Path, staging: Path, limits: Limits) -> tuple[str, str]:
    """Guarded extraction into ``staging``; returns (top folder, tree_sha256)."""
    rels = safe_extract(tarball, staging, limits, nested=False, forbid_git=True)
    tops = sorted(p.name for p in staging.iterdir())
    if len(tops) != 1 or not (staging / tops[0]).is_dir():
        raise FetchError(f"{tarball.name}: tarball does not hold exactly one top directory")
    top = tops[0]
    prefix = top + "/"  # one top directory, so every extracted file lies under it
    return top, tree_sha256(staging / top, (r[len(prefix) :] for r in rels))


def archive_tree_sha256(tarball: Path, limits: Limits) -> str:
    """tree_sha256 of ``tarball``, extracted into a temporary directory that is then removed."""
    with tempfile.TemporaryDirectory(prefix="orthrus-tree-") as tmp:
        return extract_and_hash(tarball, Path(tmp) / "x", limits)[1]


def fetch(entry: Entry, cache: Path, limits: Limits, download: Downloader = http_download) -> Path:
    """Make ``entry`` available under the cache and return its repository root."""
    done = extracted_root(entry, cache)
    if done.is_dir():
        return done
    tarballs = cache / "tarballs"
    tarballs.mkdir(parents=True, exist_ok=True)
    tarball = tarballs / f"{entry.tree_sha256}.tar.gz"
    legacy = tarballs / f"{entry.tarball_sha256}.tar.gz"
    if not tarball.is_file() and legacy.is_file():
        legacy.replace(tarball)  # cached under its pre-O12 name; verified below like any other
    if not tarball.is_file():
        part = tarball.with_suffix(".part")
        try:
            download(entry.tarball_url, part, limits.max_total_bytes)
        except BaseException:
            part.unlink(missing_ok=True)
            raise
        part.replace(tarball)

    tree = cache / "corpora" / entry.tree_sha256
    staging = tree.with_name(tree.name + ".tmp")
    shutil.rmtree(staging, ignore_errors=True)
    shutil.rmtree(tree, ignore_errors=True)
    try:
        top, digest = extract_and_hash(tarball, staging, limits)
        if digest != entry.tree_sha256:
            raise FetchError(
                f"{entry.repo}: tree SHA-256 {digest} does not match the pinned "
                f"{entry.tree_sha256}; tarball and extraction deleted"
            )
        (staging / MARKER).write_text(top + "\n", encoding="utf-8")
        staging.replace(tree)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        tarball.unlink(missing_ok=True)  # an unverified tarball never stays in the cache
        raise
    return tree / top


def fetch_all(
    set_names: tuple[str, ...], cache: Path, limits: Limits, download: Downloader = http_download
) -> dict[str, Any]:
    fetched = {}
    for set_name in set_names:
        for entry in load_manifest(set_name):
            fetched[f"{set_name}/{entry.repo}"] = fetch(entry, cache, limits, download)
    return fetched
