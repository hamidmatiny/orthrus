"""Fetch the pinned OSS holdout, clean and dev-2 corpora into the cache (P4-A2, ADR-0012 O8).

    uv run python scripts/fetch_corpus.py [--set SET]   (SET: any remote set, fresh included)

Downloads each manifest tarball, extracts it under the policy/limits.yaml limits into
$ORTHRUS_CACHE (default ~/.cache/orthrus), and verifies the extracted tree against the pinned
``tree_sha256`` (ADR-0012 O12), refusing and deleting it on any mismatch.
Never runs a detector, scanner or scorer.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bench.corpora import REMOTE_SETS, cache_dir, fetch_all, present_sets
from orthrus.errors import OrthrusError
from orthrus.policy.loader import load_policy
from orthrus.resources import default_policy_dir


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--set", dest="sets", action="append", choices=REMOTE_SETS)
    args = parser.parse_args(argv)
    sets = tuple(args.sets or present_sets())
    try:
        limits = load_policy(default_policy_dir()).limits()
        fetched = fetch_all(sets, cache_dir(), limits)
    except OrthrusError as exc:
        print(f"fetch_corpus: {exc}", file=sys.stderr)
        return 2
    print(f"fetch_corpus: {len(fetched)} corpora verified and extracted ({', '.join(sets)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
