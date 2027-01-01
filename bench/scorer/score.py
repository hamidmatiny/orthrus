"""Score findings against labels (BUILD_PROMPT §8.1, ADR-0002 D5, ADR-0007).

Matching: same file, same kind, and the label's resolved anchor line (the one occurrence of the
anchor within anchor_line +/- window) lies in [finding.line_start - window, line_end + window].
One-to-one, greedy by overlap, then label line_start, then finding id, then label id.

All arithmetic is Fraction; output is RFC 8785 canonical JSON with metrics as 4-dp strings.
This module never reads the clock (ADR-0007 O11).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import ROUND_HALF_EVEN, Decimal
from fractions import Fraction
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from bench.labels import (
    ANCHOR_LIMITS,
    BENCH,
    CORPUS_LIMITS,
    WINDOW,
    Label,
    LabelFile,
    language_of,
    load_label_file,
    read_lines,
    resolve_anchor,
)
from orthrus.errors import OrthrusError
from orthrus.report.canonical_json import canonicalize
from orthrus.safety.limits import load_json
from orthrus.safety.validators import local_validator

SCORER_VERSION = "1"
HOLDOUT_CORPORA = (
    "synthetic_holdout",
    "oss_holdout",
    "clean",
    "runtime/holdout",
    "author_holdout",  # ADR-0026 O2
)
UNSEAL_ENV = "ORTHRUS_HOLDOUT_UNSEAL"
SMALL_STRATUM = 10  # ADR-0007 O9: holdout strata with < 10 positive labels merge into "other"
ATTRIBUTES = (
    "framework",
    "model_provider",
    "tools",
    "permission_classes",
    "credential_refs",
    "enabled",
)
CASE_INSENSITIVE = ("framework", "model_provider")
SET_VALUED = ("tools", "permission_classes", "credential_refs")


class ScoreError(Exception):
    pass


@dataclass(frozen=True)
class Finding:
    id: str
    file: str
    line_start: int
    line_end: int
    kind: str
    attributes: Mapping[str, Any] = field(default_factory=dict)


# ---------------------------------------------------------------- inputs
def _findings_validator() -> Draft202012Validator:
    """The findings schema reuses the label schema's closed attribute object (inlined, no $ref)."""
    labels = json.loads((BENCH / "scorer" / "labels.schema.json").read_text(encoding="utf-8"))
    findings = json.loads((BENCH / "scorer" / "findings.schema.json").read_text(encoding="utf-8"))
    item = findings["properties"]["findings"]["items"]
    item["properties"]["attributes"] = labels["$defs"]["attributes"]
    Draft202012Validator.check_schema(findings)
    return local_validator(findings)


def parse_findings(doc: Any) -> list[Finding]:
    errors = sorted(_findings_validator().iter_errors(doc), key=lambda e: list(e.absolute_path))
    if errors:
        loc = "/".join(str(p) for p in errors[0].absolute_path) or "(root)"
        raise ScoreError(f"findings: schema violation at {loc}: {errors[0].message}")
    out = [
        Finding(
            id=f["id"],
            file=f["file"],
            line_start=f["line_start"],
            line_end=f["line_end"],
            kind=f["kind"],
            attributes=dict(f.get("attributes", {})),
        )
        for f in doc["findings"]
    ]
    ids = [f.id for f in out]
    if len(ids) != len(set(ids)):
        raise ScoreError("findings: duplicate finding ids")
    bad = [f.id for f in out if f.line_end < f.line_start]
    if bad:
        raise ScoreError(f"findings: line_end before line_start: {sorted(bad)}")
    return out


def load_findings(path: Path) -> list[Finding]:
    return parse_findings(load_json(path.read_bytes(), CORPUS_LIMITS))


# ---------------------------------------------------------------- metrics
def fmt(value: Fraction | None) -> str | None:
    """Fixed 4-dp string, round half to even; None stays None."""
    if value is None:
        return None
    q = Decimal(value.numerator) / Decimal(value.denominator)
    return str(q.quantize(Decimal("0.0001"), rounding=ROUND_HALF_EVEN))


def prf(tp: int, fp: int, fn: int) -> tuple[Fraction | None, Fraction | None, Fraction | None]:
    """P is None with no findings; R is None with no positives; F1 is None iff R is None."""
    p = Fraction(tp, tp + fp) if tp + fp else None
    r = Fraction(tp, tp + fn) if tp + fn else None
    if r is None:
        return p, None, None
    pv = p if p is not None else Fraction(0)
    f1 = Fraction(0) if pv + r == 0 else 2 * pv * r / (pv + r)
    return p, r, f1


