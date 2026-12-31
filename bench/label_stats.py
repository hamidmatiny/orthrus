"""Label counts per stratum for the remote sets, and their integrity (ADR-0002 D3, ADR-0012 O8).

``python -m bench.label_stats`` prints, for ``oss_holdout`` and ``clean``: positive, negative and
uncertain counts per stratum and in total, the uncertain share against the 10% cap, and checks
that every manifest repository has exactly one labels file and no labels file is left over (for
example after an O11 swap). With ``--anchors`` it also checks every anchor in the fetched trees
(``make fetch-corpora`` first). Output is deterministic; exit 1 on any problem.
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from collections.abc import Mapping, Sequence
from decimal import ROUND_HALF_EVEN, Decimal
from fractions import Fraction
from pathlib import Path

from bench.corpora import load_manifest, present_sets
from bench.labels import (
    BENCH,
    UNCERTAIN_CAP,
    LabelFile,
    check_anchors,
    load_label_file,
)

STRATA = ("python", "ts_js", "go", "jvm_dotnet", "config_only")
POLARITIES = ("positive", "negative", "uncertain")


def percent(share: Fraction) -> str:
    q = Decimal(share.numerator * 100) / Decimal(share.denominator)
    return f"{q.quantize(Decimal('0.1'), rounding=ROUND_HALF_EVEN)}%"


def row(name: str, c: Mapping[str, int]) -> str:
    total = sum(c[p] for p in POLARITIES)
    share = percent(Fraction(c["uncertain"], total)) if total else "n/a"
    return (
        f"  {name:<12} positive {c['positive']:>4}  negative {c['negative']:>4}  "
        f"uncertain {c['uncertain']:>3}  total {total:>4}  uncertain {share}"
    )


def membership_problems(set_name: str, repos: Sequence[str], dirs: Sequence[str]) -> list[str]:
    """Each manifest repo has a labels directory, and every labels directory is in the manifest."""
    want = {r.replace("/", "__") for r in repos}
    have = set(dirs)
    out = [f"{set_name}: no labels file for {d}" for d in sorted(want - have)]
    out += [
        f"{set_name}: labels file for {d}, which is not in the manifest"
        for d in sorted(have - want)
    ]
    return out


def set_report(
    set_name: str, strata: Mapping[str, str], files: Mapping[str, LabelFile]
) -> tuple[list[str], list[str]]:
    """Lines for one set and its problems. strata: labels dir -> stratum; files: dir -> file."""
    # A manifest may name a stratum outside STRATA (dev3's "other", ADR-0039); it gets its own row.
    names = (*STRATA, *sorted(set(strata.values()) - set(STRATA)))
    per: dict[str, Counter[str]] = {s: Counter() for s in names}
    total: Counter[str] = Counter()
    for d, lf in files.items():
        c = Counter(lab.polarity for lab in lf.labels)
        per[strata[d]] += c
        total += c
    lines = [f"{set_name}: {len(files)} repositories"]
    lines += [row(s, per[s]) for s in names]
    lines.append(row("TOTAL", total))
    n = sum(total[p] for p in POLARITIES)
    problems = []
    if n and Fraction(total["uncertain"], n) > UNCERTAIN_CAP:
        problems.append(f"{set_name}: uncertain share is over the 10% cap (ADR-0002 D3)")
    lines.append(f"  uncertain cap 10%: {'over' if problems else 'ok'}")
    return lines, problems


def main(argv: list[str] | None = None, bench: Path = BENCH) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--anchors", action="store_true", help="also check anchors in fetched trees")
    args = ap.parse_args(argv)
    problems: list[str] = []
    out: list[str] = []
    anchor_files = 0
    anchor_problems: list[str] = []
    for set_name in present_sets(bench):
        entries = load_manifest(set_name, bench)
        strata = {e.repo.replace("/", "__"): e.stratum for e in entries}
        dirs = sorted(p.parent.name for p in (bench / set_name).glob("*/labels.yaml"))
        problems += membership_problems(set_name, [e.repo for e in entries], dirs)
        files = {d: load_label_file(bench / set_name / d / "labels.yaml") for d in dirs}
        files = {d: lf for d, lf in files.items() if d in strata}
        lines, probs = set_report(set_name, strata, files)
        out += lines
        problems += probs
        if args.anchors:
            for lf in files.values():
                anchor_problems += check_anchors(lf)
                anchor_files += 1
    if args.anchors:
        out.append(f"anchors: {anchor_files} label files checked, {len(anchor_problems)} problems")
        problems += anchor_problems
    out.append(f"label integrity: {'ok' if not problems else f'{len(problems)} problems'}")
    sys.stdout.write("\n".join(out) + "\n")
    for p in problems:
        print(p, file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
