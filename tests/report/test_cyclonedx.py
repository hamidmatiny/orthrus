"""CycloneDX 1.7 export (ADR-0023 O2, O3): mapping, determinism, schema validity."""

from __future__ import annotations

import re

from orthrus.model.agent import Inventory
from orthrus.report.canonical_json import canonicalize
from orthrus.report.cyclonedx import framework_ref, model_ref, serial_number, to_cyclonedx
from orthrus.report.schemas import validate_cyclonedx
from tests.report.fixtures import report_inventory
from tests.sample_inventory import sample_inventory


def _bom() -> dict:
    return to_cyclonedx(report_inventory().to_dict())


def _props(obj: dict, name: str) -> list[str]:
    return [p["value"] for p in obj.get("properties", []) if p["name"] == name]


def test_valid_against_the_official_schema() -> None:
    validate_cyclonedx(_bom())
    empty = Inventory(tool_version="0.5.0", as_of="2026-12-13", policy_versions={})
    validate_cyclonedx(to_cyclonedx(empty.to_dict()))


def test_header_is_cyclonedx_1_7_dated_from_as_of() -> None:
    bom = _bom()
    assert (bom["bomFormat"], bom["specVersion"], bom["version"]) == ("CycloneDX", "1.7", 1)
    assert bom["metadata"]["timestamp"] == "2026-12-06T00:00:00Z"
    tool = bom["metadata"]["tools"]["components"][0]
    assert (tool["type"], tool["name"], tool["version"]) == ("application", "orthrus", "0.1.0.dev0")
    assert _props(bom["metadata"], "orthrus:policy:limits.yaml") == ["2026.12.06-1"]


def test_serial_is_a_uuidv8_derived_from_the_inventory() -> None:
    doc = report_inventory().to_dict()
    serial = to_cyclonedx(doc)["serialNumber"]
    assert re.fullmatch(
        r"urn:uuid:[0-9a-f]{8}-[0-9a-f]{4}-8[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}", serial
    )
    assert serial == serial_number(canonicalize(doc))
    other = sample_inventory().to_dict()
    assert to_cyclonedx(other)["serialNumber"] != serial


def test_each_agent_is_a_service_with_its_fields_as_properties() -> None:
    bom = _bom()
    inv = report_inventory()
    assert [s["bom-ref"] for s in bom["services"]] == sorted(a.id for a in inv.agents)
    triage = next(s for s in bom["services"] if s["name"] == "triage")
    assert triage["description"] == "Routes support tickets."
    assert _props(triage, "orthrus:kind") == ["framework_agent"]
    assert _props(triage, "orthrus:hitl_gate") == ["escalation", "refund_approval"]
    assert _props(triage, "orthrus:location") == [
        "runtime:squid:proxy-1",
        "src/alt.py#L3-L3",
        "src/triage.py#L40-L47",
    ]
    assert _props(triage, "orthrus:credential_ref") == ["env:OPENAI_API_KEY"]
    assert _props(triage, "orthrus:risk_band") == ["medium"]
    assert _props(triage, "orthrus:framework_version_constraint") == [">=0.20"]
    assert _props(triage, "orthrus:manifest_status") == ["unverified"]


def test_tools_are_nested_services_with_permission_classes() -> None:
    mcp = next(s for s in _bom()["services"] if s["name"] == "filesystem")
    assert _props(mcp, "orthrus:inline_secret_present") == ["true"]
    names = [t["name"] for t in mcp["services"]]
    assert names == ["read_file", "write_file"]
    write = mcp["services"][1]
    assert write["bom-ref"] == f"{mcp['bom-ref']}#tool/mcp_server/write_file"
    assert _props(write, "orthrus:permission_class") == ["exec:possible", "fs_write:confirmed"]


def test_models_and_frameworks_are_components_and_dependencies() -> None:
    bom = _bom()
    refs = [c["bom-ref"] for c in bom["components"]]
    assert refs == sorted(
        [
            model_ref("anthropic", "claude-sonnet-4"),
            model_ref("openai", "unknown"),
            framework_ref("langchain"),
            framework_ref("openai-agents"),
        ]
    )
    model = next(c for c in bom["components"] if c["bom-ref"] == model_ref("openai", "unknown"))
    assert (model["type"], model["group"]) == ("machine-learning-model", "openai")
    deps = {d["ref"]: d["dependsOn"] for d in bom["dependencies"]}
    triage = next(s["bom-ref"] for s in bom["services"] if s["name"] == "triage")
    assert deps[triage] == [framework_ref("openai-agents"), model_ref("openai", "unknown")]
    every = set(refs) | {s["bom-ref"] for s in bom["services"]}
    every |= {t["bom-ref"] for s in bom["services"] for t in s.get("services", [])}
    assert set(deps) == every


def test_an_agent_with_no_known_model_has_no_model_component() -> None:
    bom = _bom()
    mcp = next(s["bom-ref"] for s in bom["services"] if s["name"] == "filesystem")
    assert next(d for d in bom["dependencies"] if d["ref"] == mcp)["dependsOn"] == []


def test_skipped_files_and_no_anchor_text() -> None:
    bom = _bom()
    assert _props(bom, "orthrus:skipped") == [
        "file larger than max_file_bytes:src/big.py",
        "safety limit exceeded: max_json_depth:vendor/deep.json",
    ]
    assert b'Agent(name=\\"triage\\"' not in canonicalize(bom)
