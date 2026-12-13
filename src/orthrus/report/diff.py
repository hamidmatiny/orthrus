"""``orthrus diff``: added, removed and changed agents, and permission changes (ADR-0024 O4, O5).

Both inputs are untrusted files: each is read under the size cap, parsed by ``load_json`` (depth
guard, duplicate keys refused) and validated against the inventory schema before any comparison.
The agent ID is the join key; the output is sorted and serialised as JCS.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from orthrus.errors import UsageError
from orthrus.report.canonical_json import canonicalize
from orthrus.report.text import md_escape
from orthrus.safety.limits import Limits, check_file_size, load_json

JSON = dict[str, Any]
Perm = tuple[str, str, str, str]  # tool, source, class, evidence


def read_inventory(path: Path, limits: Limits, schema_path: Path) -> JSON:
    from orthrus.discover.static.scan import validate_inventory

    if not path.is_file():
        raise UsageError(f"not a file: {path}")
    check_file_size(path.stat().st_size, limits)
    with path.open("rb") as fh:
        data = fh.read(limits.max_file_bytes + 1)
    doc = load_json(data, limits)
    validate_inventory(doc, schema_path)
    if not isinstance(doc, dict):  # pragma: no cover - the schema requires an object
        raise UsageError(f"not an inventory: {path}")
    return doc


def permissions(agent: Mapping[str, Any]) -> set[Perm]:
    return {
        (t["name"], t["source"], p["class"], p["evidence"])
        for t in agent["tools"]
        for p in t["permission_classes"]
    }


def _perm(p: Perm) -> JSON:
    return {"tool": p[0], "source": p[1], "class": p[2], "evidence": p[3]}


def _brief(agent: Mapping[str, Any]) -> JSON:
    return {"id": agent["id"], "kind": agent["kind"], "name": agent["name"]}


def _side(doc: Mapping[str, Any]) -> JSON:
    return {
        "as_of": doc["as_of"],
        "tool_version": doc["tool_version"],
        "policy_versions": dict(doc["policy_versions"]),
    }


def diff(old: Mapping[str, Any], new: Mapping[str, Any]) -> JSON:
    a = {x["id"]: x for x in old["agents"]}
    b = {x["id"]: x for x in new["agents"]}
    changed = []
    for aid in sorted(a.keys() & b.keys()):
        before, after = a[aid], b[aid]
        fields = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
        if not fields:
            continue
        pa, pb = permissions(before), permissions(after)
        changed.append(
            {
                **_brief(after),
                "fields": fields,
                "permissions": {
                    "added": [_perm(p) for p in sorted(pb - pa)],
                    "removed": [_perm(p) for p in sorted(pa - pb)],
                },
            }
        )
    pv_old, pv_new = old["policy_versions"], new["policy_versions"]
    policy_changes = [
        {"path": k, "old": pv_old.get(k), "new": pv_new.get(k)}
        for k in sorted(pv_old.keys() | pv_new.keys())
        if pv_old.get(k) != pv_new.get(k)
    ]
    added = [_brief(b[i]) for i in sorted(b.keys() - a.keys())]
    removed = [_brief(a[i]) for i in sorted(a.keys() - b.keys())]
    perm_changes = sum(
        len(c["permissions"]["added"]) + len(c["permissions"]["removed"]) for c in changed
    )
    return {
        "schema_version": "1",
        "old": _side(old),
        "new": _side(new),
        "policy_changes": policy_changes,
        "added": added,
        "removed": removed,
        "changed": changed,
        "summary": {
            "added": len(added),
            "removed": len(removed),
            "changed": len(changed),
            "permission_changes": perm_changes,
        },
    }


def diff_bytes(d: Mapping[str, Any]) -> bytes:
    return canonicalize(dict(d))


def render_diff_markdown(d: Mapping[str, Any]) -> str:
    e = md_escape
    s = d["summary"]
    out = [
        "# ORTHRUS inventory diff",
        "",
        f"Old: as of {e(d['old']['as_of'])}, ORTHRUS {e(d['old']['tool_version'])}. "
        f"New: as of {e(d['new']['as_of'])}, ORTHRUS {e(d['new']['tool_version'])}.",
        "",
        f"Added: {s['added']}. Removed: {s['removed']}. Changed: {s['changed']}. "
        f"Permission changes: {s['permission_changes']}.",
        "",
    ]

    def agents(title: str, rows: list[JSON]) -> None:
        out.extend([f"## {title}", ""])
        if not rows:
            out.extend(["None.", ""])
            return
        out.extend(["| Name | Kind | ID |", "| --- | --- | --- |"])
        out.extend(f"| {e(r['name'])} | {e(r['kind'])} | {e(r['id'])} |" for r in rows)
        out.append("")

    agents("Added agents", d["added"])
    agents("Removed agents", d["removed"])
    out.extend(["## Changed agents", ""])
    if not d["changed"]:
        out.extend(["None.", ""])
    for c in d["changed"]:
        out.extend(
            [
                f"### {e(c['name'])} ({e(c['kind'])})",
                "",
                f"ID {e(c['id'])}. Fields changed: {', '.join(e(f) for f in c['fields'])}.",
                "",
            ]
        )
        for verb in ("added", "removed"):
            for p in c["permissions"][verb]:
                out.append(
                    f"- Permission {verb}: {e(p['class'])} ({e(p['evidence'])}) on tool "
                    f"{e(p['tool'])} \\[{e(p['source'])}\\]"
                )
        if c["permissions"]["added"] or c["permissions"]["removed"]:
            out.append("")
    out.extend(["## Policy version changes", ""])
    if not d["policy_changes"]:
        out.extend(["None.", ""])
    for p in d["policy_changes"]:
        out.append(f"- {e(p['path'])}: {e(str(p['old']))} to {e(str(p['new']))}")
    if d["policy_changes"]:
        out.append("")
    return "\n".join(out)
