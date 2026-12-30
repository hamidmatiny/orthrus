"""Per-fix deltas on the dev sets (§0.11, BUILD_PROMPT §8.4, ADR-0013 O8, ADR-0014).

Every fix commit appends one line to ``bench/results/dev_deltas.jsonl``: the fix id, and for each
stratum of ``bench/dev``, of dev-2 and of the two pooled together, the counts before and after the
fix and the change in precision, recall and F1. "Before" is the previous line's "after", or the
committed starting points ``dev_v1.json`` and ``dev2_v1.json`` for the first line.

A fix that costs any stratum more than 0.02 F1, in any group, is refused: no line is appended and
the command exits non-zero (ADR-0013 O8). Dev sets only; this module never reads a holdout. All
arithmetic is Fraction; metrics are 4-dp strings.

From F09 on (ADR-0026 O5) a line also carries an ``author_dev`` group, one row per author-dev
stratum plus ``all``, chained from the frozen ``author_dev_v1.json`` on the first line that has it.
The pooled rows stay dev plus dev-2 (ADR-0014 O3), so they compare along the whole ledger.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Mapping, Sequence
from fractions import Fraction
from pathlib import Path
from typing import Any

from bench.corpora import load_manifest
from bench.labels import BENCH
from bench.scorer import run_dev
from bench.scorer.score import Counter, _counter_of, fmt, prf
from orthrus.report.canonical_json import canonicalize

RESULTS = BENCH / "results"
LEDGER = RESULTS / "dev_deltas.jsonl"
START = {"dev": RESULTS / "dev_v1.json", "dev2": RESULTS / "dev2_v1.json"}
MAX_F1_LOSS = Fraction(2, 100)
FIX_RE = re.compile(r"F[0-9]{2}[a-z]?")  # ADR-0027: a fix in steps is F09a, F09b, ...
RELABEL_RE = re.compile(r"R[0-9]{2}")  # ADR-0014 O7: a label correction, not a fix
# ADR-0042 A2: the one fix the operator accepted over the 0.02 rule, after seeing it refused.
# A one-off, not a rule: no other fix id may be appended over a refusal.
OVERRIDES = {"F10b": {"adr": "ADR-0042 A2", "decided": "2026-12-30", "by": "operator"}}
COUNTS = ("labels_positive", "tp", "fp", "fn")
# ADR-0014 O3: each dev stratum and each dev-2 stratum pooled into one group per language family.
POOL = {
    "dev": {
        "python": "python",
        "ts_js": "ts_js",
        "go": "go",
        "java": "jvm_dotnet",
        "csharp": "jvm_dotnet",
        "ci": "config_only",
        "mcp_config": "config_only",
        "k8s": "config_only",
        "iac": "config_only",
    },
    "dev2": {
        "python": "python",
        "ts_js": "ts_js",
        "go": "go",
        "jvm_dotnet": "jvm_dotnet",
        "config_only": "config_only",
    },
}
GROUPS = ("dev", "dev2", "pooled")
AUTHOR = "author_dev"  # ADR-0026 O5: present from the line where it first appears
AUTHOR_START = RESULTS / "author_dev_v1.json"
DEV3 = "dev3"  # ADR-0040 O3: likewise, from its frozen starting point
DEV3_START = RESULTS / "dev3_v1.json"
LATE_GROUPS = {AUTHOR: AUTHOR_START, DEV3: DEV3_START}


class DeltaError(Exception):
    pass


Counts = dict[str, dict[str, dict[str, int]]]  # group -> stratum -> count name -> value
REPOS = "dev2_repos"  # ADR-0014 O7: per-repository dev-2 counts, kept beside the strata


def _counts(c: Counter) -> dict[str, int]:
    return {k: getattr(c, k) for k in COUNTS}


def repo_counts(
    dev2: Mapping[str, Any], repos: list[str] | None = None
) -> dict[str, dict[str, int]]:
    """Per-repository dev-2 counts. Reports name their repository; the frozen static-v1 file
    predates that, and its reports follow the manifest's repository order (``repos``)."""
    names = [str(r["repo"]) if "repo" in r else "" for r in dev2["reports"]]
    if not all(names):
        if repos is None or len(repos) != len(names):
            raise DeltaError("dev-2 reports do not name their repositories")
        names = repos
    return {
        n: _counts(_counter_of(r["totals"]))
        for n, r in sorted(zip(names, dev2["reports"], strict=True))
    }


