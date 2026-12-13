"""CycloneDX 1.7 export of the canonical inventory (ADR-0023).

A pure function of the canonical inventory document: agents become services, tools nested
services, models ``machine-learning-model`` components and frameworks ``framework`` components.
ORTHRUS fields travel as ``orthrus:`` properties. Every array is sorted and the document is
serialised as JCS, so the same inventory always gives the same bytes (§0.7).
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from typing import Any

from orthrus.report.canonical_json import canonicalize

JSON = dict[str, Any]
SPEC_VERSION = "1.7"


def serial_number(inventory_bytes: bytes) -> str:
    """UUIDv8 (RFC 9562) from the SHA-256 of the canonical inventory (ADR-0023 O3)."""
    h = bytearray(hashlib.sha256(inventory_bytes).digest()[:16])
    h[6] = (h[6] & 0x0F) | 0x80  # version 8
    h[8] = (h[8] & 0x3F) | 0x80  # variant 10xx
    x = h.hex()
    return f"urn:uuid:{x[:8]}-{x[8:12]}-{x[12:16]}-{x[16:20]}-{x[20:]}"


def _props(pairs: list[tuple[str, str]]) -> list[JSON]:
    return [{"name": n, "value": v} for n, v in sorted(set(pairs))]


def model_ref(provider: str, model_id: str) -> str:
    return f"orthrus:model:{provider}:{model_id}"


def framework_ref(name: str) -> str:
    return f"orthrus:framework:{name}"


def tool_ref(agent_id: str, source: str, name: str) -> str:
    return f"{agent_id}#tool/{source}/{name}"


def _location(loc: Mapping[str, Any]) -> str:
    if "file" in loc:
        return f"{loc['file']}#L{loc['line_start']}-L{loc['line_end']}"
    return f"runtime:{loc['log_source']}"


def _has_model(model: Mapping[str, str]) -> bool:
    return not (model["provider"] == "unknown" and model["model_id"] == "unknown")


def _service(agent: Mapping[str, Any]) -> JSON:
    p: list[tuple[str, str]] = [
        ("orthrus:kind", agent["kind"]),
        ("orthrus:origin", agent["origin"]),
        ("orthrus:autonomy", agent["autonomy"]),
        ("orthrus:owner", agent["owner"]["value"]),
        ("orthrus:owner_source", agent["owner"]["source"]),
        ("orthrus:model_provider", agent["model"]["provider"]),
        ("orthrus:model_id", agent["model"]["model_id"]),
        (
            "orthrus:inline_secret_present",
            "true" if any(c["inline_secret_present"] for c in agent["credentials"]) else "false",
        ),
    ]
    p += [("orthrus:hitl_gate", g) for g in agent["hitl"]["gates"]]
    p += [("orthrus:location", _location(loc)) for loc in agent["locations"]]
    p += [("orthrus:credential_ref", f"{c['ref_kind']}:{c['ref']}") for c in agent["credentials"]]
    if fw := agent["framework"]:
        p.append(("orthrus:framework", fw["name"]))
        if fw["version_constraint"]:
            p.append(("orthrus:framework_version_constraint", fw["version_constraint"]))
    if risk := agent["risk"]:
        p += [("orthrus:risk_score", risk["score"]), ("orthrus:risk_band", risk["band"])]
    if man := agent["manifest"]:
        p += [("orthrus:manifest_ref", man["ref"]), ("orthrus:manifest_status", man["status"])]
    service: JSON = {"bom-ref": agent["id"], "name": agent["name"], "properties": _props(p)}
    if agent["description"]:
        service["description"] = agent["description"]
    tools = {(t["source"], t["name"]): t for t in agent["tools"]}
    if tools:
        service["services"] = [
            {
                "bom-ref": tool_ref(agent["id"], src, name),
                "name": name,
                "properties": _props(
                    [("orthrus:tool_source", src)]
                    + [
                        ("orthrus:permission_class", f"{pc['class']}:{pc['evidence']}")
                        for pc in t["permission_classes"]
                    ]
                ),
            }
            for (src, name), t in sorted(tools.items())
        ]
    return service


def to_cyclonedx(inventory: Mapping[str, Any], tool_name: str = "orthrus") -> JSON:
    """The CycloneDX 1.7 document for a canonical inventory document."""
    agents = sorted(inventory["agents"], key=lambda a: a["id"])
    components: dict[str, JSON] = {}
    depends: dict[str, set[str]] = {}
    for a in agents:
        deps: set[str] = set()
        if _has_model(a["model"]):
            ref = model_ref(a["model"]["provider"], a["model"]["model_id"])
            components[ref] = {
                "type": "machine-learning-model",
                "bom-ref": ref,
                "group": a["model"]["provider"],
                "name": a["model"]["model_id"],
            }
            deps.add(ref)
        if fw := a["framework"]:
            ref = framework_ref(fw["name"])
            components[ref] = {"type": "framework", "bom-ref": ref, "name": fw["name"]}
            deps.add(ref)
        depends[a["id"]] = deps
        for t in a["tools"]:
            depends[tool_ref(a["id"], t["source"], t["name"])] = set()
    for ref in components:
        depends[ref] = set()
    meta_props = [(f"orthrus:policy:{k}", v) for k, v in inventory["policy_versions"].items()]
    bom_props = [("orthrus:skipped", f"{s['reason']}:{s['path']}") for s in inventory["skipped"]]
    doc: JSON = {
        "bomFormat": "CycloneDX",
        "specVersion": SPEC_VERSION,
        "serialNumber": serial_number(canonicalize(dict(inventory))),
        "version": 1,
        "metadata": {
            "timestamp": f"{inventory['as_of']}T00:00:00Z",
            "tools": {
                "components": [
                    {
                        "type": "application",
                        "name": tool_name,
                        "version": inventory["tool_version"],
                    }
                ]
            },
            "properties": _props(meta_props),
        },
        "components": [components[k] for k in sorted(components)],
        "services": [_service(a) for a in agents],
        "dependencies": [
            {"ref": ref, "dependsOn": sorted(deps)} for ref, deps in sorted(depends.items())
        ],
    }
    if bom_props:
        doc["properties"] = _props(bom_props)
    return doc


def to_cyclonedx_bytes(inventory: Mapping[str, Any]) -> bytes:
    return canonicalize(to_cyclonedx(inventory))
