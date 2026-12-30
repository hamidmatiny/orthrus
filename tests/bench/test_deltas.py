"""ADR-0014: per-fix deltas on dev and dev-2, the 0.02 F1 rule and the ledger's consistency."""

from __future__ import annotations

import copy
import json
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest

from bench.scorer import deltas, run_dev
from bench.scorer.deltas import DeltaError


def _totals(pos: int, tp: int, fp: int, fn: int) -> dict[str, int]:
    return {
        "labels_positive": pos,
        "labels_negative": 0,
        "labels_uncertain": 0,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "uncertain_matched": 0,
    }


def _reports(dev: dict[str, tuple[int, int, int, int]], dev2: dict[str, tuple[int, ...]]) -> Any:
    d = {"reports": [{"corpus": f"dev/{k}", "totals": _totals(*v)} for k, v in dev.items()]}
    d2 = {"by_stratum": {k: _totals(*v) for k, v in dev2.items()}}
    return d, d2


BASE_DEV = {
    "python": (10, 8, 1, 2),
    "java": (4, 4, 0, 0),
    "csharp": (6, 2, 0, 4),
    "ci": (5, 5, 0, 0),
}
BASE_DEV2 = {"python": (20, 10, 0, 10), "jvm_dotnet": (30, 3, 0, 27), "config_only": (4, 3, 0, 1)}


def _counts(dev: Any = None, dev2: Any = None) -> deltas.Counts:
    """Strata, plus one dev-2 repository per stratum (``acme/<stratum>``)."""
    d, d2 = _reports(dev or BASE_DEV, dev2 or BASE_DEV2)
    counts = deltas.strata_counts(d, d2)
    counts[deltas.REPOS] = {
        f"acme/{k}": {n: v[n] for n in deltas.COUNTS} for k, v in d2["by_stratum"].items()
    }
    return counts


def test_pooled_groups_join_the_two_sets_by_language_family() -> None:
    c = _counts()
    assert c["pooled"]["jvm_dotnet"] == {"labels_positive": 40, "tp": 9, "fp": 0, "fn": 31}
    assert c["pooled"]["python"] == {"labels_positive": 30, "tp": 18, "fp": 1, "fn": 12}
    assert c["pooled"]["config_only"] == {"labels_positive": 9, "tp": 8, "fp": 0, "fn": 1}
    assert c["dev"]["all"] == {"labels_positive": 25, "tp": 19, "fp": 1, "fn": 6}
    assert c["dev2"]["all"]["tp"] == 16
    assert c["pooled"]["all"]["tp"] == 35


def test_a_stratum_without_a_pooled_group_is_refused() -> None:
    with pytest.raises(DeltaError, match="stratum rust has no pooled group"):
        _counts(dev={**BASE_DEV, "rust": (1, 1, 0, 0)})


def test_delta_rows_are_signed_and_undefined_metrics_have_no_delta() -> None:
    before = _counts(dev2={**BASE_DEV2, "config_only": (4, 0, 0, 4)})
    after = _counts(dev2={**BASE_DEV2, "python": (20, 15, 0, 5), "config_only": (4, 0, 0, 4)})
    rows = deltas.delta_rows(before, after)
    py = rows["dev2"]["python"]
    assert (py["dR"], py["dP"], py["R"]) == ("+0.2500", "+0.0000", "0.7500")
    assert rows["dev2"]["config_only"]["dP"] is None  # no findings before or after
    assert rows["dev2"]["config_only"]["dF1"] == "+0.0000"
    assert rows["dev"]["python"]["corpus"] == "dev/python"
    assert rows["dev2"]["python"]["corpus"] == "dev2"
    assert "corpus" not in rows["pooled"]["python"]
    assert "corpus" not in rows["dev"]["all"]