@dataclass
class Counter:
    tp: int = 0
    fp: int = 0
    fn: int = 0
    uncertain_matched: int = 0
    labels_positive: int = 0
    labels_negative: int = 0
    labels_uncertain: int = 0

    def add(self, other: Counter) -> None:
        for name in vars(self):
            setattr(self, name, getattr(self, name) + getattr(other, name))

    def to_dict(self) -> dict[str, Any]:
        p, r, f1 = prf(self.tp, self.fp, self.fn)
        out: dict[str, Any] = dict(vars(self))
        out.update(precision=fmt(p), recall=fmt(r), f1=fmt(f1))
        return out


# ---------------------------------------------------------------- matching
def _overlap(a0: int, a1: int, b0: int, b1: int) -> int:
    return max(0, min(a1, b1) - max(a0, b0) + 1)


def resolved_anchors(lf: LabelFile, window: int = WINDOW) -> dict[str, int]:
    cache: dict[str, list[str]] = {}
    out: dict[str, int] = {}
    for label in lf.labels:
        if label.file not in cache:
            # ADR-0012 O8: anchors are read with the anchor cap, not the scan's file-size limit.
            cache[label.file] = read_lines(lf.root, label.file, ANCHOR_LIMITS)
        line = resolve_anchor(label, cache[label.file], window)
        if line is None:
            raise ScoreError(f"{lf.corpus}:{label.id}: anchor does not resolve to one line")
        out[label.id] = line
    return out


def match(
    labels: Sequence[Label], anchors: Mapping[str, int], findings: Sequence[Finding], window: int
) -> dict[str, Label]:
    """Return finding id -> matched label (one-to-one, deterministic greedy)."""
    candidates: list[tuple[int, int, str, str, Label, Finding]] = []
    for lab in labels:
        a = anchors[lab.id]
        for f in findings:
            if (
                f.file == lab.file
                and f.kind == lab.kind
                and f.line_start - window <= a <= f.line_end + window
            ):
                ov = _overlap(lab.line_start, lab.line_end, f.line_start, f.line_end)
                candidates.append((-ov, lab.line_start, f.id, lab.id, lab, f))
    candidates.sort(key=lambda c: c[:4])
    used_labels: set[str] = set()
    result: dict[str, Label] = {}
    for _, _, fid, lid, lab, _f in candidates:
        if fid in result or lid in used_labels:
            continue
        result[fid] = lab
        used_labels.add(lid)
    return result


# ---------------------------------------------------------------- scoring
def _attr_equal(name: str, expected: Any, got: Any) -> bool:
    if got is None:
        return False
    if name in CASE_INSENSITIVE:
        return str(expected).lower() == str(got).lower()
    if name in SET_VALUED:
        return sorted(expected) == sorted(got)
    return bool(expected == got)


def _framework_of(label: Label | None, finding: Finding | None) -> str:
    if label is not None and "framework" in label.attributes:
        return str(label.attributes["framework"])
    if finding is not None and "framework" in finding.attributes:
        return str(finding.attributes["framework"])
    return "none"


def _merge_small(strata: dict[str, Counter]) -> dict[str, Any]:
    kept: dict[str, Any] = {}
    other = Counter()
    merged = 0
    for name in sorted(strata):
        c = strata[name]
        if c.labels_positive >= SMALL_STRATUM:
            kept[name] = c.to_dict()
        else:
            other.add(c)
            merged += 1
    if merged:
        kept["other"] = {**other.to_dict(), "merged_strata": merged}
    return kept


