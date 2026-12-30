"""The record of scoring runs on dev-2 and dev3 during the recall round (ADR-0040 O5).

Every ``bench.scorer.run_dev.build`` on dev-2 or dev3 appends one line to
``<bench>/results/dev_scoring_runs.jsonl``: a sequence number, the corpus (dev2 or dev3), the
git commit and whether the working tree had other changes, the detector and the totals. When the
tree has changes, the line also holds ``diff_sha256``, the SHA-256 of the bytes of
``git diff HEAD --binary`` followed by every untracked file git does not ignore (sorted paths and
their bytes; the log itself excluded), so the run is tied to exact code. That covers new files
under ``src/``, ``bench/``, ``scripts/`` and ``policy/``. The lines are never rewritten.

Runs of the test suite on the repository's own bench are not recorded: tests may not change
``bench/results/`` (the results guard). The only such test compares a fresh run with the committed
ledger and prints nothing else.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from collections.abc import Mapping
from pathlib import Path
from typing import Any

COUNTED_SETS = ("dev2", "dev3")
LOG_NAME = "dev_scoring_runs.jsonl"
TOTALS = ("labels_positive", "tp", "fp", "fn")
REPO_BENCH = Path(__file__).resolve().parent


def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=False
    )
    return proc.stdout.strip() if proc.returncode == 0 else ""


def _diff_sha256(repo: Path, exclude: str) -> str:
    """SHA-256 of ``git diff HEAD --binary``, then of every untracked file that git does not
    ignore, in sorted path order, each as its path and its bytes (the log itself excluded)."""
    diff = subprocess.run(
        ["git", "-C", str(repo), "diff", "HEAD", "--binary", "--", ".", exclude],
        capture_output=True,
        check=True,
    ).stdout
    others = ["ls-files", "--others", "--exclude-standard", "-z", "--", ".", exclude]
    listed = subprocess.run(
        ["git", "-C", str(repo), *others],
        capture_output=True,
        check=True,
    ).stdout
    h = hashlib.sha256(diff)
    for name in sorted(x for x in listed.split(b"\0") if x):
        data = (repo / name.decode("utf-8")).read_bytes()
        h.update(b"\0untracked\0" + name + b"\0" + str(len(data)).encode() + b"\0" + data)
    return h.hexdigest()


def record(bench: Path, report: Mapping[str, Any]) -> dict[str, Any] | None:
    """Append the run's line for a counted set and return it; other sets are not recorded."""
    corpus_set = str(report["corpus_set"])
    if corpus_set not in COUNTED_SETS:
        return None
    if "PYTEST_CURRENT_TEST" in os.environ and bench.resolve() == REPO_BENCH:
        return None
    log = bench / "results" / LOG_NAME
    log.parent.mkdir(parents=True, exist_ok=True)
    lines = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    repo = bench.parent
    exclude = f":(exclude){log.relative_to(repo).as_posix()}"
    line = {
        "run": len([x for x in lines if x.strip()]) + 1,
        "corpus": corpus_set,
        "commit": _git(repo, "rev-parse", "HEAD"),
        "dirty": bool(_git(repo, "status", "--porcelain", "--", ".", exclude)),
        "detector": report["detector"],
        "totals": {k: report["micro"][k] for k in TOTALS},
    }
    if line["dirty"]:
        line["diff_sha256"] = _diff_sha256(repo, exclude)
    with log.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(line, sort_keys=True, separators=(",", ":")) + "\n")
    return line


def counts(bench: Path) -> dict[str, int]:
    """How many runs each counted set has had."""
    log = bench / "results" / LOG_NAME
    out = dict.fromkeys(COUNTED_SETS, 0)
    if log.exists():
        for x in log.read_text(encoding="utf-8").splitlines():
            if x.strip():
                out[json.loads(x)["corpus"]] += 1
    return out
