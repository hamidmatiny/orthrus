"""SARIF 2.1.0 export of the canonical inventory (ADR-0023 O4).

One result per agent whose risk band is at or above the threshold. An agent with no risk score
yet is always included, at level ``warning``: unknown risk is not low risk.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from urllib.parse import quote

from orthrus.report.canonical_json import canonicalize

JSON = dict[str, Any]
SCHEMA_URI = (
    "https://docs.oasis-open.org/sarif/sarif/v2.1.0/errata01/os/schemas/sarif-schema-2.1.0.json"
)
KINDS = (
    "ci_agent",
    "framework_agent",
    "k8s_workload",
    "managed_cloud_agent",
    "mcp_server_config",
    "runtime_observed",
    "wellknown_card",
)
BANDS = ("low", "medium", "high", "critical")
LEVEL = {"low": "note", "medium": "warning", "high": "error", "critical": "error"}
UNSCORED_LEVEL = "warning"
MAX_LOCATIONS = 100  # GitHub keeps 100 locations per result (ADR-0023 Sources)
FINGERPRINT = "orthrusAgentId/v1"

_RULE_TEXT = {
    "ci_agent": "A CI job step that runs an AI agent.",
    "framework_agent": "Code that assembles an AI agent with an agent framework or a model SDK.",
    "k8s_workload": "A Kubernetes workload that runs an AI agent.",
    "managed_cloud_agent": "A managed cloud AI agent declared in infrastructure as code.",
    "mcp_server_config": "An MCP server configured for an AI client.",
    "runtime_observed": "AI agent traffic observed at runtime.",
    "wellknown_card": "An AI agent advertised by a well-known card.",
}


def _rule_name(kind: str) -> str:
    return "".join(part.capitalize() for part in kind.split("_"))


def included(agent: Mapping[str, Any], threshold: str) -> bool:
    risk = agent["risk"]
    if risk is None:
        return True
    return BANDS.index(risk["band"]) >= BANDS.index(threshold)


def level(agent: Mapping[str, Any]) -> str:
    risk = agent["risk"]
    return UNSCORED_LEVEL if risk is None else LEVEL[risk["band"]]


def artifact_uri(path: str) -> str:
    """A relative URI reference for a repository path: percent-encoded, ``/`` kept."""
    return quote(path, safe="/")


def _locations(agent: Mapping[str, Any]) -> list[JSON]:
    static = [loc for loc in agent["locations"] if "file" in loc][:MAX_LOCATIONS]
    return [
        {
            "physicalLocation": {
                "artifactLocation": {"uri": artifact_uri(loc["file"]), "uriBaseId": "%SRCROOT%"},
                "region": {"startLine": loc["line_start"], "endLine": loc["line_end"]},
            }
        }
        for loc in static
    ]


def _result(agent: Mapping[str, Any]) -> JSON:
    band = agent["risk"]["band"] if agent["risk"] else "not scored"
    result: JSON = {
        "ruleId": agent["kind"],
        "ruleIndex": KINDS.index(agent["kind"]),
        "level": level(agent),
        "message": {
            "text": f"AI agent '{agent['name']}' ({agent['kind']}) found; risk: {band}.",
        },
        "partialFingerprints": {FINGERPRINT: agent["id"]},
        "properties": {
            "orthrus": {
                "agent_id": agent["id"],
                "kind": agent["kind"],
                "origin": agent["origin"],
                "model_provider": agent["model"]["provider"],
                "model_id": agent["model"]["model_id"],
                "tools": sorted({t["name"] for t in agent["tools"]}),
                "credential_refs": sorted({c["ref"] for c in agent["credentials"]}),
                "risk": agent["risk"],
            }
        },
    }
    if locations := _locations(agent):
        result["locations"] = locations
    return result


def to_sarif(inventory: Mapping[str, Any], threshold: str = "low") -> JSON:
    if threshold not in BANDS:
        raise ValueError(f"unknown risk band {threshold!r}")
    agents = sorted(inventory["agents"], key=lambda a: a["id"])
    rules = [
        {
            "id": kind,
            "name": _rule_name(kind),
            "shortDescription": {"text": _RULE_TEXT[kind]},
            "defaultConfiguration": {"level": "warning"},
        }
        for kind in KINDS
    ]
    return {
        "$schema": SCHEMA_URI,
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "ORTHRUS",
                        "version": inventory["tool_version"],
                        "semanticVersion": inventory["tool_version"],
                        "rules": rules,
                    }
                },
                "results": [_result(a) for a in agents if included(a, threshold)],
                "properties": {
                    "orthrus": {
                        "as_of": inventory["as_of"],
                        "policy_versions": dict(inventory["policy_versions"]),
                        "sarif_threshold": threshold,
                        "skipped": list(inventory["skipped"]),
                    }
                },
            }
        ],
    }


def to_sarif_bytes(inventory: Mapping[str, Any], threshold: str = "low") -> bytes:
    return canonicalize(to_sarif(inventory, threshold))
