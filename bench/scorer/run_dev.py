"""Score the dev sets with the current static detectors (P3-A5, ADR-0013, ADR-0014).

Dev only (ADR-0010 O7): refuses any holdout corpus. ``--set dev`` scans each
``bench/dev/<stratum>`` as its own root. ``--set dev2`` scans each fetched dev-2 repository
(ADR-0013) and groups its reports by the manifest stratum. Output is canonical JSON,
byte-identical across runs. Scans run with ``continue_on_limit`` and every report carries
``files_skipped_limit`` (ADR-0011).

Before any scan, every labelled corpus directory of the set must be committed: a corpus inside a
git work tree with uncommitted or untracked changes is refused, naming the files (ADR-0040 O5,
operator 2026-12-30). So no detector runs on files or labels that are not yet committed.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from bench import scoring_runs
from bench.corpora import MARKER, load_manifest
from bench.labels import BENCH, LabelFile, load_label_file
from bench.scorer.score import (
    HOLDOUT_CORPORA,
    Counter,
    _counter_of,
    micro,
    parse_findings,
    pooled_attributes,
    score,
    sha256_of,
)
from orthrus.discover.static.finding import StaticFinding
from orthrus.discover.static.scan import scan
from orthrus.policy.loader import PolicySet, load_policy
from orthrus.report.canonical_json import canonicalize
from orthrus.resources import default_policy_dir

DETECTOR = "static-v2"  # ADR-0014 O6: static-v1 until the first Phase 5 fix (ADR-0015)
DEV_SETS = ("dev", "dev2", "author_dev", "dev3")  # author_dev: ADR-0026 O2; dev3: ADR-0039
REMOTE_DEV_SETS = ("dev2", "author_dev", "dev3")
# The labels schema's model_provider enum; anything else is reported as unassessable, not wrong.
PROVIDERS = frozenset(
    {
        "openai",
        "anthropic",
        "google",
        "aws",
        "azure",
        "mistral",
        "xai",
        "groq",
        "openrouter",
        "ollama",
        "alibaba",  # ADR-0050
        "deepseek",
        "moonshot",
        "zhipu",
        "minimax",
        "baidu",
        "unknown",
    }
)


def to_bench_finding(f: StaticFinding, index: int) -> dict[str, Any]:
    attrs: dict[str, Any] = {
        "tools": sorted({t.name for t in f.tools}),
        "credential_refs": sorted({c.ref for c in f.credentials}),
    }
    if f.framework:
        attrs["framework"] = f.framework
    if f.provider in PROVIDERS:
        attrs["model_provider"] = f.provider
    if f.enabled is not None:
        attrs["enabled"] = f.enabled
    return {
        "id": f"f{index:04d}",
        "file": f.file,
        "line_start": f.line_start,
        "line_end": f.line_end,
        "kind": f.kind,
        "attributes": attrs,
    }


def findings_doc(root: Path, policy: PolicySet) -> dict[str, Any]:
    result = scan(root, policy, continue_on_limit=True)
    return {
        "files_skipped_limit": result.limit_skipped,
        "findings": [to_bench_finding(f, i) for i, f in enumerate(result.findings, 1)],
    }


def _score_one(lf: LabelFile, policy: PolicySet, listing: bool = False) -> dict[str, Any]:
    doc = findings_doc(lf.root, policy)
    rep = score(
        lf,
        parse_findings(doc),
        findings_sha256=sha256_of(doc),
        files_skipped_limit=doc["files_skipped_limit"],
    )
    if listing:  # ADR-0040 O5 (2026-12-31): every finding, for a logged inspection
        rep["findings"] = doc["findings"]
    return rep


GIT_SAFE_ENV = {  # ADR-0051 H1: no system or global config, no prompts
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_TERMINAL_PROMPT": "0",
}
GIT_SAFE_OPTS = ("-c", "core.fsmonitor=false", "-c", f"core.hooksPath={os.devnull}")


def uncommitted(repo: Path, paths: Sequence[Path]) -> list[str]:
    """Files under ``paths`` that git reports as changed or untracked, sorted. Git runs only from
    ``repo``, never inside a corpus tree: a path outside ``repo`` (a fetched corpus, pinned by its
    tree SHA-256) is not checked, and a ``repo`` outside any git work tree has none (ADR-0051)."""
    top = repo.resolve()
    rels = []
    for path in paths:
        try:
            rels.append(path.resolve().relative_to(top).as_posix() or ".")
        except ValueError:
            continue  # outside the bench's repository: git never runs there
    if not rels:
        return []
    proc = subprocess.run(
        [
            *("git", *GIT_SAFE_OPTS, "-C", str(top)),
            *("status", "--porcelain", "--untracked-files=all"),
            *("--", *sorted(set(rels))),
        ],
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, **GIT_SAFE_ENV},
    )
    if proc.returncode != 0:
        return []
    return sorted({line[3:] for line in proc.stdout.splitlines() if line.strip()})


def require_committed(bench: Path, files: Sequence[tuple[LabelFile, str]]) -> None:
    """Refuse to score a set whose labelled corpora are not committed (ADR-0040 O5)."""
    paths = [p for lf, _ in files for p in (lf.path.parent, lf.root) if p.is_dir()]
    dirty = uncommitted(bench.parent, paths)
    if dirty:
        raise SystemExit(
            "run_dev: refusing: labelled corpora have uncommitted or untracked changes: "
            + ", ".join(dirty)
        )


def _dev_files(bench: Path) -> list[tuple[LabelFile, str]]:
    out = []
    for path in sorted((bench / "dev").glob("*/labels.yaml")):
        lf = load_label_file(path)
        if lf.corpus in HOLDOUT_CORPORA or not lf.corpus.startswith("dev/"):
            raise SystemExit(f"run_dev: refusing non-dev corpus {lf.corpus}")
        out.append((lf, lf.corpus.removeprefix("dev/")))
    return out


def _remote_files(bench: Path, set_name: str = "dev2") -> list[tuple[LabelFile, str]]:
    """Every manifest repository of a remote dev set, labelled and fetched, sorted by repository
    (dev-2: ADR-0013; author-dev: ADR-0026 O2)."""
    out = []
    for entry in sorted(load_manifest(set_name, bench), key=lambda e: e.repo):
        path = bench / set_name / entry.dirname / "labels.yaml"
        if not path.is_file():
            raise SystemExit(f"run_dev: {set_name} repository {entry.repo} has no labels file")
        lf = load_label_file(path)
        if lf.corpus != set_name:
            raise SystemExit(f"run_dev: refusing non-dev corpus {lf.corpus}")
        if not (lf.root.is_dir() and (lf.root.parent / MARKER).is_file()):
            raise SystemExit(f"run_dev: {set_name} repository {entry.repo} is not fetched")
        out.append((lf, entry.stratum))
    return out


def by_stratum(reports: Sequence[dict[str, Any]], strata: Sequence[str]) -> dict[str, Any]:
    """Report totals summed per stratum, never merged: dev strata are reported whole (ADR-0014)."""
    pooled: dict[str, Counter] = {}
    for rep, name in zip(reports, strata, strict=True):
        pooled.setdefault(name, Counter()).add(_counter_of(rep["totals"]))
    return {name: pooled[name].to_dict() for name in sorted(pooled)}


def build(
    bench: Path = BENCH,
    policy_dir: Path | None = None,
    corpus_set: str = "dev",
    listing: bool = False,
) -> dict[str, Any]:
    """Score a dev set. ``listing`` also keeps every finding of every corpus, for diagnosis and
    before/after lists; such a run is recorded like any other (ADR-0040 O5, 2026-12-31)."""
    if corpus_set not in DEV_SETS:
        raise SystemExit(f"run_dev: refusing non-dev set {corpus_set}")
    policy = load_policy(policy_dir or default_policy_dir())
    files = _dev_files(bench) if corpus_set == "dev" else _remote_files(bench, corpus_set)
    require_committed(bench, files)  # ADR-0040 O5: no detector on uncommitted corpora
    reports = [_score_one(lf, policy, listing) for lf, _ in files]
    if corpus_set in REMOTE_DEV_SETS:  # ADR-0014 O7: a dev set may name its repositories
        for rep, (lf, _) in zip(reports, files, strict=True):
            rep["repo"] = lf.path.parent.name.replace("__", "/", 1)
    out: dict[str, Any] = {
        "corpus_set": corpus_set,
        "detector": DETECTOR,
        "files_skipped_limit": sum(r["files_skipped_limit"] for r in reports),
        "policy_versions": policy.versions(),
        "micro": micro(reports),
        "reports": reports,
    }
    if corpus_set in REMOTE_DEV_SETS:
        out["by_stratum"] = by_stratum(reports, [s for _, s in files])
    line = scoring_runs.record(bench, out)  # ADR-0040 O5: every dev-2 and dev3 run is counted
    if listing and line is not None:
        out["scoring_run"] = line["run"]
    return out


RATED = ("model_provider", "tools")  # ADR-0021: the attributes F07 reports


def attribute_rates(report: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """Exact-match rates of the RATED attributes over a set's true positives (ADR-0002 D5)."""
    pooled = pooled_attributes(report["reports"])
    return {name: {k: pooled[name][k] for k in ("assessed", "matched", "rate")} for name in RATED}


