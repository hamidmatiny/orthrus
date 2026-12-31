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
from decimal import Decimal
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML

REPO = Path(__file__).resolve().parents[1]
README = REPO / "README.md"
START, END = "<!-- metrics:start -->", "<!-- metrics:end -->"
SURFACES_START, SURFACES_END = "<!-- surfaces:start -->", "<!-- surfaces:end -->"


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


def _surface_files(root: Path = REPO) -> list[tuple[str, list[dict[str, Any]]]]:
    yaml = YAML(typ="safe", pure=True)
    files = sorted((root / "policy" / "surfaces").glob("*.yaml"))
    return [(f.stem, yaml.load(f.read_text("utf-8")).get("entries", [])) for f in files]


def surfaces() -> int:
    return sum(len(entries) for _, entries in _surface_files())


# ADR-0036 O8: what each surfaces file covers. A new file without a line here stops `make metrics`.
SURFACE_LABELS = {
    "agent_clis": "Agent CLIs launched in scripts (ADR-0016)",
    "ci": "CI steps that run an agent (ADR-0017)",
    "frameworks": "Agent framework constructors (ADR-0010, ADR-0018, ADR-0019)",
    "iac": "Managed cloud agents in Terraform (ADR-0010)",
    "k8s": "Kubernetes workloads linked to agent code (ADR-0010)",
    "mcp_clients": "MCP client configuration files (ADR-0020)",
    "mcp_references": "MCP configs named by a CLI flag or plugin manifest (ADR-0046)",
    "raw_sdks": "Tool loops written on raw model SDKs (ADR-0015)",
    "scope": "Scope rules: skipped paths, credential names, provider inference (ADR-0010)",
}


def surfaces_block(root: Path = REPO) -> str:
    """The supported-surfaces table, generated from policy/surfaces/*.yaml."""
    lines = [
        "| Surface | Policy file | Entries | Frameworks and clients | Languages |",
        "|---|---|---|---|---|",
    ]
    for stem, entries in _surface_files(root):
        if stem not in SURFACE_LABELS:
            raise SystemExit(f"policy/surfaces/{stem}.yaml has no line in SURFACE_LABELS")
        frameworks = sorted({str(e["framework"]) for e in entries if "framework" in e})
        languages = sorted({str(e["language"]) for e in entries if "language" in e})
        lines.append(
            f"| {SURFACE_LABELS[stem]} | `policy/surfaces/{stem}.yaml` | {len(entries)} | "
            f"{', '.join(frameworks) or '—'} | {', '.join(languages) or '—'} |"
        )
    return "\n".join(lines)


def _bar(base: Decimal) -> Decimal:
    """ADR-0003: min(2R, R + (1 - R) / 2)."""
    return min(2 * base, base + (1 - base) / 2)


def gate_row(entries: list[dict[str, Any]]) -> list[tuple[str, str, str]]:
    """A preview of the ADR-0003 holdout recall and precision conditions (with A1) at the latest
    ledger line. The release decision, with every other condition, is made at Phase 13."""
    if len(entries) < 2:
        return []
    base, last = entries[0], entries[-1]

    def oss(entry: dict[str, Any]) -> dict[str, Any]:
        return dict(next(s for s in entry["sets"] if s["corpus"] == "oss_holdout"))

    b, latest = oss(base), oss(last)
    parts, ok = [], True
    for name, key in (("micro", "micro"), ("per-repository", "per_repo_average")):
        bar = _bar(Decimal(b[key]["recall"]))
        got = Decimal(latest[key]["recall"])
        ok &= got >= bar
        parts.append(f"{name} recall {got} (bar {bar:.4f}, {'pass' if got >= bar else 'fail'})")
    floor = Decimal("0.80")
    for name, key in (("micro", "micro"), ("per-repository", "per_repo_average")):
        got = Decimal(latest[key]["precision"])
        ok &= got >= floor
        parts.append(
            f"{name} precision {got} (floor {floor}, {'pass' if got >= floor else 'fail'})"
        )
    verdict = "pass" if ok else "fail"
    return [
        (
            f"Release gate holdout conditions (ADR-0003 with A1; preview at {last['phase']}, "
            "decided at Phase 13)",
            f"{verdict}: {'; '.join(parts)}",
            LEDGER_SOURCE,
        )
    ]


LEDGER = REPO / "bench" / "results" / "holdout_ledger.jsonl"
LEDGER_SOURCE = "`bench/results/holdout_ledger.jsonl`"


def ledger_entries(ledger: Path = LEDGER) -> list[dict[str, Any]]:
    if not ledger.exists():
        return []
    lines = [json.loads(line) for line in ledger.read_text("utf-8").splitlines() if line.strip()]
    return [x for x in lines if x.get("outcome", "scored") == "scored"]  # ADR-0022


def _prf(totals: dict[str, Any]) -> str:
    return f"{totals['precision']} / {totals['recall']} / {totals['f1']}"


def holdout_rows(entries: list[dict[str, Any]]) -> list[tuple[str, str, str]]:
    """Totals from the sealed baseline (first ledger line) and, once there is one, the latest."""
    picked = [("sealed baseline", entries[0])] if entries else []
    if len(entries) > 1:
        picked.append(("latest", entries[-1]))
    rows: list[tuple[str, str, str]] = []
    for name, entry in picked:
        sets = {s["corpus"]: s for s in entry["sets"]}
        tag = f"{name}, {entry['phase']} at `{entry['commit'][:7]}`"
        oss, synthetic = sets["oss_holdout"], sets["synthetic_holdout"]
        rows += [
            (f"OSS holdout micro P / R / F1 ({tag})", _prf(oss["micro"]), LEDGER_SOURCE),
            (
                f"OSS holdout per-repository average P / R / F1 ({tag})",
                _prf(oss["per_repo_average"]),
                LEDGER_SOURCE,
            ),
            (f"Clean-corpus findings ({tag})", str(sets["clean"]["findings"]), LEDGER_SOURCE),
            (f"Synthetic holdout P / R / F1 ({tag})", _prf(synthetic["micro"]), LEDGER_SOURCE),
        ]
    return rows


