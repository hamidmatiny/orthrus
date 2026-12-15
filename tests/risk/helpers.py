"""Shared helpers for risk tests."""

from __future__ import annotations

from functools import cache
from typing import Any

from orthrus.policy.loader import PolicySet, load_policy
from orthrus.risk.score import Weights
from tests.conftest import REPO


@cache
def policy() -> PolicySet:
    return load_policy(REPO / "policy")


@cache
def weights() -> Weights:
    return Weights.from_policy(policy())


def tool(name: str, *perms: tuple[str, str], source: str = "function") -> dict[str, Any]:
    return {
        "name": name,
        "source": source,
        "permission_classes": [{"class": c, "evidence": e} for c, e in perms],
    }


def agent(
    tools: list[dict[str, Any]],
    autonomy: str = "interactive",
    gates: tuple[str, ...] = (),
    owner: str = "none",
) -> dict[str, Any]:
    return {
        "tools": tools,
        "autonomy": autonomy,
        "hitl": {"gates": list(gates)},
        "owner": {"value": "@acme/x" if owner != "none" else "unresolved", "source": owner},
    }
