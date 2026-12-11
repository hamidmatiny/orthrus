"""P4-A5: `make bench-holdout`, the sealed holdout scoring (ADR-0012 O9, ADR-0007 O9/O10).

Scans every OSS-holdout and clean repository and the synthetic holdout with static discovery
v1 (``continue_on_limit``, ADR-0011), scores them with totals-only semantics and appends exactly
one line of totals to ``bench/results/holdout_ledger.jsonl``. It prints that line and nothing
else. No per-file, per-label or per-repository result is written, logged or printed (§0.11).

Refusals, all checked before any scan: no ``ORTHRUS_HOLDOUT_UNSEAL=phase-<n>``; a ledger line
for that phase already; uncommitted changes; a manifest repository without labels; a labelled
tree that is not fetched and verified.
"""

from __future__ import annotations

import json
import os
import re
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from bench.corpora import MARKER, load_manifest
from bench.history import git
from bench.labels import BENCH, LabelFile, load_label_file
from bench.scorer import run_dev
from bench.scorer.run_dev import findings_doc
from bench.scorer.score import (
    SCORER_VERSION,
    UNSEAL_ENV,
    ScoreError,
    micro,
    parse_findings,
    per_repo_average,
    pooled_attributes,
    pooled_by,
    pooled_strata,
    score,
    sha256_of,
)
from orthrus.errors import OrthrusError
from orthrus.policy.loader import PolicySet, load_policy
from orthrus.report.canonical_json import canonicalize
from orthrus.resources import default_policy_dir

DETECTOR = run_dev.DETECTOR  # ADR-0014 O6: the detector the dev sets are scored with
PHASE_RE = re.compile(r"phase-[0-9]+")
STRATA_KEYS = ("by_language", "by_framework", "by_kind")


class HoldoutError(Exception):
    """A refusal or failure. Its message never names a corpus file."""


@dataclass(frozen=True)
class Corpus:
    labels: LabelFile
    stratum: str


def git_head(repo: Path) -> str:
    return git(repo, "rev-parse", "HEAD").strip()


def git_dirty(repo: Path) -> bool:
    return bool(git(repo, "status", "--porcelain").strip())


def phase_id(environ: Mapping[str, str]) -> str:
    phase = environ.get(UNSEAL_ENV, "")
    if not PHASE_RE.fullmatch(phase):
        raise HoldoutError(
            f"refusing: set {UNSEAL_ENV}=phase-<n> to score the holdouts (got {phase!r})"
        )
    return phase


def ledger_phases(ledger: Path) -> set[str]:
    if not ledger.exists():
        return set()
    return {
        str(json.loads(line)["phase"])
        for line in ledger.read_text(encoding="utf-8").splitlines()
        if line.strip()
    }


def _tree_ready(lf: LabelFile) -> bool:
    # extracted_root() points at <cache>/corpora/<sha>/<top>; the marker sits one level up.
    return lf.root.is_dir() and (lf.root.parent / MARKER).is_file()


def remote_corpora(bench: Path, set_name: str) -> list[Corpus]:
    """Every manifest repository of a remote set, labelled and fetched, in manifest order."""
    out = []
    for entry in sorted(load_manifest(set_name, bench), key=lambda e: e.repo):
        path = bench / set_name / entry.dirname / "labels.yaml"
        if not path.is_file():
            raise HoldoutError(f"refusing: {set_name} repository {entry.repo} has no labels file")
        lf = load_label_file(path)
        if not _tree_ready(lf):
            raise HoldoutError(
                f"refusing: {set_name} repository {entry.repo} is not fetched "
                "(run make fetch-corpora)"
            )
        out.append(Corpus(lf, entry.stratum))
    return out


def synthetic_corpus(bench: Path) -> Corpus:
    lf = load_label_file(bench / "synthetic_holdout" / "labels.yaml")
    if not lf.root.is_dir():
        raise HoldoutError("refusing: the synthetic holdout corpus is missing")
    return Corpus(lf, "synthetic")


Scanner = Callable[[Path, PolicySet], dict[str, Any]]


