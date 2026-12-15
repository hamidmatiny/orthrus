"""The risk score: §6's formula with the ADR-0029 weights, factors and bands."""

from __future__ import annotations

from fractions import Fraction as F

import pytest

from orthrus.risk.score import band, breadth, decimal_1dp, factors, risk, score_agent
from tests.risk.helpers import agent, tool, weights


def test_policy_weights_are_the_adr_values() -> None:
    w = weights()
    assert dict(w.w) == {
        "cloud": 1, "exec": 1, "fs_write": F(1, 2), "msg": F(1, 2), "net": F(1, 4), "pay": 1,
        "secrets": F(3, 4),
    }  # fmt: skip
    assert (w.eta, w.omega, w.bands) == (F(1, 2), F(1, 4), (25, 50, 75))
    assert dict(w.a) == {"interactive": F(1, 4), "triggered": F(1, 2), "continuous": 1}
    assert dict(w.x) == {"possible": F(1, 2), "confirmed": 1}


def test_known_answers() -> None:
    w = weights().w
    # B = 1 - (1 - 1/2)(1 - 1/8)(1 - 1/4): possible exec, possible net, possible fs_write
    x = {"exec": F(1, 2), "net": F(1, 2), "fs_write": F(1, 2)}
    assert breadth(x, w) == 1 - F(1, 2) * F(7, 8) * F(3, 4) == F(43, 64)
    assert risk(x, w, F(1, 2), 0, 0, F(1, 2), F(1, 4)) == 100 * F(43, 64) * F(1, 2) * F(5, 4)
    assert risk({"exec": F(1)}, w, F(1), 0, 0, F(1, 2), F(1, 4)) == 100  # capped at 1
    assert risk({"exec": F(1)}, w, F(1), 1, 1, F(1, 2), F(1, 4)) == 50


@pytest.mark.parametrize(
    ("score", "expected"),
    [(F(0), "low"), (F(2499, 100), "low"), (F(25), "medium"), (F(4999, 100), "medium"),
     (F(50), "high"), (F(7499, 100), "high"), (F(75), "critical"), (F(100), "critical")],
)  # fmt: skip
def test_bands_use_the_exact_score(score: F, expected: str) -> None:
    assert band(score, weights().bands) == expected


@pytest.mark.parametrize(
    ("score", "text"),
    [(F(0), "0.0"), (F(3125, 100), "31.2"), (F(3135, 100), "31.4"), (F(1, 3), "0.3"),
     (F(9999, 100), "100.0"), (F(100), "100.0"), (F(4199, 100), "42.0")],
)  # fmt: skip
def test_one_decimal_rounded_half_to_even(score: F, text: str) -> None:
    assert decimal_1dp(score) == text


def test_evidence_is_the_strongest_over_tools() -> None:
    f = factors(agent([tool("a", ("net", "possible")), tool("b", ("net", "confirmed"))]), weights())
    assert dict(f.x) == {"net": 1}


def test_unclassified_tools_are_counted_and_add_nothing() -> None:
    f = factors(agent([tool("mystery"), tool("x", ("net", "possible"))]), weights())
    assert (f.unclassified_tools, dict(f.x)) == (1, {"net": F(1, 2)})


def test_h_is_vacuously_one_without_high_impact_classes() -> None:
    assert factors(agent([tool("a", ("net", "confirmed"))]), weights()).h == 1
    assert factors(agent([]), weights()).h == 1


def test_h_needs_every_high_impact_tool_gated() -> None:
    tools = [tool("run", ("exec", "confirmed")), tool("pay", ("pay", "possible"))]
    assert factors(agent(tools, gates=("sig:run",)), weights()).h == 0
    assert factors(agent(tools, gates=("sig:run", "sig:pay")), weights()).h == 1
    # A low-impact class on an ungated tool does not matter.
    tools.append(tool("look", ("net", "confirmed")))
    assert factors(agent(tools, gates=("sig:run", "sig:pay")), weights()).h == 1


def test_an_agent_wide_gate_covers_function_tools_only() -> None:
    tools = [tool("run", ("exec", "confirmed"))]
    assert factors(agent(tools, gates=("sig:*",)), weights()).h == 1
    builtin = [tool("shell", ("exec", "possible"), source="builtin")]
    assert factors(agent(builtin, gates=("sig:*",)), weights()).h == 0


def test_autonomy_and_owner_factors() -> None:
    f = factors(agent([], autonomy="continuous", owner="codeowners"), weights())
    assert (f.a, f.o) == (1, 1)
    assert factors(agent([]), weights()).o == 0


def test_score_agent_combines_the_factors() -> None:
    a = agent([tool("run", ("exec", "confirmed"))])  # interactive, ungated, unowned
    value, _ = score_agent(a, weights())
    assert value == 100 * F(1, 4) * F(5, 4) == F(125, 4)
