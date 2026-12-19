"""Markdown for `incident report`, rendered from the ``incident-v1`` document (ADR-0035 O5, O6).

Every string that came from the log is escaped with ``md_escape`` (ADR-0024). Attribute values are
never copied, except the fixed cut-off fields.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from orthrus.report.text import md_escape

FRAMING = (
    "This report is an aid for preparing an incident notice of the kind requested in letters "
    "dated 2026-10-27 (announced 2026-10-28) from three House Democratic ranking members, "
    "Frank Pallone, Jr. (Energy and Commerce), Zoe Lofgren (Science, Space, and Technology) and "
    "Jamie Raskin (Judiciary), to five frontier AI developers. The letters ask to be notified "
    "within 48 hours of discovery of an incident, and no later than 24 hours where a discovered "
    "incident appears to involve critical infrastructure; for that case, run the report with "
    "--window 24h. The letters are a request, not law. This report is an aid, not a filing, "
    "and not a legal assessment. It covers only what the tamper-evident log recorded: an action "
    "that was never logged does not appear here. ORTHRUS is aligned with H.R. 10362 (119th) as "
    "introduced; see docs/bill-alignment.md."
)


def _code(value: object) -> str:
    """Escaped plain text: no code span, where backslash escapes would show literally."""
    return md_escape(str(value)) if value is not None else "-"


def render(doc: Mapping[str, Any]) -> str:
    w = doc["window"]
    v = doc["verification"]
    out = [
        "# ORTHRUS incident report",
        "",
        FRAMING,
        "",
        "## Scope",
        "",
        f"- Log ID: {_code(doc['log_id'])}",
        f"- Window: {_code(w['start'])} to {_code(w['end'])} ({_code(w['hours'])} hours)",
        f"- Baseline: entries before {_code(w['start'])}",
        f"- Tool version: {_code(doc['tool_version'])}",
        "",
        "## Checkpoint verification",
        "",
        f"- Result: **{_code(v['result'])}**",
        f"- Entries: {_code(v['entries'])}; checkpoints: {_code(v['checkpoints'])}",
        f"- Verified through entry: {_code(v['verified_through'])}",
    ]
    if v["failure"] is not None:
        out.append(
            f"- First failure: {_code(v['failure']['class'])} "
            f"at entry {_code(v['failure']['index'])}"
        )
    e = doc["entries"]
    out += [
        f"- Entries scanned: {_code(e['scanned'])}; "
        f"left out after a failure: {_code(e['left_out'])}",
        "",
        "Entries after the last verified checkpoint are in the hash chain but not protected by a "
        'signature; their findings are marked "no" under Checkpointed.',
        "",
        "## Rules",
        "",
        "| Rule | Kind | Severity | Found | Listed |",
        "|---|---|---|---|---|",
    ]
    for r in doc["rules"]:
        out.append(
            f"| {_code(r['rule'])} | {_code(r['kind'])} | {_code(r['severity'])} | "
            f"{_code(r['found'])} | {_code(r['listed'])} |"
        )
    for n in doc["not_run"]:
        out.append(f"\nRule {_code(n['rule'])} was not run: {md_escape(n['why'])}.")
    out += ["", "## Timeline", ""]
    if not doc["findings"]:
        out.append("No findings in the window.")
    else:
        out += [
            "| Time | Entry | Rule | Agent | Action | Target | Checkpointed |",
            "|---|---|---|---|---|---|---|",
        ]
        for f in doc["findings"]:
            x = f["entry"]
            out.append(
                f"| {_code(f['ts'])} | {_code(f['seq'])} | "
                f"{_code(f['rule'])} {_code(f['reason'])} | "
                f"{_code(f['agent_id'])} | {_code(x['action'])} | {_code(x['target'])} | "
                f"{'yes' if x['checkpointed'] else 'no'} |"
            )
    out += ["", "## Affected agents", ""]
    if not doc["affected_agents"]:
        out.append("None.")
    for a in doc["affected_agents"]:
        rules = ", ".join(f"{_code(k)} ({_code(n)})" for k, n in sorted(a["rules"].items()))
        out.append(
            f"- {_code(a['agent_id'])}: {rules}; first {_code(a['first_ts'])}, "
            f"last {_code(a['last_ts'])}"
        )
    out += [
        "",
        "## Log excerpt hashes",
        "",
        "Each hash is SHA-256 over the entry's canonical JSON (RFC 8785), as the hash chain uses "
        "it. A reader holding the log can recompute it.",
        "",
    ]
    if doc["findings"]:
        out += ["| Entry | Entry SHA-256 | Previous head |", "|---|---|---|"]
        seen: set[int] = set()
        for f in doc["findings"]:
            x = f["entry"]
            if x["seq"] in seen:
                continue
            seen.add(x["seq"])
            out.append(f"| {_code(x['seq'])} | {_code(x['entry_sha256'])} | {_code(x['prev'])} |")
    out += ["", "## Cut-off actions", ""]
    if not doc["cutoffs"]:
        out.append("No cut-off was logged in the window.")
    for c in doc["cutoffs"]:
        out.append(
            f"- {_code(c['ts'])} entry {_code(c['seq'])}: {_code(c['operation'])} on "
            f"{_code(c['file'])} for {_code(c['agent_id'])}; before {_code(c['before_sha256'])}, "
            f"after {_code(c['after_sha256'])}"
        )
    out.append("")
    return "\n".join(out)
