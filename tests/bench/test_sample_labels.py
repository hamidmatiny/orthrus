"""Independence-review sampling (ADR-0002 D8), on synthetic populations only."""

from __future__ import annotations

import importlib.util
import inspect
import sys
from collections import Counter
from types import ModuleType

import pytest

from tests.conftest import REPO


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "sample_labels", REPO / "scripts" / "sample_labels.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["sample_labels"] = module
    spec.loader.exec_module(module)
    return module


sl = _load()
SEED = "3" * 40


def _pop(*, new_rule: int = 6, uncertain_in: tuple[str, ...] = ("python", "go")) -> list:
    """Each stratum: 3 repos x (4 positives, 2 negatives), plus one uncertain where asked."""
    items = []
    made = 0
    for s in sl.STRATA:
        for r in range(3):
            repo = f"{s}-owner/repo{r}"
            pols = ["positive"] * 4 + ["negative"] * 2
            if s in uncertain_in and r == 0:
                pols.append("uncertain")
            for i, pol in enumerate(pols, 1):
                nr = pol == "positive" and s == "config_only" and made < new_rule
                made += nr
                items.append(sl.Item(repo, s, f"L{i:04d}", pol, nr, {"id": f"L{i:04d}"}))
    return items


def test_sample_meets_every_constraint() -> None:
    pop = _pop()
    attempt, sample = sl.draw(pop, SEED)
    assert len(sample) == 20
    assert Counter(it.stratum for it in sample) == {s: 4 for s in sl.STRATA}
    for s in sl.STRATA:
        pols = [it.polarity for it in sample if it.stratum == s]
        assert "negative" in pols
        has_unc = any(it.polarity == "uncertain" for it in pop if it.stratum == s)
        assert ("uncertain" in pols) == has_unc
    assert max(Counter(it.repo for it in sample).values()) <= 2
    assert sum(it.new_rule for it in sample) >= 3
    assert len(set(sample)) == 20
    assert attempt >= 0


def test_draw_is_reproducible_and_depends_on_the_seed() -> None:
    pop = _pop()
    assert sl.draw(pop, SEED) == sl.draw(list(reversed(pop)), SEED)
    assert sl.draw(pop, SEED)[1] != sl.draw(pop, "4" * 40)[1]


def test_first_acceptable_attempt_is_taken() -> None:
    pop = _pop()
    attempt, sample = sl.draw(pop, SEED)
    for earlier in range(attempt):
        picked = [
            it
            for s in sl.STRATA
            for it in sl._stratum_pick([i for i in pop if i.stratum == s], SEED, earlier)
        ]
        assert not sl.acceptable(picked)
    assert sl.acceptable(sample)


def test_repo_cap_and_new_rule_minimum_are_enforced() -> None:
    ok = [sl.Item(f"r{i}/x", "python", "L1", "positive", i < 3) for i in range(20)]
    assert sl.acceptable(ok)
    three_from_one = [sl.Item("r0/x", "python", f"L{i}", "positive", True) for i in range(3)]
    assert not sl.acceptable(three_from_one + ok[3:])
    two_new = [sl.Item(f"r{i}/x", "python", "L1", "positive", i < 2) for i in range(20)]
    assert not sl.acceptable(two_new)


def test_impossible_constraints_fail_without_a_sample() -> None:
    with pytest.raises(sl.SampleError, match="no sample meets"):
        sl.draw(_pop(new_rule=2), SEED, max_attempts=50)
    # The real draw keeps the full attempt budget: only tests pass a smaller one.
    assert inspect.signature(sl.draw).parameters["max_attempts"].default == sl.MAX_ATTEMPTS
    with pytest.raises(sl.SampleError, match="seed"):
        sl.draw(_pop(), "")


def test_stratum_without_negatives_is_refused() -> None:
    pop = [it for it in _pop() if not (it.stratum == "go" and it.polarity == "negative")]
    with pytest.raises(sl.SampleError, match="no negative"):
        sl.draw(pop, SEED)


def test_render_gives_permalink_at_the_pinned_commit() -> None:
    lab = {
        "id": "L0001",
        "file": "src/a.py",
        "line_start": 5,
        "line_end": 7,
        "anchor": "Agent(",
        "kind": "framework_agent",
        "rule": "D1.K1",
        "attributes": {"framework": "langchain"},
    }
    it = sl.Item("o/r", "python", "L0001", "positive", True, lab, "c" * 40)
    out = sl.render(3, [it])
    assert f"https://github.com/o/r/blob/{'c' * 40}/src/a.py#L5-L7" in out
    assert "agent-CLI-rule" in out and out.endswith("accepted attempt: 3\n")