def test_a_loss_of_more_than_002_in_any_group_is_a_violation() -> None:
    before = _counts()
    # dev/csharp F1 2/3*... falls from 0.5000 to 0.2857: a violation in dev and in pooled.
    worse = _counts(dev={**BASE_DEV, "csharp": (6, 1, 0, 5)})
    bad = deltas.violations(before, worse)
    assert "dev/csharp: dF1 -0.2143" in bad
    assert any(b.startswith("pooled/jvm_dotnet") for b in bad)


def test_a_loss_of_exactly_002_is_allowed() -> None:
    # F1 1.0 -> 0.98 exactly: tp 49, fp 0, fn 2 gives R = 49/51, F1 = 98/100.
    before = _counts(dev={**BASE_DEV, "ci": (50, 50, 0, 0)})
    after = _counts(dev={**BASE_DEV, "ci": (51, 49, 0, 2)})
    assert deltas.violations(before, after) == []
    after = _counts(dev={**BASE_DEV, "ci": (52, 50, 1, 2)})
    assert [v for v in deltas.violations(before, after) if v.startswith("dev/ci")] == [
        "dev/ci: dF1 -0.0291"
    ]


def test_helps_only_dev2_flags_a_fix_that_leaves_dev_unchanged() -> None:
    before = _counts()
    after = _counts(dev2={**BASE_DEV2, "jvm_dotnet": (30, 20, 0, 10)})
    assert deltas.helps_only_dev2(before, after)
    both = _counts(
        dev={**BASE_DEV, "csharp": (6, 6, 0, 0)}, dev2={**BASE_DEV2, "jvm_dotnet": (30, 20, 0, 10)}
    )
    assert not deltas.helps_only_dev2(before, both)
    assert not deltas.helps_only_dev2(before, before)


def test_fix_ids_are_checked() -> None:
    c = _counts()
    with pytest.raises(DeltaError, match=r"fix id must look like F01 or F01a \(a fix\) or R01"):
        deltas.make_line("fix-1", "t", c, c, "static-v2")
    with pytest.raises(DeltaError, match="fix id must look like"):
        deltas.make_line("F09ab", "t", c, c, "static-v2")
    assert deltas.make_line("F09a", "t", c, c, "static-v2")["fix"] == "F09a"  # ADR-0027 steps


