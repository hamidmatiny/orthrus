"""S9: the risk score's properties (BUILD_PROMPT §6, §9; ADR-0029). M11 drops the gate term."""

from __future__ import annotations

from fractions import Fraction as F

from hypothesis import given, settings
from hypothesis import strategies as st

from orthrus.risk.score import CLASSES, risk

SETTINGS = settings(max_examples=300, deadline=None)

evidence = st.sampled_from([F(0), F(1, 2), F(1)])
xs = st.fixed_dictionaries({c: evidence for c in CLASSES})
unit = st.fractions(min_value=0, max_value=1, max_denominator=16)
weights = st.fixed_dictionaries(
    {c: st.fractions(min_value=F(1, 16), max_value=1, max_denominator=16) for c in CLASSES}
)
autonomy = st.sampled_from([F(1, 4), F(1, 2), F(1)])
eta = st.fractions(min_value=0, max_value=F(15, 16), max_denominator=16)
omega = st.fractions(min_value=0, max_value=2, max_denominator=16)
bits = st.sampled_from([0, 1])


@SETTINGS
@given(xs, weights, autonomy, bits, bits, eta, omega, st.sampled_from(CLASSES), evidence)
def test_raising_any_permission_never_lowers_the_score(x, w, a, h, o, e, om, c, more) -> None:  # type: ignore[no-untyped-def]
    raised = {**x, c: max(x[c], more)}
    assert risk(raised, w, a, h, o, e, om) >= risk(x, w, a, h, o, e, om)


@SETTINGS
@given(xs, weights, autonomy, bits, eta, omega)
def test_adding_an_approval_gate_never_raises_the_score(x, w, a, o, e, om) -> None:  # type: ignore[no-untyped-def]
    assert risk(x, w, a, 1, o, e, om) <= risk(x, w, a, 0, o, e, om)


@SETTINGS
@given(xs, weights, autonomy, bits, eta, omega)
def test_resolving_the_owner_never_raises_the_score(x, w, a, h, e, om) -> None:  # type: ignore[no-untyped-def]
    assert risk(x, w, a, h, 1, e, om) <= risk(x, w, a, h, 0, e, om)


@SETTINGS
@given(xs, weights, autonomy, bits, bits, eta, omega)
def test_the_score_stays_between_0_and_100(x, w, a, h, o, e, om) -> None:  # type: ignore[no-untyped-def]
    assert F(0) <= risk(x, w, a, h, o, e, om) <= F(100)


@SETTINGS
@given(weights, autonomy, bits, bits, eta, omega)
def test_no_permissions_scores_zero(w, a, h, o, e, om) -> None:  # type: ignore[no-untyped-def]
    assert risk({}, w, a, h, o, e, om) == 0
    assert risk(dict.fromkeys(CLASSES, F(0)), w, a, h, o, e, om) == 0


@SETTINGS
@given(
    xs,
    weights,
    autonomy,
    bits,
    st.fractions(min_value=F(1, 16), max_value=F(15, 16), max_denominator=16),
    omega,
)
def test_a_gate_damps_by_exactly_one_minus_eta_below_the_cap(x, w, a, o, e, om) -> None:  # type: ignore[no-untyped-def]
    """M11: the gate term is applied, not merely harmless."""
    ungated = risk(x, w, a, 0, o, e, om)
    if F(0) < ungated < F(100):
        assert risk(x, w, a, 1, o, e, om) == ungated * (1 - e)
