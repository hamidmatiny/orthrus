"""Score the runtime corpora with the runtime detector (ADR-0033 O8).

``--set dev`` scores ``bench/runtime/dev`` with details. ``--set holdout`` scores
``bench/runtime/holdout`` once, totals only: it refuses unless ``ORTHRUS_HOLDOUT_UNSEAL=phase-10``,
refuses a dirty tree and a second scoring, and appends one line to
``bench/results/runtime_holdout_ledger.jsonl`` (ADR-0032 O4, §0.11). Each log is parsed in the
format its first directory names, so format detection is not part of what is scored.
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from bench.labels import BENCH, load_label_file
from bench.scorer.run_holdout import (
    HoldoutError,
    append,
    failed_line,
    git_dirty,
    git_head,
    head_or_unknown,
    ledger_phases,
)
from bench.scorer.runtime_score import SCORER_VERSION, score_runtime
from bench.scorer.score import UNSEAL_ENV
from orthrus.discover.runtime.endpoints import load_matcher
from orthrus.discover.runtime.ingest import LogInput, ingest_one
from orthrus.discover.runtime.k6 import load_rule
from orthrus.discover.runtime.parsers import FORMATS
from orthrus.policy.loader import load_policy
from orthrus.report.canonical_json import canonicalize
from orthrus.resources import default_policy_dir

DETECTOR = "runtime-v1"
HOLDOUT_ID = "phase-10"  # BUILD_PROMPT Phase 10 A5
LEDGER = "runtime_holdout_ledger.jsonl"


def findings_for(
    set_dir: Path, policy_dir: Path | None = None
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    policy = load_policy(policy_dir or default_policy_dir())
    limits, matcher, rule = policy.limits(), load_matcher(policy), load_rule(policy)
    findings: list[dict[str, Any]] = []
    for path in sorted(set_dir.rglob("*.log")):
        rel = path.relative_to(set_dir).as_posix()
        fmt = rel.split("/", 1)[0]
        if fmt not in FORMATS:
            continue
        _, found, _ = ingest_one(LogInput(rel, path, fmt), matcher, rule, limits)
        findings.extend(found)
    return findings, policy.versions()


def build_dev(bench: Path = BENCH) -> dict[str, Any]:
    set_dir = bench / "runtime" / "dev"
    lf = load_label_file(set_dir / "labels.yaml")
    findings, versions = findings_for(set_dir)
    report = score_runtime(lf, findings, totals_only=False)
    return {"detector": DETECTOR, "policy_versions": versions, **report}


def build_holdout(
    environ: Mapping[str, str], *, bench: Path = BENCH, repo: Path | None = None
) -> tuple[dict[str, Any], Path]:
    repo = repo or bench.parent
    ledger = bench / "results" / LEDGER
    if environ.get(UNSEAL_ENV) != HOLDOUT_ID:
        raise HoldoutError(f"refusing: set {UNSEAL_ENV}={HOLDOUT_ID} to score the runtime holdout")
    if HOLDOUT_ID in ledger_phases(ledger):
        raise HoldoutError(f"refusing: {HOLDOUT_ID} is already in {LEDGER}", "already_scored")
    if git_dirty(repo):
        raise HoldoutError("refusing: the working tree has uncommitted changes", "dirty_tree")
    set_dir = bench / "runtime" / "holdout"
    if not (set_dir / "labels.yaml").is_file():
        raise HoldoutError("refusing: the runtime holdout is not in the tree", "missing_labels")
    lf = load_label_file(set_dir / "labels.yaml")
    findings, versions = findings_for(set_dir)
    report = score_runtime(lf, findings, totals_only=True)
    line = {
        "phase": HOLDOUT_ID,
        "outcome": "scored",
        "commit": git_head(repo),
        "detector": DETECTOR,
        "scorer_version": SCORER_VERSION,
        "policy_versions": versions,
        "corpus": report["corpus"],
        "label_file_sha256": report["label_file_sha256"],
        "totals": report["totals"],
        "by_format": report["by_format"],
        "attributes": report["attributes"],
    }
    return line, ledger


def main(
    argv: list[str] | None = None,
    environ: Mapping[str, str] = os.environ,
    *,
    bench: Path = BENCH,
    repo: Path | None = None,
) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--set", dest="corpus_set", choices=("dev", "holdout"), default="dev")
    parser.add_argument("--out", type=Path, help="dev only: write the report here")
    args = parser.parse_args(argv)
    if args.corpus_set == "dev":
        report = build_dev(bench)
        if args.out is not None:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_bytes(canonicalize(report) + b"\n")
        t = report["totals"]
        print(
            f"{DETECTOR} on runtime/dev: positives={t['labels_positive']} tp={t['tp']} "
            f"fp={t['fp']} fn={t['fn']} precision={t['precision']} recall={t['recall']} "
            f"f1={t['f1']} endpoints_rate={report['attributes']['endpoints']['rate']}"
        )
        return 0
    if environ.get(UNSEAL_ENV) != HOLDOUT_ID:
        print(f"bench-runtime-holdout: set {UNSEAL_ENV}={HOLDOUT_ID}", file=sys.stderr)
        return 2
    repo = repo or bench.parent
    ledger = bench / "results" / LEDGER
    try:
        line, ledger = build_holdout(environ, bench=bench, repo=repo)
    except Exception as exc:  # every failure is recorded, by type only (§0.11)
        code = exc.code if isinstance(exc, HoldoutError) else "unexpected"
        exception = exc.exception if isinstance(exc, HoldoutError) else type(exc).__name__
        append(ledger, failed_line(HOLDOUT_ID, head_or_unknown(repo), code, exception))
        message = str(exc) if isinstance(exc, HoldoutError) else f"failed ({exception})"
        print(
            f"bench-runtime-holdout: {message}; failed attempt recorded in {LEDGER}",
            file=sys.stderr,
        )
        return 2
    sys.stdout.write(append(ledger, line).decode("utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