def strata_counts(dev: Mapping[str, Any], dev2: Mapping[str, Any]) -> Counts:
    """Per-stratum counts for both sets, the pooled groups and an ``all`` row in each group."""
    sets: dict[str, dict[str, Counter]] = {"dev": {}, "dev2": {}}
    for rep in dev["reports"]:
        sets["dev"][str(rep["corpus"]).removeprefix("dev/")] = _counter_of(rep["totals"])
    for name, totals in dev2["by_stratum"].items():
        sets["dev2"][name] = _counter_of(totals)
    out: Counts = {g: {} for g in GROUPS}
    pooled: dict[str, Counter] = {}
    for group in ("dev", "dev2"):
        whole = Counter()
        for name, c in sets[group].items():
            if name not in POOL[group]:
                raise DeltaError(f"{group}: stratum {name} has no pooled group (ADR-0014 O3)")
            out[group][name] = _counts(c)
            whole.add(c)
            pooled.setdefault(POOL[group][name], Counter()).add(c)
        out[group]["all"] = _counts(whole)
    both = Counter()
    for name, c in pooled.items():
        out["pooled"][name] = _counts(c)
        both.add(c)
    out["pooled"]["all"] = _counts(both)
    return {g: {s: out[g][s] for s in sorted(out[g])} for g in GROUPS}


def author_counts(report: Mapping[str, Any]) -> dict[str, dict[str, int]]:
    """The author-dev group: one row per stratum and an ``all`` row (ADR-0026 O5)."""
    rows = {name: _counts(_counter_of(totals)) for name, totals in report["by_stratum"].items()}
    rows["all"] = _counts(_counter_of(report["micro"]))
    return {name: rows[name] for name in sorted(rows)}


def groups_of(counts: Mapping[str, Any]) -> tuple[str, ...]:
    return GROUPS + tuple(g for g in LATE_GROUPS if g in counts)


def _metrics(c: Mapping[str, int]) -> tuple[Fraction | None, Fraction | None, Fraction | None]:
    return prf(c["tp"], c["fp"], c["fn"])


def _diff(a: Fraction | None, b: Fraction | None) -> Fraction | None:
    """after - before; a metric that is undefined on either side has no delta."""
    return None if a is None or b is None else b - a


def _signed(value: Fraction | None) -> str | None:
    text = fmt(value)
    return text if text is None or text.startswith("-") else "+" + text


def delta_rows(before: Counts, after: Counts) -> dict[str, Any]:
    rows: dict[str, Any] = {}
    for group in groups_of(after):
        if group not in before or set(before[group]) != set(after[group]):
            raise DeltaError(f"{group}: strata changed between before and after")
        rows[group] = {}
        for name in sorted(after[group]):
            b, a = _metrics(before[group][name]), _metrics(after[group][name])
            row: dict[str, Any] = {
                "before": before[group][name],
                "after": after[group][name],
                "dP": _signed(_diff(b[0], a[0])),
                "dR": _signed(_diff(b[1], a[1])),
                "dF1": _signed(_diff(b[2], a[2])),
                "P": fmt(a[0]),
                "R": fmt(a[1]),
                "F1": fmt(a[2]),
            }
            if group == "dev" and name != "all":
                row["corpus"] = f"dev/{name}"
            elif group == "dev2" or group in LATE_GROUPS:
                row["corpus"] = group
            rows[group][name] = row
    return rows


def per_repo_average(repos: Mapping[str, Mapping[str, int]]) -> dict[str, Fraction | None]:
    """ADR-0003 A1 style: P, R and F1 per repository, then the plain mean. Recall and F1 over
    repositories with a positive label; precision over repositories with a finding."""
    ps, rs, fs = [], [], []
    for c in repos.values():
        p, r, f1 = _metrics(c)
        if p is not None:
            ps.append(p)
        if r is not None and f1 is not None:  # R is None exactly when no label is positive
            rs.append(r)
            fs.append(f1)

    def mean(xs: list[Fraction]) -> Fraction | None:
        return sum(xs, Fraction(0)) / len(xs) if xs else None

    return {"P": mean(ps), "R": mean(rs), "F1": mean(fs)}


