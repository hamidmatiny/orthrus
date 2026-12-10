"""Holdout precision and recall conditions of the 1.0.0 gate (ADR-0003, Amendment A1).

Each condition must hold for both the micro totals and the per-repository average, each against
its own sealed baseline. Values are the 4-dp strings the scorer writes; arithmetic is exact.
"""

from __future__ import annotations

from collections.abc import Mapping
from fractions import Fraction
from typing import Any

PRECISION_FLOOR = Fraction(4, 5)
AVERAGES = ("micro", "per_repo_average")


def _frac(value: str | None) -> Fraction | None:
    return None if value is None else Fraction(value)


def recall_bar(r_base: Fraction) -> Fraction:
    """min(2 R_base, R_base + (1 - R_base) / 2)."""
    return min(2 * r_base, r_base + (1 - r_base) / 2)


def precision_recall_conditions(
    final: Mapping[str, Any], baseline: Mapping[str, Any]
) -> list[tuple[str, bool]]:
    """(condition, passed) for recall and precision under both averages; undefined values fail."""
    out: list[tuple[str, bool]] = []
    for avg in AVERAGES:
        r_base = _frac(baseline[avg]["recall"])
        r_hold = _frac(final[avg]["recall"])
        p_hold = _frac(final[avg]["precision"])
        ok_r = r_base is not None and r_hold is not None and r_hold >= recall_bar(r_base)
        out.append((f"{avg} recall", ok_r))
        out.append((f"{avg} precision", p_hold is not None and p_hold >= PRECISION_FLOOR))
    return out


def passes(final: Mapping[str, Any], baseline: Mapping[str, Any]) -> bool:
    return all(ok for _, ok in precision_recall_conditions(final, baseline))
