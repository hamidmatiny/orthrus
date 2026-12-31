"""Per-stratum label counts and integrity for the remote sets (bench/label_stats.py)."""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

from bench.label_stats import main, membership_problems, percent, set_report
from bench.labels import Label, LabelFile


def _lab(i: int, polarity: str) -> Label:
    return Label(
        id=f"L{i:04d}",
        file="a.py",
        line_start=1,
        line_end=1,
        anchor_line=1,
        anchor="x",
        polarity=polarity,
        kind="framework_agent",
        rule="D1.K1",
        attributes={},
        note="",
    )


def _lf(*polarities: str) -> LabelFile:
    labels = tuple(_lab(i, p) for i, p in enumerate(polarities, 1))
    return LabelFile(Path("x"), Path(), "oss_holdout", False, labels, "0" * 64)


def test_percent_rounds_half_to_even_to_one_place() -> None:
    assert percent(Fraction(1, 3)) == "33.3%"
    assert percent(Fraction(1, 16)) == "6.2%"  # 6.25 -> 6.2
    assert percent(Fraction(0)) == "0.0%"


def test_counts_land_in_their_stratum_and_the_total() -> None:
    files = {
        "a__x": _lf("positive", "negative"),
        "b__y": _lf("positive", "uncertain", *["negative"] * 6),
    }
    lines, problems = set_report("oss_holdout", {"a__x": "python", "b__y": "go"}, files)
    assert problems == []
    assert lines[0] == "oss_holdout: 2 repositories"
    python = next(line for line in lines if line.strip().startswith("python"))
    go = next(line for line in lines if line.strip().startswith("go "))
    total = next(line for line in lines if line.strip().startswith("TOTAL"))
    assert "positive    1  negative    1  uncertain   0  total    2  uncertain 0.0%" in python
    assert "positive    1  negative    6  uncertain   1  total    8  uncertain 12.5%" in go
    assert "positive    2  negative    7  uncertain   1  total   10  uncertain 10.0%" in total
    assert lines[-1] == "  uncertain cap 10%: ok"


def test_set_over_the_uncertain_cap_is_a_problem_but_exactly_ten_percent_is_not() -> None:
    ok = {"a__x": _lf("uncertain", *["positive"] * 9)}
    _, problems = set_report("oss_holdout", {"a__x": "python"}, ok)
    assert problems == []
    over = {"a__x": _lf("uncertain", "uncertain", *["positive"] * 9)}
    lines, problems = set_report("oss_holdout", {"a__x": "python"}, over)
    assert problems == ["oss_holdout: uncertain share is over the 10% cap (ADR-0002 D3)"]
    assert lines[-1] == "  uncertain cap 10%: over"


def test_missing_and_left_over_label_files_are_reported() -> None:
    assert membership_problems("clean", ["a/x", "b/y"], ["a__x", "b__y"]) == []
    assert membership_problems("clean", ["a/x", "c/z"], ["a__x", "old__swapped"]) == [
        "clean: no labels file for c__z",
        "clean: labels file for old__swapped, which is not in the manifest",
    ]


def test_label_stats_runs_before_the_fresh_set_is_walked(tmp_path: Path) -> None:
    from bench.label_stats import main

    for name in ("oss_holdout", "clean", "dev2", "author_dev", "author_holdout", "dev3"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "manifest.yaml").write_text("repos: []\n", encoding="utf-8")
    assert main([], bench=tmp_path) == 0


def test_a_stratum_outside_the_fixed_list_gets_its_own_row() -> None:
    """dev3's manifest names a stratum "other" (ADR-0039); it is counted, not a crash."""
    files = {"a__x": _lf("positive"), "b__y": _lf("negative", "negative")}
    lines, problems = set_report("dev3", {"a__x": "python", "b__y": "other"}, files)
    assert problems == []
    other = next(line for line in lines if line.strip().startswith("other"))
    assert "positive    0  negative    2  uncertain   0  total    2" in other
    total = next(line for line in lines if line.strip().startswith("TOTAL"))
    assert "positive    1  negative    2  uncertain   0  total    3" in total


def test_label_stats_runs_over_every_registered_set() -> None:
    """make label-stats without --anchors (the anchors need fetched trees): exit 0 on the repo."""
    assert main([]) == 0
