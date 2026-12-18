"""`orthrus reconcile`: static inventory against runtime findings (ADR-0034 O1, O2).

A runtime source is linked to inventory agents only through an operator-written source map.
Without a map nothing is matched. Only K6 positives (``findings``) take part; groups below the
threshold do not.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from orthrus.discover.runtime.endpoints import normalise_source
from orthrus.errors import UsageError

SCHEMA_VERSION = "1"

SourceMap = dict[str, tuple[str, ...]]


def build_map(doc: Mapping[str, Any] | None, agent_ids: set[str]) -> SourceMap | None:
    """Normalised source -> sorted agent IDs. Refuses duplicates and unknown IDs (O1)."""
    if doc is None:
        return None
    out: SourceMap = {}
    for entry in doc.get("sources", []):
        source = normalise_source(str(entry["source"]))
        if source in out:
            raise UsageError(f"the source map lists {source!r} more than once")
        agents = tuple(sorted(set(entry["agents"])))
        unknown = [a for a in agents if a not in agent_ids]
        if unknown:
            raise UsageError(f"the source map names agents not in the inventory: {unknown}")
        out[source] = agents
    return out


def _finding_key(f: Mapping[str, Any]) -> tuple[str, int, str, str]:
    return (str(f["file"]), int(f["line"]), str(f["source"]), str(f["endpoint_class"]))


def reconcile(
    inventory: Mapping[str, Any],
    runtime: Mapping[str, Any],
    source_map: SourceMap | None,
    *,
    inputs: Mapping[str, str | None],
    policy_versions: Mapping[str, str],
    tool_version: str,
) -> dict[str, Any]:
    agents = {str(a["id"]): a for a in inventory["agents"]}
    mapping = source_map or {}
    evidence: dict[str, list[Mapping[str, Any]]] = {}
    shadow: dict[str, list[Mapping[str, Any]]] = {}
    for finding in runtime["findings"]:
        source = normalise_source(str(finding["source"]))
        linked = mapping.get(source, ())
        if not linked:
            shadow.setdefault(source, []).append(finding)
            continue
        for agent_id in linked:
            evidence.setdefault(agent_id, []).append(finding)

    def summary(agent_id: str) -> dict[str, Any]:
        a = agents[agent_id]
        return {"agent": agent_id, "name": a["name"], "kind": a["kind"]}

    matched: list[dict[str, Any]] = [
        {
            **summary(agent_id),
            "sources": sorted({normalise_source(str(f["source"])) for f in found}),
            "evidence": sorted(found, key=_finding_key),
        }
        for agent_id, found in sorted(evidence.items())
    ]
    static_only = [summary(agent_id) for agent_id in sorted(agents) if agent_id not in evidence]
    shadow_out: list[dict[str, Any]] = [
        {
            "source": source,
            "endpoint_classes": sorted({str(f["endpoint_class"]) for f in group}),
            "providers": sorted({str(name) for f in group for name in f["providers"]}),
            "evidence": sorted(group, key=_finding_key),
        }
        for source, group in sorted(shadow.items())
    ]
    return {
        "schema_version": SCHEMA_VERSION,
        "tool_version": tool_version,
        "policy_versions": dict(sorted(policy_versions.items())),
        "inputs": dict(sorted(inputs.items())),
        "map_given": source_map is not None,
        "matched": matched,
        "static_only": static_only,
        "shadow": shadow_out,
    }


def agent_ids(inventory: Mapping[str, Any]) -> set[str]:
    return {str(a["id"]) for a in inventory["agents"]}
