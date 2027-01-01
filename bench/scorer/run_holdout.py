"""P4-A5: `make bench-holdout`, the sealed holdout scoring (ADR-0012 O9, ADR-0007 O9/O10).

Scans every OSS-holdout and clean repository and the synthetic holdout with static discovery
v1 (``continue_on_limit``, ADR-0011), scores them with totals-only semantics and appends exactly
one line of totals to ``bench/results/holdout_ledger.jsonl``. It prints that line and nothing
else. No per-file, per-label or per-repository result is written, logged or printed (§0.11).

Refusals, all checked before any scan: no ``ORTHRUS_HOLDOUT_UNSEAL=phase-<n>``; a ledger line
for that phase already; uncommitted changes; a manifest repository without labels; a labelled
tree that is not fetched and verified.

Failed attempts (ADR-0022): once a valid phase id is set, every failure appends a line with the
phase, the commit, ``"outcome": "failed"`` and an error code from a closed set, and no totals.
A failed line is not a scoring, so a retry is possible once the line is committed.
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
# ADR-0040: a phase, or one named scoring within it (phase-13-recall).
PHASE_RE = re.compile(r"phase-[0-9]+(?:-[a-z]+)?")
STRATA_KEYS = ("by_language", "by_framework", "by_kind")


ERROR_CODES = frozenset(
    {
        "already_scored",
        "dirty_tree",
        "missing_labels",
        "not_fetched",
        "missing_synthetic",
        "scoring_failed",
        "unexpected",
    }
)


class HoldoutError(Exception):
    """A refusal or failure. Its message never names a corpus file. ``code`` is the ledger's
    error code (ADR-0022); ``exception`` is a scoring failure's exception type name."""

    def __init__(self, message: str, code: str = "unexpected", exception: str | None = None):
        super().__init__(message)
        assert code in ERROR_CODES, code
        self.code = code
        self.exception = exception


@dataclass(frozen=True)
class Corpus:
    labels: LabelFile
    stratum: str


def git_head(repo: Path) -> str:
    return git(repo, "rev-parse", "HEAD").strip()


def head_or_unknown(repo: Path) -> str:
    try:
        return git_head(repo) or "unknown"
    except Exception:  # a failed-attempt line must still be written
        return "unknown"


def git_dirty(repo: Path) -> bool:
    return bool(git(repo, "status", "--porcelain").strip())


def phase_id(environ: Mapping[str, str]) -> str:
    phase = environ.get(UNSEAL_ENV, "")
    if not PHASE_RE.fullmatch(phase):
        raise HoldoutError(
            f"refusing: set {UNSEAL_ENV}=phase-<n> or phase-<n>-<name> to score the holdouts"
            f" (got {phase!r})"
        )
    return phase


def ledger_phases(ledger: Path) -> set[str]:
    if not ledger.exists():
        return set()
    """Phases already scored. A failed-attempt line (ADR-0022) is not a scoring."""
    out = set()
    for line in ledger.read_text(encoding="utf-8").splitlines():
        if line.strip():
            doc = json.loads(line)
            if doc.get("outcome", "scored") == "scored":
                out.add(str(doc["phase"]))
    return out


def _tree_ready(lf: LabelFile) -> bool:
    # extracted_root() points at <cache>/corpora/<sha>/<top>; the marker sits one level up.
    return lf.root.is_dir() and (lf.root.parent / MARKER).is_file()


def remote_corpora(bench: Path, set_name: str) -> list[Corpus]:
    """Every manifest repository of a remote set, labelled and fetched, in manifest order."""
    out = []
    for entry in sorted(load_manifest(set_name, bench), key=lambda e: e.repo):
        path = bench / set_name / entry.dirname / "labels.yaml"
        if not path.is_file():
            raise HoldoutError(
                f"refusing: {set_name} repository {entry.repo} has no labels file",
                "missing_labels",
            )
        lf = load_label_file(path)
        if not _tree_ready(lf):
            raise HoldoutError(
                f"refusing: {set_name} repository {entry.repo} is not fetched "
                "(run make fetch-corpora)",
                "not_fetched",
            )
        out.append(Corpus(lf, entry.stratum))
    return out


def synthetic_corpus(bench: Path) -> Corpus:
    lf = load_label_file(bench / "synthetic_holdout" / "labels.yaml")
    if not lf.root.is_dir():
        raise HoldoutError("refusing: the synthetic holdout corpus is missing", "missing_synthetic")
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
            name = type(exc).__name__
            raise HoldoutError(
                f"{set_name}: scoring failed ({name})", "scoring_failed", name
            ) from None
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
        raise HoldoutError(
            f"refusing: {phase} is already in the ledger; a phase is scored once",
            "already_scored",
        )
    if git_dirty(repo):
        raise HoldoutError("refusing: the working tree has uncommitted changes", "dirty_tree")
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
        "outcome": "scored",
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


def failed_line(phase: str, commit: str, code: str, exception: str | None) -> dict[str, Any]:
    """A failed attempt (ADR-0022): phase, commit and error type only, never totals."""
    line: dict[str, Any] = {"phase": phase, "commit": commit, "outcome": "failed", "error": code}
    if exception is not None:
        line["exception"] = exception
    return line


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
        print("run_holdout: takes no arguments", file=sys.stderr)
        return 2
    try:
        phase = phase_id(environ)
    except HoldoutError as exc:  # not unsealed: nothing to record (ADR-0022)
        print(f"bench-holdout: {exc}", file=sys.stderr)
        return 2
    repo = repo or bench.parent
    ledger = bench / "results" / "holdout_ledger.jsonl"
    try:
        line, ledger = build(
            environ, bench=bench, repo=repo, ledger=ledger, policy_dir=policy_dir, scanner=scanner
        )
    except Exception as exc:  # every failure is recorded, by type only (§0.11)
        if isinstance(exc, HoldoutError):
            code, exception, message = exc.code, exc.exception, str(exc)
        else:
            code, exception = "unexpected", type(exc).__name__
            message = f"failed ({exception})"
        append(ledger, failed_line(phase, head_or_unknown(repo), code, exception))
        print(
            f"bench-holdout: {message}; failed attempt recorded in {ledger.name}, "
            "commit it before retrying",
            file=sys.stderr,
        )
        return 2
    sys.stdout.write(append(ledger, line).decode("utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