def score_set(
    set_name: str, corpora: Sequence[Corpus], policy: PolicySet, scanner: Scanner
) -> list[dict[str, Any]]:
    """Totals-only reports, strata unmerged, held in memory only."""
    reports = []
    for c in corpora:
        try:
            doc = scanner(c.labels.root, policy)
            reports.append(
                score(
                    c.labels,
                    parse_findings(doc),
                    findings_sha256=sha256_of(doc),
                    files_skipped_limit=doc["files_skipped_limit"],
                    totals_only=True,
                    merge_strata=False,
                )
            )
        except (OrthrusError, ScoreError, OSError, KeyError, ValueError) as exc:
            # The type only: an exception message may name a corpus file (§0.11).
            raise HoldoutError(f"{set_name}: scoring failed ({type(exc).__name__})") from None
    return reports


def set_totals(
    corpus: str, corpora: Sequence[Corpus], reports: Sequence[dict[str, Any]]
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "corpus": corpus,
        "corpora": len(reports),
        "files_skipped_limit": sum(r["files_skipped_limit"] for r in reports),
        "micro": micro(reports),
        "attributes": pooled_attributes(reports),
        "by_stratum": pooled_by(reports, {i: c.stratum for i, c in enumerate(corpora)}),
    }
    for key in STRATA_KEYS:
        out[key] = pooled_strata(reports, key)
    return out


def build(
    environ: Mapping[str, str],
    *,
    bench: Path = BENCH,
    repo: Path | None = None,
    ledger: Path | None = None,
    policy_dir: Path | None = None,
    scanner: Scanner | None = None,
) -> tuple[dict[str, Any], Path]:
    """Check every refusal, score, and return the ledger line and the ledger path."""
    repo = repo or bench.parent
    ledger = ledger or bench / "results" / "holdout_ledger.jsonl"
    phase = phase_id(environ)
    if phase in ledger_phases(ledger):
        raise HoldoutError(f"refusing: {phase} is already in the ledger; a phase is scored once")
    if git_dirty(repo):
        raise HoldoutError("refusing: the working tree has uncommitted changes")
    commit = git_head(repo)

    oss = remote_corpora(bench, "oss_holdout")
    clean = remote_corpora(bench, "clean")
    synthetic = synthetic_corpus(bench)

    policy = load_policy(policy_dir or default_policy_dir())

    def scan_doc(root: Path, pol: PolicySet) -> dict[str, Any]:
        return findings_doc(root, pol)

    run = scanner or scan_doc
    oss_reports = score_set("oss_holdout", oss, policy, run)
    clean_reports = score_set("clean", clean, policy, run)
    syn_reports = score_set("synthetic_holdout", [synthetic], policy, run)

    oss_entry = set_totals("oss_holdout", oss, oss_reports)
    oss_entry["per_repo_average"] = per_repo_average(oss_reports)
    clean_micro = micro(clean_reports)
    clean_entry = {
        "corpus": "clean",
        "corpora": len(clean_reports),
        "files_skipped_limit": sum(r["files_skipped_limit"] for r in clean_reports),
        "findings": clean_micro["fp"],
        "labels_negative": clean_micro["labels_negative"],
    }
    syn_entry = set_totals("synthetic_holdout", [synthetic], syn_reports)
    line = {
        "phase": phase,
        "commit": commit,
        "detector": DETECTOR,
        "scorer_version": SCORER_VERSION,
        "policy_versions": policy.versions(),
        "continue_on_limit": True,
        "files_skipped_limit": sum(
            e["files_skipped_limit"] for e in (oss_entry, clean_entry, syn_entry)
        ),
        "sets": [oss_entry, clean_entry, syn_entry],
    }
    return line, ledger


def append(ledger: Path, line: Mapping[str, Any]) -> bytes:
    data = canonicalize(line) + b"\n"
    ledger.parent.mkdir(parents=True, exist_ok=True)
    with ledger.open("ab") as fh:
        fh.write(data)
    return data


def main(argv: list[str] | None = None, environ: Mapping[str, str] = os.environ) -> int:
    if argv:
        print("run_holdout: takes no arguments", file=sys.stderr)
        return 2
    try:
        line, ledger = build(environ)
    except HoldoutError as exc:
        print(f"bench-holdout: {exc}", file=sys.stderr)
        return 2
    sys.stdout.write(append(ledger, line).decode("utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
