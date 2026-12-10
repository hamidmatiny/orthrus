"""Inventory model and schema round-trips (ADR-0006, schemas/inventory-v1.schema.json)."""

from __future__ import annotations

import copy
import json
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from orthrus.model.agent import Agent, Inventory
from orthrus.model.ids import agent_id
from tests.conftest import REPO
from tests.sample_inventory import sample_inventory

SCHEMA = json.loads((REPO / "schemas" / "inventory-v1.schema.json").read_text(encoding="utf-8"))
VALIDATOR = Draft202012Validator(SCHEMA, format_checker=Draft202012Validator.FORMAT_CHECKER)


def _errors(doc: dict[str, Any]) -> list[str]:
    return [e.message for e in VALIDATOR.iter_errors(doc)]


def test_schema_is_valid_draft_2020_12() -> None:
    Draft202012Validator.check_schema(SCHEMA)


def test_sample_inventory_validates() -> None:
    assert _errors(sample_inventory().to_dict()) == []


def test_round_trip_dict_model_dict() -> None:
    doc = sample_inventory().to_dict()
    assert Inventory.from_dict(doc).to_dict() == doc


def test_round_trip_through_canonical_json() -> None:
    inv = sample_inventory()
    parsed = json.loads(inv.to_canonical_bytes())
    assert Inventory.from_dict(parsed).to_canonical_bytes() == inv.to_canonical_bytes()


def test_agent_round_trip() -> None:
    for agent in sample_inventory().agents:
        assert Agent.from_dict(agent.to_dict()).to_dict() == agent.to_dict()


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (("agents", 0, "kind"), "chatbot"),
        (("agents", 0, "locations", 0, "file"), "../outside.py"),
        (("agents", 0, "locations", 0, "file"), "/abs/path.py"),
        (("agents", 0, "locations", 0, "line_start"), 1.5),
        (("agents", 0, "risk"), {"score": "12.34", "band": "low"}),
        (("agents", 0, "credentials", 0, "inline_secret_present"), "no"),
        (("agents", 0, "id"), "agent-1"),
        (("schema_version",), "2"),
    ],
    ids=[
        "kind-enum-M26",
        "file-parent-M27",
        "file-absolute-M27",
        "line-integer-M28",
        "risk-score-pattern-M29",
        "inline-secret-boolean-M30",
        "id-pattern-M31",
        "schema-version-const-M32",
    ],
)
def test_schema_rejects_bad_values(path: tuple[Any, ...], value: Any) -> None:
    doc = copy.deepcopy(sample_inventory().to_dict())
    target: Any = doc
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    assert _errors(doc)


def test_schema_rejects_unknown_fields() -> None:
    doc = sample_inventory().to_dict()
    doc["agents"][0]["secret_value"] = "x"
    assert _errors(doc)


def test_agent_id_is_stable_and_ignores_line_numbers() -> None:
    a = agent_id("acme", "framework_agent", "acme/app", "src/agent.py", "triage")
    assert a == agent_id("acme", "framework_agent", "acme/app", "src/agent.py", "triage")
    assert a.startswith("urn:orthrus:agent:acme:") and len(a.rsplit(":", 1)[1]) == 16


@pytest.mark.parametrize("field", range(4))
def test_agent_id_changes_with_each_identity_field(field: int) -> None:
    base = ["framework_agent", "acme/app", "src/agent.py", "triage"]
    changed = list(base)
    changed[field] += "x"
    assert agent_id("acme", *base) != agent_id("acme", *changed)


@pytest.mark.parametrize("scope", ["", "Acme", "a b", "-x", "a" * 64])
def test_agent_id_rejects_bad_scope(scope: str) -> None:
    with pytest.raises(ValueError):
        agent_id(scope, "framework_agent", "r", "p", "n")


def test_duplicate_agent_ids_rejected() -> None:
    agent = sample_inventory().agents[0]
    with pytest.raises(ValueError, match="duplicate"):
        Inventory(tool_version="t", as_of="2026-12-06", policy_versions={}, agents=(agent, agent))


def test_schema_requires_the_skipped_section() -> None:
    """ADR-0011 O5: every inventory says which files the scan did not read, even when none."""
    doc = sample_inventory().to_dict()
    del doc["skipped"]
    assert list(Draft202012Validator(SCHEMA).iter_errors(doc))