def score(
    lf: LabelFile,
    findings: Sequence[Finding],
    *,
    findings_sha256: str,
    files_skipped_limit: int,
    window: int = WINDOW,
    totals_only: bool = False,
    merge_strata: bool = True,
) -> dict[str, Any]:
    """Score one corpus. Returns a JSON-ready report (ADR-0007 O9).

    ``merge_strata=False`` keeps a totals-only report's strata unmerged, for a caller that pools
    them over several corpora and merges small strata afterwards (ADR-0012 O9).
    """
    anchors = resolved_anchors(lf, window)
    matched = {} if lf.clean else match(lf.labels, anchors, findings, window)
    matched_label_ids = {lab.id for lab in matched.values()}

    totals = Counter()
    strata: dict[str, dict[str, Counter]] = {"by_language": {}, "by_framework": {}, "by_kind": {}}

    def bump(language: str, framework: str, kind: str, **inc: int) -> None:
        for counter in (
            totals,
            strata["by_language"].setdefault(language, Counter()),
            strata["by_framework"].setdefault(framework, Counter()),
            strata["by_kind"].setdefault(kind, Counter()),
        ):
            for key, val in inc.items():
                setattr(counter, key, getattr(counter, key) + val)

    details: dict[str, list[dict[str, Any]]] = {
        "false_negatives": [],
        "false_positives": [],
        "neutral": [],
    }
    attrs = {name: {"assessed": 0, "matched": 0, "unassessed": 0} for name in ATTRIBUTES}
    by_finding_label = {fid: lab for fid, lab in matched.items()}
    finding_for_label = {lab.id: fid for fid, lab in matched.items()}
    findings_by_id = {f.id: f for f in findings}

    for lab in sorted(lf.labels, key=lambda x: x.id):
        fw = _framework_of(lab, None)
        key = {
            "positive": "labels_positive",
            "negative": "labels_negative",
            "uncertain": "labels_uncertain",
        }
        bump(lab.language, fw, lab.kind, **{key[lab.polarity]: 1})
        if lab.polarity != "positive":
            continue
        if lab.id in matched_label_ids:
            bump(lab.language, fw, lab.kind, tp=1)
            got = findings_by_id[finding_for_label[lab.id]].attributes
            for name in ATTRIBUTES:
                if name not in lab.attributes:
                    attrs[name]["unassessed"] += 1
                    continue
                attrs[name]["assessed"] += 1
                if _attr_equal(name, lab.attributes[name], got.get(name)):
                    attrs[name]["matched"] += 1
        else:
            bump(lab.language, fw, lab.kind, fn=1)
            details["false_negatives"].append(
                {"label": lab.id, "file": lab.file, "line": anchors[lab.id]}
            )

    for f in sorted(findings, key=lambda x: x.id):
        hit = by_finding_label.get(f.id)
        if hit is not None and hit.polarity == "positive":
            continue
        if hit is not None and hit.polarity == "uncertain":
            bump(hit.language, _framework_of(hit, f), hit.kind, uncertain_matched=1)
            details["neutral"].append({"finding": f.id, "label": hit.id})
            continue
        bump(language_of(f.file), _framework_of(hit, f), f.kind, fp=1)
        details["false_positives"].append(
            {
                "finding": f.id,
                "file": f.file,
                "line_start": f.line_start,
                "matched_label": hit.id if hit else None,
            }
        )

    report: dict[str, Any] = {
        "scorer_version": SCORER_VERSION,
        "corpus": lf.corpus,
        "window": window,
        "totals_only": totals_only,
        "label_file_sha256": lf.sha256,
        "findings_sha256": findings_sha256,
        "files_skipped_limit": files_skipped_limit,
        "totals": totals.to_dict(),
        "attributes": {
            name: {
                **v,
                "rate": fmt(Fraction(v["matched"], v["assessed"]) if v["assessed"] else None),
            }
            for name, v in attrs.items()
        },
    }
    for name, buckets in strata.items():
        if totals_only and merge_strata:
            report[name] = _merge_small(buckets)
        else:
            report[name] = {k: buckets[k].to_dict() for k in sorted(buckets)}
    if not totals_only:
        report["details"] = details
    return report


def _counter_of(d: Mapping[str, Any]) -> Counter:
    return Counter(**{k: d[k] for k in vars(Counter())})


def pooled_strata(reports: Iterable[Mapping[str, Any]], key: str) -> dict[str, Any]:
    """Sum the unmerged ``key`` strata (e.g. ``by_language``) over reports, then merge small ones.

    The reports must come from ``score(..., totals_only=True, merge_strata=False)``: merging
    happens once, after pooling (ADR-0012 O9, ADR-0007 O9).
    """
    pooled: dict[str, Counter] = {}
    for rep in reports:
        for name, counters in rep[key].items():
            if "merged_strata" in counters:
                raise ScoreError(f"{key} is already merged; score with merge_strata=False")
            pooled.setdefault(name, Counter()).add(_counter_of(counters))
    return _merge_small(pooled)


