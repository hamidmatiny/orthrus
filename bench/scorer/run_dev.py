"""P3-A5: scan each dev stratum with static discovery v1 and score it; write dev_v1.json.

Dev only (ADR-0010 O7): refuses any holdout corpus. Each ``bench/dev/<stratum>`` is scanned as
its own root. Output is canonical JSON, byte-identical across runs. Scans run with
``continue_on_limit`` and every report carries ``files_skipped_limit`` (ADR-0011).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from bench.labels import BENCH, load_label_file
from bench.scorer.score import HOLDOUT_CORPORA, micro, parse_findings, score, sha256_of
from orthrus.discover.static.finding import StaticFinding
from orthrus.discover.static.scan import scan
from orthrus.policy.loader import PolicySet, load_policy
from orthrus.report.canonical_json import canonicalize
from orthrus.resources import default_policy_dir

DEFAULT_OUT = BENCH / "results" / "dev_v1.json"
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


def build(bench: Path = BENCH, policy_dir: Path | None = None) -> dict[str, Any]:
    policy = load_policy(policy_dir or default_policy_dir())
    reports = []
    for path in sorted((bench / "dev").glob("*/labels.yaml")):
        lf = load_label_file(path)
        if lf.corpus in HOLDOUT_CORPORA or not lf.corpus.startswith("dev/"):
            raise SystemExit(f"run_dev: refusing non-dev corpus {lf.corpus}")
        doc = findings_doc(lf.root, policy)
        reports.append(
            score(
                lf,
                parse_findings(doc),
                findings_sha256=sha256_of(doc),
                files_skipped_limit=doc["files_skipped_limit"],
            )
        )
    return {
        "corpus_set": "dev",
        "detector": "static-v1",
        "files_skipped_limit": sum(r["files_skipped_limit"] for r in reports),
        "policy_versions": policy.versions(),
        "micro": micro(reports),
        "reports": reports,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    report = build()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(canonicalize(report) + b"\n")
    m = report["micro"]
    print(
        f"static-v1 on dev: corpora={len(report['reports'])} positives={m['labels_positive']} "
        f"tp={m['tp']} fp={m['fp']} fn={m['fn']} precision={m['precision']} "
        f"recall={m['recall']} f1={m['f1']} limit_skipped={report['files_skipped_limit']}",
        file=sys.stdout,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
