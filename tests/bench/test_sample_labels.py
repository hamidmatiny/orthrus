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