def pooled_by(reports: Iterable[Mapping[str, Any]], group: Mapping[int, str]) -> dict[str, Any]:
    """Sum report totals into the named groups (``group`` maps report index to its group name),
    then merge groups with fewer than 10 positive labels into ``other``."""
    pooled: dict[str, Counter] = {}
    for i, rep in enumerate(reports):
        pooled.setdefault(group[i], Counter()).add(_counter_of(rep["totals"]))
    return _merge_small(pooled)


def pooled_attributes(reports: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Attribute counters summed over reports, with the rate recomputed (ADR-0007 O7)."""
    sums = {name: {"assessed": 0, "matched": 0, "unassessed": 0} for name in ATTRIBUTES}
    for rep in reports:
        for name in ATTRIBUTES:
            for field_name in ("assessed", "matched", "unassessed"):
                sums[name][field_name] += rep["attributes"][name][field_name]
    return {
        name: {
            **v,
            "rate": fmt(Fraction(v["matched"], v["assessed"]) if v["assessed"] else None),
        }
        for name, v in sums.items()
    }


def micro(reports: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    total = Counter()
    for rep in reports:
        total.add(_counter_of(rep["totals"]))
    return total.to_dict()


def _mean(values: Sequence[Fraction]) -> Fraction | None:
    return sum(values, Fraction(0)) / len(values) if values else None


def per_repo_average(reports: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """ADR-0003 A1: P, R and F1 per repository, then averaged with equal weight per repository.

    Recall and F1 average over repositories with at least one positive label; precision over
    repositories with at least one scored finding (TP or FP). Only the means and the number of
    repositories in each are returned, never per-repository values (ADR-0007 O9).
    """
    precisions: list[Fraction] = []
    recalls: list[Fraction] = []
    f1s: list[Fraction] = []
    for rep in reports:
        t = rep["totals"]
        p, r, f1 = prf(t["tp"], t["fp"], t["fn"])
        if p is not None:
            precisions.append(p)
        if t["labels_positive"] and r is not None and f1 is not None:
            recalls.append(r)
            f1s.append(f1)
    return {
        "precision": fmt(_mean(precisions)),
        "recall": fmt(_mean(recalls)),
        "f1": fmt(_mean(f1s)),
        "repos_in_precision": len(precisions),
        "repos_in_recall": len(recalls),
    }


def holdout_summary(reports: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Both averages side by side, as every holdout report shows them (ADR-0003 A1)."""
    return {"micro": micro(reports), "per_repo_average": per_repo_average(reports)}


def guard_holdout(corpus: str, totals_only: bool, environ: Mapping[str, str]) -> None:
    """ADR-0007 O10: refuse holdout corpora unless --totals-only and the unseal variable is set."""
    if corpus in HOLDOUT_CORPORA and not (totals_only and environ.get(UNSEAL_ENV)):
        raise ScoreError(
            f"{corpus} is a holdout: scoring needs --totals-only and {UNSEAL_ENV} (ADR-0007 O10)"
        )


def sha256_of(doc: Any) -> str:
    return hashlib.sha256(canonicalize(doc)).hexdigest()


def score_paths(
    labels_path: Path, findings_doc: Any, *, totals_only: bool, environ: Mapping[str, str]
) -> dict[str, Any]:
    lf = load_label_file(labels_path)
    guard_holdout(lf.corpus, totals_only, environ)
    findings = parse_findings(findings_doc)
    return score(
        lf,
        findings,
        findings_sha256=sha256_of(findings_doc),
        files_skipped_limit=findings_doc["files_skipped_limit"],
        totals_only=totals_only,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Score findings against a labels.yaml (ADR-0007).")
    parser.add_argument("--labels", type=Path, required=True)
    parser.add_argument("--findings", type=Path, required=True)
    parser.add_argument("--totals-only", action="store_true")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    try:
        # The holdout guard runs before the findings file is even read (ADR-0007 O10).
        guard_holdout(load_label_file(args.labels).corpus, args.totals_only, os.environ)
        doc = load_json(args.findings.read_bytes(), CORPUS_LIMITS)
        report = score_paths(args.labels, doc, totals_only=args.totals_only, environ=os.environ)
    except (ScoreError, OrthrusError, OSError) as exc:
        print(f"score: {exc}", file=sys.stderr)
        return 2
    data = canonicalize(report) + b"\n"
    if args.out:
        args.out.write_bytes(data)
    else:
        sys.stdout.buffer.write(data)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
