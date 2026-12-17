"""Score runtime findings against runtime labels (ADR-0032 O6, ADR-0033 O8).

Matching is one to one on (file, normalised source, kind, endpoint class); line numbers locate a
label for the anchor check but do not decide a positive's match. Negative and uncertain labels
carry no source (ADR-0032 O2), so a finding counts as neutral on an uncertain label when it
starts on that label's line in the same file: the line of the source's first contact. The one
attribute scored is ``endpoints``, by set equality. Strata are the file's first directory (the
log format). All arithmetic is Fraction; the report is canonical-JSON ready.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from fractions import Fraction
from typing import Any

from bench.labels import Label, LabelFile
from bench.scorer.score import Counter, fmt, resolved_anchors
from orthrus.discover.runtime.endpoints import normalise_source

SCORER_VERSION = "runtime-1"
KIND = "runtime_observed"


def format_of(file: str) -> str:
    return file.split("/", 1)[0]


def _key(file: str, source: str, cls: str) -> tuple[str, str, str]:
    return (file, normalise_source(source), cls)


def score_runtime(
    lf: LabelFile, findings: Sequence[Mapping[str, Any]], *, totals_only: bool
) -> dict[str, Any]:
    anchors = resolved_anchors(lf)
    totals = Counter()
    strata: dict[str, Counter] = {}
    attr = {"assessed": 0, "matched": 0}

    def bump(file: str, **inc: int) -> None:
        for c in (totals, strata.setdefault(format_of(file), Counter())):
            for k, v in inc.items():
                setattr(c, k, getattr(c, k) + v)

    positives: dict[tuple[str, str, str], Label] = {}
    uncertain_lines: dict[tuple[str, int], Label] = {}
    for lab in sorted(lf.labels, key=lambda x: x.id):
        if lab.kind != KIND:
            continue
        bump(lab.file, **{f"labels_{lab.polarity}": 1})
        if lab.polarity == "positive":
            a = lab.attributes
            positives[_key(lab.file, str(a["source"]), str(a["endpoint_class"]))] = lab
        elif lab.polarity == "uncertain":
            uncertain_lines[(lab.file, anchors[lab.id])] = lab

    details: dict[str, list[dict[str, Any]]] = {
        "false_negatives": [],
        "false_positives": [],
        "neutral": [],
    }
    matched: set[str] = set()
    ordered = sorted(
        findings, key=lambda f: (f["file"], f["line"], f["source"], f["endpoint_class"])
    )
    for f in ordered:
        hit = positives.get(_key(f["file"], f["source"], f["endpoint_class"]))
        if hit is not None and hit.id not in matched:
            matched.add(hit.id)
            bump(f["file"], tp=1)
            attr["assessed"] += 1
            if sorted(hit.attributes["endpoints"]) == sorted(f["endpoints"]):
                attr["matched"] += 1
            continue
        unc = uncertain_lines.get((f["file"], int(f["line"])))
        if unc is not None:
            bump(f["file"], uncertain_matched=1)
            details["neutral"].append({"file": f["file"], "line": f["line"], "label": unc.id})
            continue
        bump(f["file"], fp=1)
        details["false_positives"].append(
            {
                "file": f["file"],
                "line": f["line"],
                "source": f["source"],
                "endpoint_class": f["endpoint_class"],
            }
        )
    for key, lab in sorted(positives.items()):
        if lab.id not in matched:
            bump(lab.file, fn=1)
            details["false_negatives"].append({"label": lab.id, "file": key[0], "source": key[1]})

    report: dict[str, Any] = {
        "scorer_version": SCORER_VERSION,
        "corpus": lf.corpus,
        "totals_only": totals_only,
        "label_file_sha256": lf.sha256,
        "totals": totals.to_dict(),
        "by_format": {k: strata[k].to_dict() for k in sorted(strata)},
        "attributes": {
            "endpoints": {
                **attr,
                "rate": fmt(
                    Fraction(attr["matched"], attr["assessed"]) if attr["assessed"] else None
                ),
            }
        },
    }
    if not totals_only:
        report["details"] = details
    return report