def per_repo_row(before: Mapping[str, Any], after: Mapping[str, Any]) -> dict[str, Any]:
    b, a = per_repo_average(before), per_repo_average(after)
    return {
        "P": fmt(a["P"]),
        "R": fmt(a["R"]),
        "F1": fmt(a["F1"]),
        "dP": _signed(_diff(b["P"], a["P"])),
        "dR": _signed(_diff(b["R"], a["R"])),
        "dF1": _signed(_diff(b["F1"], a["F1"])),
    }


def violations(before: Counts, after: Counts) -> list[str]:
    """Every stratum, in any group, whose F1 fell by more than 0.02 (ADR-0013 O8)."""
    out = []
    for group in groups_of(after):
        for name in sorted(after[group]):
            d = _diff(_metrics(before[group][name])[2], _metrics(after[group][name])[2])
            if d is not None and d < -MAX_F1_LOSS:
                out.append(f"{group}/{name}: dF1 {_signed(d)}")
    return out


def helps_only_dev2(before: Counts, after: Counts) -> bool:
    """True when the fix changes nothing on ``bench/dev`` and improves dev-2 F1 (ADR-0014 O5)."""
    d2 = _diff(_metrics(before["dev2"]["all"])[2], _metrics(after["dev2"]["all"])[2])
    return before["dev"] == after["dev"] and d2 is not None and d2 > 0


def read_ledger(path: Path | None = None) -> list[dict[str, Any]]:
    path = path or LEDGER
    if not path.exists():
        return []
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def _load(path: Path) -> dict[str, Any]:
    doc: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return doc


def manifest_repos(bench: Path = BENCH) -> list[str]:
    return sorted(e.repo for e in load_manifest("dev2", bench))


def starting_counts(results: Path = RESULTS, bench: Path = BENCH) -> Counts:
    dev2 = _load(results / "dev2_v1.json")
    counts = strata_counts(_load(results / "dev_v1.json"), dev2)
    counts[REPOS] = repo_counts(dev2, manifest_repos(bench))
    return counts


def after_of(line: Mapping[str, Any]) -> Counts:
    out: Counts = {
        g: {name: dict(row["after"]) for name, row in line["strata"][g].items()}
        for g in groups_of(line["strata"])
    }
    out[REPOS] = {name: dict(c) for name, c in line[REPOS].items()}
    return out


def before_of(line: Mapping[str, Any], previous: Counts) -> Counts:
    """The line's own "before" strata; per-repository counts carry over from ``previous``."""
    out: Counts = {
        g: {name: dict(row["before"]) for name, row in line["strata"][g].items()}
        for g in groups_of(line["strata"])
    }
    out[REPOS] = previous[REPOS]
    return out


def with_author_start(
    counts: Counts, results: Path = RESULTS, groups: Sequence[str] = tuple(LATE_GROUPS)
) -> Counts:
    """Add the frozen starting point of each late group in ``groups`` (author-dev, dev3) that no
    earlier line carries."""
    for group in groups:
        start = results / LATE_GROUPS[group].name
        if group not in counts and start.exists():
            counts[group] = author_counts(_load(start))
    return counts


def previous_counts(ledger: list[dict[str, Any]], results: Path = RESULTS) -> Counts:
    counts = after_of(ledger[-1]) if ledger else starting_counts(results)
    return with_author_start(counts, results)


def current_state(bench: Path = BENCH) -> tuple[Counts, str, dict[str, Any]]:
    """Counts, detector and the ADR-0021 attribute rates of both dev sets, from fresh runs."""
    dev = run_dev.build(bench, corpus_set="dev")
    dev2 = run_dev.build(bench, corpus_set="dev2")
    counts = strata_counts(dev, dev2)
    counts[REPOS] = repo_counts(dev2)
    for group in LATE_GROUPS:
        if (bench / group / "manifest.yaml").exists():
            counts[group] = author_counts(run_dev.build(bench, corpus_set=group))
    rates = {"dev": run_dev.attribute_rates(dev), "dev2": run_dev.attribute_rates(dev2)}
    return counts, str(dev["detector"]), rates


