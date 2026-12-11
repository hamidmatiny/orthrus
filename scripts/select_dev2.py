"""Select dev-2, the real-code dev set (ADR-0013).

    uv run python scripts/select_dev2.py [--offline]

Draws from the committed OSS-holdout candidate pool (read-only, pinned by SHA-256), excluding
every OSS-holdout and clean repository, the clean reserves, swapped-out clean repositories and
every repository whose owner owns one of those (ADR-0013 O3). The cheap and expensive passes are
the holdout's (ADR-0012 O3, O4, O10); the expensive checks and pins are fetched at the dev-2
selection date and cached in ``bench/dev2/checks.json``, so ``--offline`` repeats the draw from
committed files. Writes ``bench/dev2/manifest.yaml``.

This script never runs ORTHRUS detectors, scanners or scorers (ADR-0013 O6).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections.abc import Iterable, Mapping
from datetime import date, timedelta
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import select_holdout as sel

REPO_ROOT = sel.REPO_ROOT
BENCH = REPO_ROOT / "bench"
DEV2 = BENCH / "dev2"
POOL = BENCH / "oss_holdout" / "candidates.json"
POOL_SHA256 = "79156355fd66cf301b31ed0a7b7cd1bd2ba17751e8c1f1611a03a5f7fafe1aee"
SELECTION_DATE = "2026-12-11"
PUSHED = (date.fromisoformat(SELECTION_DATE) - timedelta(days=sel.ACTIVE_DAYS)).isoformat()
# ADR-0013 O4: walk order and quotas, weighted to the strata weakest in the phase-4 ledger.
STRATA = ("python", "jvm_dotnet", "go", "ts_js", "config_only")
QUOTAS = {"python": 5, "jvm_dotnet": 5, "go": 4, "ts_js": 4, "config_only": 2}
HOLDOUT_SETS = ("oss_holdout", "clean")


def excluded(manifests: Iterable[Mapping[str, Any]]) -> tuple[frozenset[str], frozenset[str]]:
    """ADR-0013 O3: (repositories, lower-cased owners) of every holdout and clean set.

    Covers drawn repositories, reserves and the removed side of every swap.
    """
    repos: set[str] = set()
    for m in manifests:
        repos.update(str(e["repo"]) for e in m.get("repos", []))
        for spare in (m.get("reserves") or {}).values():
            repos.update(str(r) for r in spare)
        repos.update(str(s["removed"]) for s in m.get("swaps", []))
    return frozenset(repos), frozenset(r.split("/")[0].lower() for r in repos)


def dev2_reason(
    meta: Mapping[str, Any], repos: frozenset[str], owners: frozenset[str]
) -> str | None:
    """The holdout's cheap pass, then disjointness from every holdout set."""
    reason = sel.cheap_reason(meta)
    if reason is not None:
        return reason
    if str(meta["repo"]) in repos:
        return "in a holdout set"
    if str(meta["owner"]).lower() in owners:
        return "owner has a repo in a holdout set"
    return None


def pools_for(
    cands: Mapping[str, Mapping[str, Any]], repos: frozenset[str], owners: frozenset[str]
) -> tuple[dict[str, list[str]], dict[str, int]]:
    pools: dict[str, list[str]] = {s: [] for s in STRATA}
    rejects: dict[str, int] = {}
    for full, meta in cands.items():
        reason = dev2_reason(meta, repos, owners)
        if reason:
            rejects[reason] = rejects.get(reason, 0) + 1
            continue
        for stratum in meta["hits"]:
            pools[stratum].append(full)
    return pools, dict(sorted(rejects.items()))


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(offline: bool) -> str:
    from orthrus.safety.limits import BOOTSTRAP, load_yaml

    if _sha256(POOL) != POOL_SHA256:
        raise sel.SelectionError(f"{POOL} changed since ADR-0013 fixed it; refusing to draw")
    cands: dict[str, dict[str, Any]] = json.loads(POOL.read_text(encoding="utf-8"))["candidates"]
    manifests = [
        load_yaml((BENCH / s / "manifest.yaml").read_bytes(), BOOTSTRAP) for s in HOLDOUT_SETS
    ]
    repos, owners = excluded(manifests)
    seed_sha, seed = sel.seed_from(DEV2 / "seed.txt", sel._is_ancestor)
    pools, cheap_rejects = pools_for(cands, repos, owners)

    cache_path = DEV2 / "checks.json"
    cache: dict[str, dict[str, Any]] = (
        json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.is_file() else {}
    )

    def check(full: str) -> str | None:
        entry = cache.setdefault(full, {})
        if "checks" not in entry:
            if offline:
                raise sel.SelectionError(f"--offline: no cached checks for {full}")
            entry["checks"] = sel.fetch_checks(cands[full])
            sel._write_json(cache_path, cache)
        reason = sel.expensive_reason(entry["checks"], PUSHED)
        if reason is None:
            if "pin" not in entry:
                if offline:
                    raise sel.SelectionError(f"--offline: no cached pin for {full}")
                entry["pin"] = sel.fetch_pin(cands[full], entry["checks"]["head_commit"])
                sel._write_json(cache_path, cache)
            pin = entry["pin"]
            if pin["tarball_too_big"]:
                reason = "tarball over max_total_bytes"
            elif pin["licence_at_commit"] not in sel.LICENCES:
                reason = "licence at commit"
        return reason

    owner_of = {full: str(meta["owner"]) for full, meta in cands.items()}
    result = sel.draw(pools, owner_of, seed, QUOTAS, 0, check, STRATA)
    entries = []
    for stratum in STRATA:
        for full in result.selected[stratum]:
            c, p = cache[full]["checks"], cache[full]["pin"]
            entries.append(
                {
                    "repo": full,
                    "stratum": stratum,
                    "commit": c["head_commit"],
                    "licence": p["licence_at_commit"],
                    "stars": cands[full]["stars"],
                    "files": c["files"],
                    "tarball_url": p["tarball_url"],
                    "tarball_sha256": p["tarball_sha256"],
                    "tarball_bytes": p["tarball_bytes"],
                }
            )
    header: dict[str, Any] = {
        "set": "dev2",
        "role": "dev: may guide fixes; disjoint from every holdout set (ADR-0013)",
        "selection_date": SELECTION_DATE,
        "seed_commit": seed_sha,
        "pool": "bench/oss_holdout/candidates.json",
        "pool_sha256": POOL_SHA256,
        "max_files": sel.MAX_FILES,
        "excluded_repos": len(repos),
        "excluded_owners": len(owners),
        "cheap_rejections": cheap_rejects,
        "strata": {
            s: {
                "quota": QUOTAS[s],
                "eligible": result.eligible[s],
                "walked": result.walked[s],
                "drawn": len(result.selected[s]),
                "shortfall": max(0, QUOTAS[s] - len(result.selected[s])),
            }
            for s in STRATA
        },
        "rejections_in_walk": {
            s: ", ".join(f"{k}={v}" for k, v in result.rejected[s].items()) or "none"
            for s in STRATA
        },
    }
    entries = sel.carry_tree_hashes(entries, sel._previous_manifest(DEV2 / "manifest.yaml"))
    text = sel.render_manifest(header, entries).replace(
        "scripts/select_holdout.py (ADR-0012)", "scripts/select_dev2.py (ADR-0013)"
    )
    (DEV2 / "manifest.yaml").write_text(text, encoding="utf-8")
    return text


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args(argv)
    try:
        sys.stdout.write(run(args.offline))
    except sel.SelectionError as exc:
        print(f"select_dev2: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
