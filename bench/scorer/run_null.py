"""P2-A6: score the null detector on the dev set only and write bench/results/dev_null.json.

Never touches a holdout (ADR-0007 O12). Output is canonical JSON, byte-identical across runs.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from bench.labels import BENCH, load_label_file
from bench.scorer.null_detector import detect
from bench.scorer.score import HOLDOUT_CORPORA, micro, parse_findings, score, sha256_of
from orthrus.report.canonical_json import canonicalize

DEFAULT_OUT = BENCH / "results" / "dev_null.json"


def build(bench: Path = BENCH) -> dict[str, Any]:
    reports = []
    for path in sorted((bench / "dev").glob("*/labels.yaml")):
        lf = load_label_file(path)
        if lf.corpus in HOLDOUT_CORPORA or not lf.corpus.startswith("dev/"):
            raise SystemExit(f"run_null: refusing non-dev corpus {lf.corpus}")
        doc = detect(lf.root)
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
        "detector": "null",
        "files_skipped_limit": sum(r["files_skipped_limit"] for r in reports),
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
        f"null detector on dev: corpora={len(report['reports'])} positives={m['labels_positive']} "
        f"tp={m['tp']} fp={m['fp']} fn={m['fn']} recall={m['recall']}",
        file=sys.stdout,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
