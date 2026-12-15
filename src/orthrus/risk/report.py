"""`orthrus risk`: rescore an inventory and explain every factor (ADR-0029 O7)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from orthrus.risk.score import CLASSES, Weights, band, decimal_1dp, frac, score_agent


def risk_report(
    inventory: Mapping[str, Any], weights: Weights, versions: Mapping[str, str], as_of: str
) -> dict[str, Any]:
    agents = []
    for agent in sorted(inventory["agents"], key=lambda a: a["id"]):
        value, f = score_agent(agent, weights)
        agents.append(
            {
                "id": agent["id"],
                "name": agent["name"],
                "kind": agent["kind"],
                "score": decimal_1dp(value),
                "band": band(value, weights.bands),
                "exact": frac(value),
                "factors": {
                    "x": {c: frac(f.x[c]) for c in CLASSES if c in f.x},
                    "A": frac(f.a),
                    "H": f.h,
                    "O": f.o,
                },
                "unclassified_tools": f.unclassified_tools,
            }
        )
    return {
        "schema_version": "1",
        "as_of": as_of,
        "inventory_policy_versions": dict(sorted(inventory["policy_versions"].items())),
        "policy_versions": dict(sorted(versions.items())),
        "agents": agents,
    }


def at_or_above(report: Mapping[str, Any], threshold: str) -> int:
    from orthrus.risk.score import BANDS

    return sum(1 for a in report["agents"] if BANDS.index(a["band"]) >= BANDS.index(threshold))
