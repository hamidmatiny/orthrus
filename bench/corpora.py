"""Pinned remote corpora: manifest, cache, verified download and guarded extraction (ADR-0012 O8).

The OSS holdout and the clean corpus are not vendored. Each manifest entry pins a GitHub tarball
by commit SHA and SHA-256. ``fetch`` downloads it into a cache outside the repository, refuses
it (and deletes it) on any size or hash mismatch, and extracts it with the §0.8 limits. A
completion marker is written last, so a partly extracted tree is never used.

No ORTHRUS detector, scanner or scorer is called here.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from orthrus.errors import OrthrusError
from orthrus.safety.archives import safe_extract
from orthrus.safety.limits import BOOTSTRAP, Limits, load_yaml

BENCH = Path(__file__).resolve().parent
REMOTE_SETS = ("oss_holdout", "clean", "dev2")  # dev2: ADR-0013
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
    tarball_sha256: str
    tarball_bytes: int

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
        )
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
    tree = cache / "corpora" / entry.tarball_sha256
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


def _verify(entry: Entry, tarball: Path) -> None:
    size = tarball.stat().st_size
    if size != entry.tarball_bytes:
        tarball.unlink()
        raise FetchError(
            f"{entry.repo}: tarball is {size} bytes, manifest pins {entry.tarball_bytes}; deleted"
        )
    digest = sha256_file(tarball)
    if digest != entry.tarball_sha256:
        tarball.unlink()
        raise FetchError(
            f"{entry.repo}: tarball SHA-256 {digest} does not match the pinned "
            f"{entry.tarball_sha256}; deleted, nothing extracted"
        )


def fetch(entry: Entry, cache: Path, limits: Limits, download: Downloader = http_download) -> Path:
    """Make ``entry`` available under the cache and return its repository root."""
    done = extracted_root(entry, cache)
    if done.is_dir():
        return done
    tarballs = cache / "tarballs"
    tarballs.mkdir(parents=True, exist_ok=True)
    tarball = tarballs / f"{entry.tarball_sha256}.tar.gz"
    if not tarball.is_file():
        part = tarball.with_suffix(".part")
        try:
            download(entry.tarball_url, part, entry.tarball_bytes)
        except BaseException:
            part.unlink(missing_ok=True)
            raise
        part.replace(tarball)
    _verify(entry, tarball)  # also re-checks a cached tarball before every extraction

    tree = cache / "corpora" / entry.tarball_sha256
    staging = tree.with_name(tree.name + ".tmp")
    shutil.rmtree(staging, ignore_errors=True)
    shutil.rmtree(tree, ignore_errors=True)
    try:
        safe_extract(tarball, staging, limits, nested=False)
        tops = sorted(p.name for p in staging.iterdir())
        if len(tops) != 1 or not (staging / tops[0]).is_dir():
            raise FetchError(f"{entry.repo}: tarball does not hold exactly one top directory")
        (staging / MARKER).write_text(tops[0] + "\n", encoding="utf-8")
        staging.replace(tree)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return tree / tops[0]


def fetch_all(
    set_names: tuple[str, ...], cache: Path, limits: Limits, download: Downloader = http_download
) -> dict[str, Any]:
    fetched = {}
    for set_name in set_names:
        for entry in load_manifest(set_name):
            fetched[f"{set_name}/{entry.repo}"] = fetch(entry, cache, limits, download)
    return fetched