@pytest.fixture
def ledger(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "dev_deltas.jsonl"
    monkeypatch.setattr(deltas, "LEDGER", path)
    monkeypatch.setattr(deltas, "BENCH", tmp_path)
    monkeypatch.setattr(deltas, "previous_counts", lambda _ledger: _counts())
    return path


def test_main_refuses_a_violating_fix_and_appends_nothing(
    ledger: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    worse = _counts(dev={**BASE_DEV, "csharp": (6, 1, 0, 5)})
    monkeypatch.setattr(deltas, "current_state", lambda: (worse, "static-v2", None))
    assert deltas.main(["--fix", "F01", "--title", "t", "--append"]) == 1
    assert not ledger.exists()
    assert "dev/csharp: dF1 -0.2143" in capsys.readouterr().err


def test_the_operator_override_is_for_f10b_only(
    ledger: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """ADR-0042 A2: a one-off. Any other fix id is refused even with the flag."""
    worse = _counts(dev={**BASE_DEV, "csharp": (6, 1, 0, 5)})
    monkeypatch.setattr(deltas, "current_state", lambda: (worse, "static-v2", None))
    assert set(deltas.OVERRIDES) == {"F10b"}
    flag = ["--title", "t", "--append", "--operator-override"]
    assert deltas.main(["--fix", "F11", *flag]) == 1
    assert not ledger.exists()
    assert deltas.main(["--fix", "F10b", "--title", "t", "--append"]) == 1  # no flag, no override
    assert not ledger.exists()
    assert deltas.main(["--fix", "F10b", *flag]) == 0
    line = json.loads(ledger.read_text(encoding="utf-8"))
    assert line["operator_override"] == {
        "adr": "ADR-0042 A2",
        "by": "operator",
        "decided": "2026-12-30",
        "refused": [
            "dev/all: dF1 -0.0263",
            "dev/csharp: dF1 -0.2143",
            "pooled/jvm_dotnet: dF1 -0.0340",
        ],
    }
    assert "operator override (ADR-0042 A2)" in capsys.readouterr().out


def test_main_appends_one_canonical_line(ledger: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    better = _counts(dev2={**BASE_DEV2, "python": (20, 18, 0, 2)})
    monkeypatch.setattr(deltas, "current_state", lambda: (better, "static-v2", None))
    assert deltas.main(["--fix", "F01", "--title", "t", "--append"]) == 0
    lines = ledger.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    line = json.loads(lines[0])
    assert (line["fix"], line["detector"], line["helps_only_dev2"]) == ("F01", "static-v2", True)
    assert line["strata"]["dev2"]["python"]["dR"] == "+0.4000"
    assert deltas.main(["--fix", "F01", "--title", "again", "--append"]) == 2


def test_main_without_append_prints_only(ledger: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(deltas, "current_state", lambda: (_counts(), "static-v1", None))
    assert deltas.main(["--fix", "F01", "--title", "t"]) == 0
    assert not ledger.exists()


def test_previous_counts_chain_from_the_last_line() -> None:
    first = deltas.make_line("F01", "t", _counts(), _counts(dev2={**BASE_DEV2}), "static-v2")
    later = copy.deepcopy(first)
    later["strata"]["dev2"]["python"]["after"]["tp"] = 19
    assert deltas.previous_counts([first, later])["dev2"]["python"]["tp"] == 19


# ---------------------------------------------------------------- the committed ledger
def test_committed_ledger_chains_and_matches_a_fresh_run() -> None:
    """Each line's before is the previous after (the starting points for the first line), no fix
    line breaks the 0.02 rule, and the last after, per stratum and per dev-2 repository, is what
    the current detectors score on the current labels (ADR-0014 O4, O7)."""
    lines = deltas.read_ledger()
    expected = deltas.starting_counts()
    for line in lines:
        for group in deltas.LATE_GROUPS:  # ADR-0026 O5, ADR-0040 O3: from a frozen start
            if group in line["strata"] and group not in expected:
                expected = deltas.with_author_start(expected, groups=[group])
                assert group in expected, line["fix"]
        before = deltas.before_of(line, expected)
        assert before == expected, line["fix"]
        after = deltas.after_of(line)
        if "operator_override" in line:  # ADR-0042 A2: the one recorded override
            assert line["operator_override"] == {
                **deltas.OVERRIDES[line["fix"]],
                "refused": sorted(deltas.violations(before, after)),
            }, line["fix"]
        elif not line["relabel"]:
            assert deltas.violations(before, after) == [], line["fix"]
        assert line["dev2_per_repo_average"] == deltas.per_repo_row(
            before[deltas.REPOS], after[deltas.REPOS]
        ), line["fix"]
        expected = after
    now, _detector, rates = deltas.current_state()
    # Groups the last line carries match a fresh run; author-dev joins at its first line.
    assert {g: now[g] for g in expected} == expected
    assert set(now) - set(expected) <= set(deltas.LATE_GROUPS)
    # ADR-0021: the newest line that carries attribute rates matches a fresh run.
    rated = [x for x in lines if "attribute_rates" in x]
    if rated and rated[-1] is lines[-1]:
        assert rated[-1]["attribute_rates"] == rates


# ---------------------------------------------------------------- ADR-0014 O7
def test_per_repo_average_weights_each_repository_once() -> None:
    repos = {
        "a/big": {"labels_positive": 20, "tp": 20, "fp": 0, "fn": 0},
        "b/none": {"labels_positive": 4, "tp": 0, "fp": 0, "fn": 4},
        "c/negatives-only": {"labels_positive": 0, "tp": 0, "fp": 1, "fn": 0},
    }
    avg = deltas.per_repo_average(repos)
    # R and F1 over the two repositories with positives; P over the two with findings.
    assert (avg["R"], avg["F1"], avg["P"]) == (Fraction(1, 2), Fraction(1, 2), Fraction(1, 2))


def test_each_line_carries_the_per_repo_average_and_repo_counts() -> None:
    before = _counts()
    after = _counts(dev2={**BASE_DEV2, "jvm_dotnet": (30, 30, 0, 0)})
    line = deltas.make_line("F01", "t", before, after, "static-v2")
    assert line["dev2_per_repo_average"]["dR"] == "+0.3000"
    assert line[deltas.REPOS]["acme/jvm_dotnet"]["tp"] == 30
    assert deltas.after_of(line)[deltas.REPOS] == after[deltas.REPOS]


def test_repo_counts_need_names_or_the_manifest_order() -> None:
    d2 = {"reports": [{"totals": _totals(1, 1, 0, 0)}, {"totals": _totals(2, 0, 0, 2)}]}
    assert sorted(deltas.repo_counts(d2, ["b/y", "a/x"])) == ["a/x", "b/y"]
    assert deltas.repo_counts(d2, ["b/y", "a/x"])["b/y"]["tp"] == 1
    with pytest.raises(DeltaError, match="do not name their repositories"):
        deltas.repo_counts(d2)
    named = {"reports": [{"repo": "z/q", "totals": _totals(1, 1, 0, 0)}]}
    assert list(deltas.repo_counts(named)) == ["z/q"]


def test_a_relabel_line_is_recorded_without_the_002_rule(
    ledger: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    worse = _counts(dev={**BASE_DEV, "csharp": (6, 1, 0, 5)})
    monkeypatch.setattr(deltas, "current_state", lambda: (worse, "static-v2", None))
    assert deltas.main(["--fix", "R01", "--title", "labels", "--append"]) == 0
    line = json.loads(ledger.read_text(encoding="utf-8"))
    assert (line["fix"], line["relabel"]) == ("R01", True)
    assert deltas.main(["--fix", "F09", "--title", "a fix", "--append"]) == 1


# ---------------------------------------------------------------- ADR-0021
RATES = {
    "dev": {
        "model_provider": {"assessed": 4, "matched": 3, "rate": "0.7500"},
        "tools": {"assessed": 0, "matched": 0, "rate": None},
    }
}


def test_line_carries_attribute_rates_only_when_given() -> None:
    c = _counts()
    assert "attribute_rates" not in deltas.make_line("F01", "t", c, c, "static-v2")
    line = deltas.make_line("F01", "t", c, c, "static-v2", RATES)
    assert line["attribute_rates"] == RATES
    assert "attributes on dev: model_provider=3/4 (0.7500) tools=0/0 (-)" in deltas.table(line)


def test_attribute_rates_pool_true_positives_over_reports() -> None:
    def rep(matched: int, assessed: int) -> dict[str, object]:
        zero = {"assessed": 0, "matched": 0, "unassessed": 0, "rate": None}
        attrs = {n: dict(zero) for n in ("framework", "permission_classes", "credential_refs")}
        attrs["enabled"] = dict(zero)
        attrs["model_provider"] = {"assessed": assessed, "matched": matched, "unassessed": 1}
        attrs["tools"] = {"assessed": 1, "matched": 0, "unassessed": 0}
        return {"attributes": attrs}

    rates = run_dev.attribute_rates({"reports": [rep(1, 2), rep(2, 2)]})
    assert rates == {
        "model_provider": {"assessed": 4, "matched": 3, "rate": "0.7500"},
        "tools": {"assessed": 2, "matched": 0, "rate": "0.0000"},
    }


# ---------------------------------------------------------------- ADR-0026 O5: author-dev group
AUTHOR_REPORT = {
    "by_stratum": {"python": _totals(3, 1, 0, 2)},
    "micro": _totals(3, 1, 0, 2),
}


def _with_author(counts: deltas.Counts, tp: int, fp: int = 0) -> deltas.Counts:
    out = copy.deepcopy(counts)
    out[deltas.AUTHOR] = deltas.author_counts(
        {"by_stratum": {"python": _totals(3, tp, fp, 3 - tp)}, "micro": _totals(3, tp, fp, 3 - tp)}
    )
    return out


def test_author_counts_have_a_row_per_stratum_and_all() -> None:
    rows = deltas.author_counts(AUTHOR_REPORT)
    assert rows == {
        "all": {"labels_positive": 3, "tp": 1, "fp": 0, "fn": 2},
        "python": {"labels_positive": 3, "tp": 1, "fp": 0, "fn": 2},
    }


def test_author_group_gets_rows_and_the_002_rule() -> None:
    before, after = _with_author(_counts(), 1), _with_author(_counts(), 3)
    line = deltas.make_line("F01", "t", before, after, "static-v2")
    row = line["strata"][deltas.AUTHOR]["all"]
    assert (row["corpus"], row["dR"]) == ("author_dev", "+0.6667")
    assert deltas.after_of(line)[deltas.AUTHOR]["all"]["tp"] == 3
    worse = _with_author(_counts(), 1, fp=2)
    assert deltas.violations(before, worse) == [
        "author_dev/all: dF1 -0.1667",
        "author_dev/python: dF1 -0.1667",
    ]
    assert "author_dev/all" in deltas.table(line)


def test_author_group_needs_a_before(tmp_path: Path) -> None:
    with pytest.raises(DeltaError, match="strata changed"):
        deltas.delta_rows(_counts(), _with_author(_counts(), 1))


def test_previous_counts_add_the_frozen_author_start_once(tmp_path: Path) -> None:
    (tmp_path / "author_dev_v1.json").write_text(json.dumps(AUTHOR_REPORT), encoding="utf-8")
    plain = deltas.make_line("R01", "t", _counts(), _counts(), "static-v2")
    counts = deltas.previous_counts([plain], tmp_path)
    assert counts[deltas.AUTHOR]["all"]["tp"] == 1
    later = deltas.make_line(
        "F01", "t", _with_author(_counts(), 1), _with_author(_counts(), 2), "s"
    )
    assert deltas.previous_counts([plain, later], tmp_path)[deltas.AUTHOR]["all"]["tp"] == 2
    assert deltas.AUTHOR not in deltas.previous_counts([plain], tmp_path / "missing")


# ---------------------------------------------------------------- ADR-0040 O3: the dev3 group
def test_previous_counts_add_the_frozen_dev3_start(tmp_path: Path) -> None:
    dev3 = {**AUTHOR_REPORT, "corpus_set": "dev3"}
    (tmp_path / "dev3_v1.json").write_text(json.dumps(dev3), encoding="utf-8")
    plain = deltas.make_line("R01", "t", _counts(), _counts(), "static-v2")
    counts = deltas.previous_counts([plain], tmp_path)
    assert counts[deltas.DEV3]["all"]["tp"] == 1
    assert deltas.AUTHOR not in counts


def test_dev3_group_gets_rows_and_the_002_rule() -> None:
    def with_dev3(tp: int, fp: int = 0) -> deltas.Counts:
        out = _counts()
        out[deltas.DEV3] = deltas.author_counts(
            {
                "by_stratum": {"python": _totals(3, tp, fp, 3 - tp)},
                "micro": _totals(3, tp, fp, 3 - tp),
            }
        )
        return out

    line = deltas.make_line("F10", "t", with_dev3(1), with_dev3(3), "static-v2")
    assert deltas.groups_of(line["strata"])[-1] == "dev3"
    assert line["strata"]["dev3"]["all"]["corpus"] == "dev3"
    assert deltas.violations(with_dev3(1), with_dev3(1, fp=2)) == [
        "dev3/all: dF1 -0.1667",
        "dev3/python: dF1 -0.1667",
    ]