# ADR-0026: the author sets. Author-dev is a dev set (it guided F09); the author holdout has no
# positive labels, so it reports false alarms only.
AUTHOR_START = REPO / "bench" / "results" / "author_dev_v1.json"
DELTAS = REPO / "bench" / "results" / "dev_deltas.jsonl"
AUTHOR_LEDGER = REPO / "bench" / "results" / "author_holdout_ledger.jsonl"


def _found(counts: dict[str, Any]) -> str:
    return f"{counts['tp']} / {counts['labels_positive']} found, {counts['fp']} false positives"


def author_rows(
    start: Path = AUTHOR_START, deltas: Path = DELTAS, ledger: Path = AUTHOR_LEDGER
) -> list[tuple[str, str, str]]:
    rows: list[tuple[str, str, str]] = []
    if start.exists():
        micro = json.loads(start.read_text("utf-8"))["micro"]
        rows.append(
            ("Author-dev positives (dev set, frozen start before F09)", _found(micro),
             "`bench/results/author_dev_v1.json`")
        )  # fmt: skip
    lines = (
        [json.loads(x) for x in deltas.read_text("utf-8").splitlines() if x.strip()]
        if deltas.exists()
        else []
    )
    carrying = [x for x in lines if "author_dev" in x["strata"]]
    if carrying:
        last = carrying[-1]
        rows.append(
            (f"Author-dev positives (dev set, after {last['fix']})",
             _found(last["strata"]["author_dev"]["all"]["after"]),
             "`bench/results/dev_deltas.jsonl`")
        )  # fmt: skip
    scored = ledger_entries(ledger)
    for entry in scored:
        s = next(x for x in entry["sets"] if x["corpus"] == "author_holdout")
        rows.append(
            (f"Author holdout false alarms ({entry['phase']} at `{entry['commit'][:7]}`)",
             f"{s['false_alarms']} of {s['findings']} findings, "
             f"{s['repos_with_findings']} of {s['corpora']} repositories",
             "`bench/results/author_holdout_ledger.jsonl`")
        )  # fmt: skip
    return rows


# ADR-0032 O4: the runtime holdout. Quoted only with its caveat and as counts: never a bare F1.
RUNTIME_LEDGER = REPO / "bench" / "results" / "runtime_holdout_ledger.jsonl"
RUNTIME_CAVEAT = "simple synthetic cases, labels by an independent AI"
RUNTIME_NOTE = (
    "The runtime holdout measures detection on simple synthetic cases written by an independent "
    "AI labeller, not on realistic traffic (ADR-0032)."
)


def runtime_rows(ledger: Path = RUNTIME_LEDGER) -> list[tuple[str, str, str]]:
    rows: list[tuple[str, str, str]] = []
    for entry in ledger_entries(ledger):
        t = entry["totals"]
        rows.append(
            (f"Runtime holdout positives found ({RUNTIME_CAVEAT}; {entry['phase']} at "
             f"`{entry['commit'][:7]}`)",
             f"{t['tp']} of {t['labels_positive']} found, {t['fp']} false positives",
             "`bench/results/runtime_holdout_ledger.jsonl`")
        )  # fmt: skip
    return rows


def holdout_note(entries: list[dict[str, Any]]) -> str:
    if not entries:
        return "No holdout has been scored yet."
    return "Holdout figures are totals only; per-file holdout results are never published."


def block() -> str:
    passed, total, cov = tests_and_coverage()
    entries = ledger_entries()
    runtime = runtime_rows()
    rows = [
        ("Tests passing", f"{passed} / {total}", "`make test`"),
        ("Line and branch coverage of `src/orthrus`", f"{cov}%", "`make cov`"),
        ("Named mutations caught", mutations(), "`make mutation`"),
        ("Supported discovery surfaces (policy entries)", str(surfaces()), "`policy/surfaces/`"),
        (
            "Holdout ledger entries (totals only)",
            str(len(entries)),
            LEDGER_SOURCE,
        ),
        *holdout_rows(entries),
        *gate_row(entries),
        *author_rows(),
        *runtime,
    ]
    lines = ["| Metric | Value | Source |", "|---|---|---|"]
    lines += [f"| {a} | {b} | {c} |" for a, b, c in rows]
    lines += ["", holdout_note(entries)]
    if runtime:
        lines += ["", RUNTIME_NOTE]
    return "\n".join(lines)


def replace_block(text: str, start: str, end: str, body: str) -> str:
    head, rest = text.split(start, 1)
    _, tail = rest.split(end, 1)
    return f"{head}{start}\n{body}\n{end}{tail}"


def main() -> int:
    text = README.read_text(encoding="utf-8")
    if text.count(START) != 1 or text.count(END) != 1:
        raise SystemExit("README must contain exactly one metrics block")
    if text.count(SURFACES_START) != 1 or text.count(SURFACES_END) != 1:
        raise SystemExit("README must contain exactly one surfaces block")
    head, rest = text.split(START, 1)
    _, tail = rest.split(END, 1)
    new = f"{head}{START}\n{block()}\n{END}{tail}"
    new = replace_block(new, SURFACES_START, SURFACES_END, surfaces_block())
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
