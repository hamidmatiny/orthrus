"""`make bench-author-holdout`: the author holdout's two scorings (ADR-0026 O2).

Scans every author-holdout repository with the dev detector (``continue_on_limit``), scores it
totals-only and appends exactly one line to ``bench/results/author_holdout_ledger.jsonl``. The
set has no positive labels, so the line reports **false alarms only**: the number of findings
(every finding on it is a false positive, ADR-0002 D5), how many repositories have at least one,
and the label counts. No per-file, per-label or per-repository result is written or printed.

Refusals, all checked before any scan, as for the OSS holdout (ADR-0012 O9, ADR-0022):
``ORTHRUS_HOLDOUT_UNSEAL`` must be ``author-baseline`` or ``phase-13``; that id must not be in
the ledger; the tree must be clean; every manifest repository must be labelled and fetched.
Once a valid id is set, every failure appends a failed-attempt line with no totals.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from bench.labels import BENCH
from bench.scorer.run_dev import findings_doc
from bench.scorer.run_holdout import (
    DETECTOR,
    HoldoutError,
    Scanner,
    append,
    failed_line,
    git_dirty,
    git_head,
    head_or_unknown,
    ledger_phases,
    remote_corpora,
    score_set,
)
from bench.scorer.score import SCORER_VERSION, UNSEAL_ENV, micro
from orthrus.policy.loader import PolicySet, load_policy
from orthrus.resources import default_policy_dir

SET = "author_holdout"
LEDGER = "author_holdout_ledger.jsonl"
IDS = ("author-baseline", "phase-13")  # ADR-0026 O2: scored twice in total


def scoring_id(environ: Mapping[str, str]) -> str:
    value = environ.get(UNSEAL_ENV, "")
    if value not in IDS:
        raise HoldoutError(
            f"refusing: set {UNSEAL_ENV} to one of {', '.join(IDS)} to score the author "
            f"holdout (got {value!r})"
        )
    return value


def false_alarms(reports: list[dict[str, Any]]) -> dict[str, Any]:
    """Totals only: findings on a set without positives are all false alarms (ADR-0002 D5)."""
    total = micro(reports)
    return {
        "corpus": SET,
        "corpora": len(reports),
        "files_skipped_limit": sum(r["files_skipped_limit"] for r in reports),
        "labels_positive": total["labels_positive"],
        "labels_negative": total["labels_negative"],
        "findings": total["tp"] + total["fp"],
        "false_alarms": total["fp"],
        "repos_with_findings": sum(1 for r in reports if r["totals"]["tp"] + r["totals"]["fp"]),
    }


def build(
    environ: Mapping[str, str],
    *,
    bench: Path = BENCH,
    repo: Path | None = None,
    policy_dir: Path | None = None,
    scanner: Scanner | None = None,
) -> tuple[dict[str, Any], Path]:
    repo = repo or bench.parent
    ledger = bench / "results" / LEDGER
    sid = scoring_id(environ)
    if sid in ledger_phases(ledger):
        raise HoldoutError(
            f"refusing: {sid} is already in the ledger; each scoring happens once",
            "already_scored",
        )
    if git_dirty(repo):
        raise HoldoutError("refusing: the working tree has uncommitted changes", "dirty_tree")
    commit = git_head(repo)
    corpora = remote_corpora(bench, SET)
    policy = load_policy(policy_dir or default_policy_dir())

    def scan_doc(root: Path, pol: PolicySet) -> dict[str, Any]:
        return findings_doc(root, pol)

    reports = score_set(SET, corpora, policy, scanner or scan_doc)
    entry = false_alarms(reports)
    line = {
        "phase": sid,
        "outcome": "scored",
        "commit": commit,
        "detector": DETECTOR,
        "scorer_version": SCORER_VERSION,
        "policy_versions": policy.versions(),
        "continue_on_limit": True,
        "files_skipped_limit": entry["files_skipped_limit"],
        "sets": [entry],
    }
    return line, ledger


def main(
    argv: list[str] | None = None,
    environ: Mapping[str, str] = os.environ,
    *,
    bench: Path = BENCH,
    repo: Path | None = None,
    policy_dir: Path | None = None,
    scanner: Scanner | None = None,
) -> int:
    if argv:
        print("run_author_holdout: takes no arguments", file=sys.stderr)
        return 2
    try:
        sid = scoring_id(environ)
    except HoldoutError as exc:  # not unsealed: nothing to record (ADR-0022)
        print(f"bench-author-holdout: {exc}", file=sys.stderr)
        return 2
    repo = repo or bench.parent
    ledger = bench / "results" / LEDGER
    try:
        line, ledger = build(
            environ, bench=bench, repo=repo, policy_dir=policy_dir, scanner=scanner
        )
    except Exception as exc:  # every failure is recorded, by type only (§0.11)
        if isinstance(exc, HoldoutError):
            code, exception, message = exc.code, exc.exception, str(exc)
        else:
            code, exception = "unexpected", type(exc).__name__
            message = f"failed ({exception})"
        append(ledger, failed_line(sid, head_or_unknown(repo), code, exception))
        print(
            f"bench-author-holdout: {message}; failed attempt recorded in {ledger.name}, "
            "commit it before retrying",
            file=sys.stderr,
        )
        return 2
    sys.stdout.write(append(ledger, line).decode("utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
