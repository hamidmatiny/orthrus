#!/usr/bin/env python3
"""Regenerate every number in README.md from real runs (BUILD_PROMPT §0.4, ADR-0004 O6).

Runs the test suite with coverage and the mutation harness, counts supported surfaces from
policy/surfaces/*.yaml, reads the holdout ledger, and rewrites only the text between
``<!-- metrics:start -->`` and ``<!-- metrics:end -->`` in README.md.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET  # parsing our own pytest junit output
from pathlib import Path

from ruamel.yaml import YAML

REPO = Path(__file__).resolve().parents[1]
README = REPO / "README.md"
START, END = "<!-- metrics:start -->", "<!-- metrics:end -->"


def run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, cwd=REPO, capture_output=True, text=True, check=False)


def tests_and_coverage() -> tuple[int, int, int]:
    with tempfile.TemporaryDirectory() as tmp:
        xml, cov = Path(tmp) / "junit.xml", Path(tmp) / "coverage.json"
        proc = run(
            [
                sys.executable,
                "-m",
                "pytest",
                "-q",
                "-p",
                "no:cacheprovider",
                "--cov",
                f"--cov-report=json:{cov}",
                f"--junitxml={xml}",
            ]
        )
        root = ET.parse(xml).getroot()  # noqa: S314 - written by pytest in this run
        suite = root if root.tag == "testsuite" else root.find("testsuite")
        assert suite is not None
        total = int(suite.get("tests", "0"))
        bad = sum(int(suite.get(k, "0")) for k in ("failures", "errors"))
        skipped = int(suite.get("skipped", "0"))
        if proc.returncode != 0:
            print(proc.stdout[-3000:], file=sys.stderr)
            raise SystemExit("test suite failed; refusing to publish metrics")
        percent = round(json.loads(cov.read_text())["totals"]["percent_covered"])
        return total - bad - skipped, total, percent


def mutations() -> str:
    proc = run([sys.executable, "scripts/mutation.py"])
    last = proc.stdout.strip().splitlines()[-1] if proc.stdout.strip() else ""
    m = re.fullmatch(r"mutations: (\d+)/(\d+) caught", last)
    if not m:
        raise SystemExit(f"unexpected mutation output: {last!r}")
    return f"{m.group(1)} / {m.group(2)}"


def surfaces() -> int:
    yaml = YAML(typ="safe", pure=True)
    files = sorted((REPO / "policy" / "surfaces").glob("*.yaml"))
    return sum(len(yaml.load(f.read_text("utf-8")).get("entries", [])) for f in files)


def holdout_lines() -> int:
    ledger = REPO / "bench" / "results" / "holdout_ledger.jsonl"
    return len(ledger.read_text("utf-8").splitlines()) if ledger.exists() else 0


def block() -> str:
    passed, total, cov = tests_and_coverage()
    rows = [
        ("Tests passing", f"{passed} / {total}", "`make test`"),
        ("Line and branch coverage of `src/orthrus`", f"{cov}%", "`make cov`"),
        ("Named mutations caught", mutations(), "`make mutation`"),
        ("Supported discovery surfaces (policy entries)", str(surfaces()), "`policy/surfaces/`"),
        (
            "Holdout ledger entries (totals only)",
            str(holdout_lines()),
            "`bench/results/holdout_ledger.jsonl`",
        ),
    ]
    lines = ["| Metric | Value | Source |", "|---|---|---|"]
    lines += [f"| {a} | {b} | {c} |" for a, b, c in rows]
    lines += ["", "No benchmark or accuracy results exist yet: there are no detectors."]
    return "\n".join(lines)


def main() -> int:
    text = README.read_text(encoding="utf-8")
    if text.count(START) != 1 or text.count(END) != 1:
        raise SystemExit("README must contain exactly one metrics block")
    head, rest = text.split(START, 1)
    _, tail = rest.split(END, 1)
    new = f"{head}{START}\n{block()}\n{END}{tail}"
    if new != text:
        README.write_text(new, encoding="utf-8")
        print("README metrics updated")
    else:
        print("README metrics unchanged")
    # CHANGELOG numbers come from the metrics committed at each tag (scripts/changelog.py).
    proc = run([sys.executable, "scripts/changelog.py", "fill"])
    print(proc.stdout.strip() or proc.stderr.strip())
    return proc.returncode


if __name__ == "__main__":
    raise SystemExit(main())
