"""Pin ``tree_sha256`` in the remote-set manifests (ADR-0012 O12).

    uv run python scripts/tree_hashes.py [--set SET] [--check]   (SET: any remote set)
    uv run python scripts/tree_hashes.py --tarball PATH

For every manifest entry, takes the cached tarball (``$ORTHRUS_CACHE/tarballs``) only if it still
matches the entry's pinned ``tarball_sha256`` and ``tarball_bytes``, extracts it with the §0.8
limits into a temporary directory, and writes ``tree_sha256`` into the manifest right after
``tarball_bytes``. An entry that already has a different ``tree_sha256`` is an error: a pin is never
changed silently. ``--check`` writes nothing and exits 1 if any manifest would change.
``--tarball`` prints the tree_sha256 of one archive (the continuity proof).

Never runs a detector, scanner or scorer.
"""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Mapping
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bench.corpora import (
    BENCH,
    REMOTE_SETS,
    Entry,
    FetchError,
    archive_tree_sha256,
    cache_dir,
    present_sets,
    sha256_file,
)
from orthrus.errors import OrthrusError
from orthrus.policy.loader import load_policy
from orthrus.resources import default_policy_dir
from orthrus.safety.limits import BOOTSTRAP, Limits, load_yaml

_REPO = re.compile(r'^  - repo: "([^"]+)"$')
_BYTES = re.compile(r"^    tarball_bytes: \d+$")
_TREE = re.compile(r'^    tree_sha256: "([0-9a-f]{64})"$')


def pinned_tarball(entry: Entry, tarballs: Path) -> Path:
    """The cached tarball for ``entry``, refused unless it matches the pinned bytes and hash."""
    for name in (entry.tarball_sha256, entry.tree_sha256):
        path = tarballs / f"{name}.tar.gz"
        if (
            name
            and path.is_file()
            and path.stat().st_size == entry.tarball_bytes
            and sha256_file(path) == entry.tarball_sha256
        ):
            return path
    raise FetchError(f"{entry.repo}: no cached tarball matches the pinned tarball_sha256")


def insert_tree_hashes(text: str, trees: Mapping[str, str]) -> str:
    """Write ``tree_sha256`` after each entry's ``tarball_bytes`` line; refuse to change a pin."""
    out: list[str] = []
    lines = text.splitlines()
    repo: str | None = None
    in_repos = False
    seen: set[str] = set()
    for i, line in enumerate(lines):
        if line == "repos:":  # render_manifest writes repos last
            in_repos = True
        m = _REPO.match(line) if in_repos else None
        if m:
            repo = m.group(1)
        tm = _TREE.match(line) if in_repos else None
        if tm and repo is not None:
            if repo in trees and tm.group(1) != trees[repo]:
                raise FetchError(
                    f"{repo}: manifest pins tree_sha256 {tm.group(1)}, archive gives "
                    f"{trees[repo]}; a pin is never changed silently"
                )
            continue  # rewritten after tarball_bytes
        out.append(line)
        if in_repos and repo is not None and _BYTES.match(line):
            nxt = lines[i + 1] if i + 1 < len(lines) else ""
            current = _TREE.match(nxt)
            tree = trees.get(repo) or (current.group(1) if current else None)
            if tree is not None:
                out.append(f'    tree_sha256: "{tree}"')
                seen.add(repo)
    missing = sorted(set(trees) - seen)
    if missing:
        raise FetchError(f"no tarball_bytes line for {', '.join(missing)}")
    return "\n".join(out) + "\n"


def _entries(set_name: str) -> list[Entry]:
    doc = load_yaml((BENCH / set_name / "manifest.yaml").read_bytes(), BOOTSTRAP)
    return [
        Entry(
            set_name=set_name,
            repo=str(r["repo"]),
            stratum=str(r["stratum"]),
            commit=str(r["commit"]),
            tarball_url=str(r["tarball_url"]),
            tarball_sha256=str(r["tarball_sha256"]),
            tarball_bytes=int(r["tarball_bytes"]),
            tree_sha256=str(r.get("tree_sha256", "")),
        )
        for r in doc["repos"]
    ]


def pin_set(set_name: str, tarballs: Path, limits: Limits, *, write: bool) -> bool:
    """Return True when the manifest text changes (or would change)."""
    trees = {
        e.repo: archive_tree_sha256(pinned_tarball(e, tarballs), limits) for e in _entries(set_name)
    }
    path = BENCH / set_name / "manifest.yaml"
    old = path.read_text(encoding="utf-8")
    new = insert_tree_hashes(old, trees)
    if write and new != old:
        path.write_text(new, encoding="utf-8")
    return new != old


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--set", dest="sets", action="append", choices=REMOTE_SETS)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--tarball", type=Path)
    args = parser.parse_args(argv)
    try:
        limits = load_policy(default_policy_dir()).limits()
        if args.tarball is not None:
            print(archive_tree_sha256(args.tarball, limits))
            return 0
        tarballs = cache_dir() / "tarballs"
        changed = [
            s
            for s in tuple(args.sets or present_sets())
            if pin_set(s, tarballs, limits, write=not args.check)
        ]
    except OrthrusError as exc:
        print(f"tree_hashes: {exc}", file=sys.stderr)
        return 2
    verb = "would change" if args.check else "changed"
    print(f"tree_hashes: {verb}: {', '.join(changed) or 'none'}")
    return 1 if args.check and changed else 0


if __name__ == "__main__":
    raise SystemExit(main())
