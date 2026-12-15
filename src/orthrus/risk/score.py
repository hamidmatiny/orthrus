"""The risk score, exactly as BUILD_PROMPT §6 writes it (ADR-0029).

    B = 1 - prod_c (1 - w_c x_c)
    R = 100 * min(1, B * A * (1 - eta H) * (1 + omega (1 - O)))

Exact ``Fraction`` arithmetic throughout, so the score is byte-identical on every machine (§0.7).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction as F
from typing import Any

from orthrus.policy.loader import PolicySet

CLASSES = ("cloud", "exec", "fs_write", "msg", "net", "pay", "secrets")  # sorted (§0.7)
HIGH_IMPACT = frozenset({"exec", "secrets", "msg", "pay", "cloud"})
BANDS = ("low", "medium", "high", "critical")


@dataclass(frozen=True)
class Weights:
    w: Mapping[str, F]
    x: Mapping[str, F]  # evidence -> value: possible, confirmed
    a: Mapping[str, F]  # autonomy -> value
    eta: F
    omega: F
    bands: tuple[F, F, F]  # medium, high, critical thresholds

    @classmethod
    def from_policy(cls, policy: PolicySet) -> Weights:
        v = {str(e["id"]): F(str(e["value"])) for e in policy.get("risk/weights.yaml").entries}
        return cls(
            w={c: v[f"w.{c}"] for c in CLASSES},
            x={"possible": v["x.possible"], "confirmed": v["x.confirmed"]},
            a={k: v[f"a.{k}"] for k in ("interactive", "triggered", "continuous")},
            eta=v["eta"],
            omega=v["omega"],
            bands=(v["band.medium"], v["band.high"], v["band.critical"]),
        )


def breadth(x: Mapping[str, F], w: Mapping[str, F]) -> F:
    prod = F(1)
    for c in sorted(w):  # deterministic order
        prod *= F(1) - w[c] * x.get(c, F(0))
    return F(1) - prod


def risk(x: Mapping[str, F], w: Mapping[str, F], a: F, h: int, o: int, eta: F, omega: F) -> F:
    raw = breadth(x, w) * a * (F(1) - eta * h) * (F(1) + omega * (1 - o))
    return F(100) * min(F(1), raw)


def band(score: F, thresholds: tuple[F, F, F]) -> str:
    return BANDS[sum(1 for t in thresholds if score >= t)]


def decimal_1dp(score: F) -> str:
    """One decimal place, rounded half to even (ADR-0029 O3)."""
    tenths = round(score * 10)
    return f"{tenths // 10}.{tenths % 10}"


def frac(value: F) -> str:
    return str(value)  # "3/4", "1", "0"


@dataclass(frozen=True)
class Factors:
    x: Mapping[str, F]
    a: F
    h: int
    o: int
    unclassified_tools: int


def gated_tools(gates: Sequence[str]) -> tuple[set[str], bool]:
    """Tool names behind a gate, and whether an agent-wide gate (``<sig>:*``) exists."""
    names = {g.split(":", 1)[1] for g in gates if ":" in g}
    return names - {"*"}, "*" in names


def factors(agent: Mapping[str, Any], weights: Weights) -> Factors:
    """x_c, A, H and O for one inventory agent record (ADR-0029 O4 to O6)."""
    gated, agent_wide = gated_tools(agent["hitl"]["gates"])
    x: dict[str, F] = {}
    exposed: set[str] = set()  # high-impact classes held by at least one ungated tool
    unclassified = 0
    for tool in agent["tools"]:
        classes = tool["permission_classes"]
        if not classes:
            unclassified += 1
        is_gated = tool["name"] in gated or (agent_wide and tool["source"] == "function")
        for p in classes:
            value = weights.x[p["evidence"]]
            x[p["class"]] = max(x.get(p["class"], F(0)), value)
            if p["class"] in HIGH_IMPACT and not is_gated:
                exposed.add(p["class"])
    return Factors(
        x=x,
        a=weights.a[agent["autonomy"]],
        h=0 if exposed else 1,
        o=0 if agent["owner"]["source"] == "none" else 1,
        unclassified_tools=unclassified,
    )


def score_agent(agent: Mapping[str, Any], weights: Weights) -> tuple[F, Factors]:
    f = factors(agent, weights)
    return risk(f.x, weights.w, f.a, f.h, f.o, weights.eta, weights.omega), f