# ---------------------------------------------------------------- dev-2 profile (ADR-0013 O7)
def _dev2_pop(*, new_rule: bool = True, uncertain: bool = False) -> list:
    """Each stratum: 3 repos x (2 positives, 2 negatives); one agent-CLI positive if asked."""
    items = []
    for s in sl.STRATA:
        for r in range(3):
            repo = f"{s}-owner/repo{r}"
            pols = ["positive"] * 2 + ["negative"] * 2
            if uncertain and s == "go" and r == 1:
                pols.append("uncertain")
            for i, pol in enumerate(pols, 1):
                nr = new_rule and s == "config_only" and r == 2 and i == 1
                items.append(sl.Item(repo, s, f"L{i:04d}", pol, nr, {"id": f"L{i:04d}"}))
    return items


def test_dev2_sample_meets_every_constraint() -> None:
    pop = _dev2_pop(uncertain=True)
    attempt, sample = sl.draw(pop, SEED, profile="dev2")
    assert len(sample) == 10
    assert Counter(it.stratum for it in sample) == {s: 2 for s in sl.STRATA}
    for s in sl.STRATA:
        assert any(it.polarity == "positive" for it in sample if it.stratum == s)
    assert sum(it.polarity == "negative" for it in sample) >= 2
    assert any(it.polarity == "uncertain" for it in sample)
    assert any(it.new_rule for it in sample)
    assert max(Counter(it.repo for it in sample).values()) == 1
    for earlier in range(attempt):
        picked = [
            it
            for s in sl.STRATA
            for it in sl._dev2_stratum_pick([i for i in pop if i.stratum == s], SEED, earlier)
        ]
        assert not sl.dev2_acceptable(picked, pop)


def test_dev2_constraints_apply_only_when_the_set_has_such_labels() -> None:
    pop = _dev2_pop(new_rule=False, uncertain=False)
    _, sample = sl.draw(pop, SEED, profile="dev2")
    assert not any(it.new_rule or it.polarity == "uncertain" for it in sample)


@pytest.mark.parametrize(
    ("change", "ok"),
    [
        ({}, True),
        ({"repo": "same/r"}, False),
        ({"negatives": 1}, False),
        ({"drop_new_rule": True}, False),
        ({"uncertain_in_set": True}, False),
    ],
)
def test_dev2_acceptable(change: dict[str, object], ok: bool) -> None:
    pop = _dev2_pop(new_rule=True, uncertain=bool(change.get("uncertain_in_set")))
    sample = [sl.Item(f"o{n}/r", sl.STRATA[n // 2], "L0001", "positive", n == 0) for n in range(10)]
    negs = change.get("negatives", 2)
    for n in range(1, 1 + negs):
        k = 2 * n - 1
        sample[k] = sl.Item(f"o{k}/r", sample[k].stratum, "L2", "negative", False)
    if "repo" in change:
        sample[1] = sl.Item(sample[0].repo, sample[1].stratum, "L9", "negative", False)
    if change.get("drop_new_rule"):
        sample[0] = sl.Item(sample[0].repo, sample[0].stratum, "L0001", "positive", False)
    assert sl.dev2_acceptable(sample, pop) is ok


def test_dev2_stratum_without_positives_is_refused() -> None:
    pop = [it for it in _dev2_pop() if not (it.stratum == "go" and it.polarity == "positive")]
    with pytest.raises(sl.SampleError, match="stratum go has no positive label"):
        sl.draw(pop, SEED, profile="dev2")


def test_dev2_forces_the_one_positive_of_each_stratum() -> None:
    items = []
    for s in sl.STRATA:
        items.append(sl.Item(f"{s}-p/r", s, "L0001", "positive", False))
        items += [sl.Item(f"{s}-n{k}/r", s, "L0001", "negative", False) for k in range(9)]
    for seed in ("1" * 40, "2" * 40, SEED):
        _, sample = sl.draw(items, seed, profile="dev2")
        assert sorted(it.repo for it in sample if it.polarity == "positive") == sorted(
            f"{s}-p/r" for s in sl.STRATA
        )


def test_unknown_profile_is_refused() -> None:
    with pytest.raises(sl.SampleError, match="unknown profile"):
        sl.draw(_dev2_pop(), SEED, profile="dev3", max_attempts=10)


def test_cli_set_flag_reads_the_named_set(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    seen = []
    lab = {"file": "a.py", "line_start": 3, "line_end": 4, "anchor": "x", "kind": "k", "rule": "D2"}
    pop = [
        sl.Item(i.repo, i.stratum, i.id, i.polarity, i.new_rule, lab, "c" * 40) for i in _dev2_pop()
    ]
    monkeypatch.setattr(sl, "load_population", lambda path: seen.append(path) or pop)
    assert sl.main(["--set", "dev2", "--seed", SEED]) == 0
    assert seen == [sl.SETS["dev2"]] and seen[0].name == "dev2"
    assert capsys.readouterr().out.count("\n    https://github.com/") == 10
