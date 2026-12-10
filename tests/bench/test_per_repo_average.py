"""Per-repository average next to the micro totals, and the amended gate (ADR-0003 A1)."""

from __future__ import annotations

from fractions import Fraction
from typing import Any

import pytest

from bench.gate import passes, precision_recall_conditions, recall_bar
from bench.scorer.score import holdout_summary, per_repo_average


def _rep(tp: int, fp: int, fn: int, *, positives: int | None = None) -> dict[str, Any]:
    pos = tp + fn if positives is None else positives
    return {
        "totals": {
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "uncertain_matched": 0,
            "labels_positive": pos,
            "labels_negative": 0,
            "labels_uncertain": 0,
        }
    }


def test_each_repository_weighs_the_same_whatever_its_label_count() -> None:
    # One big repo found well (R 90/100), two small repos missed (R 0/1 each).
    reports = [_rep(90, 0, 10), _rep(0, 0, 1), _rep(0, 0, 1)]
    s = holdout_summary(reports)
    assert s["micro"]["recall"] == "0.8824"  # 90 / 102
    assert s["per_repo_average"]["recall"] == "0.3000"  # (0.9 + 0 + 0) / 3
    assert s["per_repo_average"]["repos_in_recall"] == 3


def test_repositories_with_zero_positives_are_left_out_of_recall_but_not_precision() -> None:
    reports = [_rep(1, 0, 1), _rep(0, 2, 0, positives=0)]
    avg = per_repo_average(reports)
    assert avg["recall"] == "0.5000" and avg["repos_in_recall"] == 1
    assert avg["f1"] == "0.6667" and avg["repos_in_precision"] == 2
    assert avg["precision"] == "0.5000"  # (1 + 0) / 2: the zero-positive repo's FPs count


def test_repositories_without_findings_are_left_out_of_precision() -> None:
    avg = per_repo_average([_rep(3, 1, 0), _rep(0, 0, 4)])
    assert avg["precision"] == "0.7500" and avg["repos_in_precision"] == 1
    assert avg["recall"] == "0.5000" and avg["repos_in_recall"] == 2


def test_f1_is_the_mean_of_per_repository_f1_not_f1_of_the_means() -> None:
    # Repo 2: P 1/2, R 1/4, F1 1/3. Mean F1 2/3; F1 of mean P 3/4 and mean R 5/8 is 15/22.
    avg = per_repo_average([_rep(1, 0, 0), _rep(1, 1, 3)])
    assert avg["f1"] == "0.6667"


def test_empty_averages_are_undefined_and_no_repository_names_leak() -> None:
    avg = per_repo_average([])
    assert avg == {
        "precision": None,
        "recall": None,
        "f1": None,
        "repos_in_precision": 0,
        "repos_in_recall": 0,
    }


def _summary(p_micro: str, r_micro: str, p_repo: str | None, r_repo: str) -> dict[str, Any]:
    return {
        "micro": {"precision": p_micro, "recall": r_micro},
        "per_repo_average": {"precision": p_repo, "recall": r_repo},
    }


BASE = _summary("0.5000", "0.3000", "0.5000", "0.2000")


def test_recall_bar_is_double_or_half_the_gap() -> None:
    assert recall_bar(Fraction(3, 10)) == Fraction(6, 10)
    assert recall_bar(Fraction(6, 10)) == Fraction(8, 10)


def test_gate_passes_only_when_both_averages_meet_both_thresholds() -> None:
    assert passes(_summary("0.8000", "0.6000", "0.8000", "0.4000"), BASE)


@pytest.mark.parametrize(
    ("final", "failing"),
    [
        (_summary("0.8000", "0.6000", "0.8000", "0.3999"), "per_repo_average recall"),
        (_summary("0.8000", "0.6000", "0.7999", "0.4000"), "per_repo_average precision"),
        (_summary("0.8000", "0.6000", None, "0.4000"), "per_repo_average precision"),
        (_summary("0.8000", "0.5999", "0.8000", "0.4000"), "micro recall"),
        (_summary("0.7999", "0.6000", "0.8000", "0.4000"), "micro precision"),
    ],
)
def test_gate_fails_when_either_average_misses(final: dict[str, Any], failing: str) -> None:
    assert not passes(final, BASE)
    assert [name for name, ok in precision_recall_conditions(final, BASE) if not ok] == [failing]