def current_counts(bench: Path = BENCH) -> tuple[Counts, str]:
    counts, detector, _ = current_state(bench)
    return counts, detector


def make_line(
    fix: str,
    title: str,
    before: Counts,
    after: Counts,
    detector: str,
    rates: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    relabel = bool(RELABEL_RE.fullmatch(fix))
    if not FIX_RE.fullmatch(fix) and not relabel:
        raise DeltaError(
            f"fix id must look like F01 or F01a (a fix) or R01 (a relabel), got {fix!r}"
        )
    line: dict[str, Any] = {
        "fix": fix,
        "title": title,
        "detector": detector,
        "relabel": relabel,
        "max_f1_loss": fmt(MAX_F1_LOSS),
        "helps_only_dev2": helps_only_dev2(before, after),
        "strata": delta_rows(before, after),
        "dev2_per_repo_average": per_repo_row(before[REPOS], after[REPOS]),
        REPOS: after[REPOS],
    }
    if rates is not None:  # ADR-0021: attribute rates after the fix (lines from F07 on)
        line["attribute_rates"] = dict(rates)
    return line


def table(line: Mapping[str, Any]) -> str:
    rows = [f"{line['fix']} {line['title']} ({line['detector']})"]
    rows.append(f"{'stratum':<22}{'P':>8}{'R':>8}{'F1':>8}{'dP':>9}{'dR':>9}{'dF1':>9}")
    for group in groups_of(line["strata"]):
        for name, r in line["strata"][group].items():
            cells = [r[k] or "-" for k in ("P", "R", "F1", "dP", "dR", "dF1")]
            rows.append(
                f"{group + '/' + name:<22}"
                + "".join(f"{c:>8}" for c in cells[:3])
                + "".join(f"{c:>9}" for c in cells[3:])
            )
    pr = line["dev2_per_repo_average"]
    cells = [pr[k] or "-" for k in ("P", "R", "F1", "dP", "dR", "dF1")]
    rows.append(
        f"{'dev2/per-repo avg':<22}"
        + "".join(f"{c:>8}" for c in cells[:3])
        + "".join(f"{c:>9}" for c in cells[3:])
    )
    for group, rates in line.get("attribute_rates", {}).items():
        rows.append(run_dev.attributes_line(group, rates))
    rows.append(f"helps only dev-2: {'yes' if line['helps_only_dev2'] else 'no'}")
    if line["relabel"]:
        rows.append("relabel: labels changed, detectors did not; the 0.02 rule does not apply")
    return "\n".join(rows)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--fix", required=True, help="F01, F02, ... (a fix) or R01, ... (a relabel)"
    )
    parser.add_argument("--title", required=True)
    parser.add_argument("--append", action="store_true", help="append the line to the ledger")
    parser.add_argument(
        "--operator-override",
        action="store_true",
        help="append over a 0.02 refusal; only for the fix ids in OVERRIDES (ADR-0042 A2)",
    )
    args = parser.parse_args(argv)
    try:
        ledger = read_ledger()
        if any(x["fix"] == args.fix for x in ledger):
            raise DeltaError(f"{args.fix} is already in {LEDGER.name}")
        before = previous_counts(ledger)
        after, detector, rates = current_state()
        line = make_line(args.fix, args.title, before, after, detector, rates)
    except DeltaError as exc:
        print(f"deltas: {exc}", file=sys.stderr)
        return 2
    print(table(line))
    bad = [] if line["relabel"] else violations(before, after)
    if bad and args.operator_override and args.fix in OVERRIDES:
        line["operator_override"] = {**OVERRIDES[args.fix], "refused": sorted(bad)}
        print("deltas: operator override (ADR-0042 A2): " + "; ".join(bad))
    elif bad:
        print("deltas: refused, F1 loss over 0.02: " + "; ".join(bad), file=sys.stderr)
        return 1
    if args.append:
        with LEDGER.open("ab") as fh:
            fh.write(canonicalize(line) + b"\n")
        print(f"deltas: appended {args.fix} to {LEDGER.relative_to(BENCH.parent)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
