"""The report view: one ordered, defanged projection of the canonical inventory (ADR-0024).

HTML and Markdown render the same view, so both reports show the same facts in the same order.
Every string here has been through ``defang``; escaping for the output format happens later
(Jinja2 autoescape for HTML, ``md_escape`` for Markdown).
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from typing import Any

from orthrus.report.text import defang

JSON = dict[str, Any]


def _loc(loc: Mapping[str, Any]) -> str:
    if "file" in loc:
        return f"{loc['file']}:{loc['line_start']}-{loc['line_end']}"
    return f"runtime {loc['log_source']} ({loc['first_seen']} to {loc['last_seen']})"


def _tool(t: Mapping[str, Any]) -> str:
    perms = ", ".join(f"{p['class']} ({p['evidence']})" for p in t["permission_classes"])
    return f"{t['name']} [{t['source']}]" + (f": {perms}" if perms else "")


def _credential(c: Mapping[str, Any]) -> str:
    flag = "; literal secret present (value not shown)" if c["inline_secret_present"] else ""
    return f"{c['ref']} ({c['ref_kind']}){flag}"


def _agent(a: Mapping[str, Any]) -> JSON:
    fw = a["framework"]
    risk = a["risk"]
    man = a["manifest"]
    raw: JSON = {
        "id": a["id"],
        "name": a["name"],
        "kind": a["kind"],
        "origin": a["origin"],
        "description": a["description"],
        "framework": (
            f"{fw['name']} {fw['version_constraint'] or ''}".strip() if fw else "none declared"
        ),
        "model": f"{a['model']['provider']} / {a['model']['model_id']}",
        "tools": [_tool(t) for t in a["tools"]],
        "credentials": [_credential(c) for c in a["credentials"]],
        "locations": [_loc(loc) for loc in a["locations"]],
        "anchors": [loc["anchor"] for loc in a["locations"] if "file" in loc],
        "autonomy": a["autonomy"],
        "hitl": ", ".join(a["hitl"]["gates"]) or "none found",
        "owner": f"{a['owner']['value']} ({a['owner']['source']})",
        "risk": f"{risk['band']} ({risk['score']})" if risk else "not scored",
        "manifest": f"{man['ref']} ({man['status']})" if man else "none",
    }
    return {k: _clean(v) for k, v in raw.items()}


def _clean(v: Any) -> Any:
    if isinstance(v, str):
        return defang(v)
    return [defang(x) for x in v]


def build_view(inventory: Mapping[str, Any]) -> JSON:
    agents = sorted(inventory["agents"], key=lambda a: a["id"])
    counts = Counter(a["kind"] for a in agents)
    return {
        "tool_version": defang(inventory["tool_version"]),
        "as_of": defang(inventory["as_of"]),
        "policy_versions": [
            (defang(k), defang(v)) for k, v in sorted(inventory["policy_versions"].items())
        ],
        "counts": sorted(counts.items()),
        "total": len(agents),
        "agents": [_agent(a) for a in agents],
        "skipped": [
            (defang(s["path"]), defang(s["reason"]))
            for s in sorted(inventory["skipped"], key=lambda s: (s["path"], s["reason"]))
        ],
    }