def attributes_line(corpus_set: str, rates: Mapping[str, Mapping[str, Any]]) -> str:
    cells = [f"{n}={r['matched']}/{r['assessed']} ({r['rate'] or '-'})" for n, r in rates.items()]
    return f"attributes on {corpus_set}: " + " ".join(cells)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--set", dest="corpus_set", choices=DEV_SETS, default="dev")
    parser.add_argument("--out", type=Path, help="write the report here (default: print only)")
    parser.add_argument(
        "--attributes", action="store_true", help="print the attribute-rate line only (ADR-0021)"
    )
    parser.add_argument(
        "--list",
        dest="listing",
        type=Path,
        help="write the report with every finding of every corpus here; the only inspection "
        "path for dev-2 and dev3, recorded in the scoring-run log (ADR-0040 O5)",
    )
    args = parser.parse_args(argv)
    report = build(BENCH, corpus_set=args.corpus_set, listing=args.listing is not None)
    for dest in (args.out, args.listing):
        if dest is not None:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(canonicalize(report) + b"\n")
    if args.attributes:
        print(attributes_line(args.corpus_set, attribute_rates(report)), file=sys.stdout)
        return 0
    m = report["micro"]
    print(
        f"{report['detector']} on {args.corpus_set}: corpora={len(report['reports'])} "
        f"positives={m['labels_positive']} "
        f"tp={m['tp']} fp={m['fp']} fn={m['fn']} precision={m['precision']} "
        f"recall={m['recall']} f1={m['f1']} limit_skipped={report['files_skipped_limit']}",
        file=sys.stdout,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
