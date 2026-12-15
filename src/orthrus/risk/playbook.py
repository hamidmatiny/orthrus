"""Revocation playbooks, built from one inventory record (BUILD_PROMPT §6; ADR-0030 O1, O2).

A playbook names credentials by reference only (the inventory never holds a value, S1). Every
command is policy text; a value from the scanned repository is put into a command only if it is a
plain name, so a crafted name cannot turn a printed command into a different shell command.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from pathlib import PurePosixPath
from typing import Any

from orthrus.policy.loader import PolicySet
from orthrus.report.text import md_escape

_SAFE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,252}$")
_RESOURCE = re.compile(r'^resource\s+"([a-z0-9_]+)"')
VERIFY_ALWAYS = (
    "Scan again and check that the agent's entries are gone or disabled: `orthrus scan`, then "
    "`orthrus diff` against the inventory this playbook came from.",
    "Check the provider's audit log for use of each rotated credential after the rotation time.",
)
VERIFY_MCP = "Restart each MCP client named above: a running client may keep a started server."


def safe(value: str, placeholder: str) -> str:
    """``value`` if it is a plain name, else the placeholder (never shell metacharacters)."""
    return value if _SAFE.match(value) else placeholder


def _files(agent: Mapping[str, Any]) -> list[str]:
    return sorted({loc["file"] for loc in agent["locations"] if "file" in loc})


def _static(agent: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    return sorted((loc for loc in agent["locations"] if "file" in loc), key=lambda x: x["file"])


def _actions(policy: PolicySet) -> list[Mapping[str, Any]]:
    return list(policy.get("risk/playbook_actions.yaml").entries)


def _command(entry: Mapping[str, Any], **values: str) -> dict[str, str]:
    command = str(entry["command"])
    for key, value in values.items():
        command = command.replace("{" + key + "}", value)
    return {"action": str(entry["action"]), "command": command, "policy_entry": str(entry["id"])}


def build(
    agent: Mapping[str, Any], policy: PolicySet, versions: Mapping[str, str]
) -> dict[str, Any]:
    """The playbook for one inventory agent record (``schemas/playbook-v1.schema.json``)."""
    actions = _actions(policy)
    files = _files(agent)
    credentials = [
        {"ref": c["ref"], "ref_kind": c["ref_kind"], "configured_in": files}
        for c in sorted(agent["credentials"], key=lambda c: (c["ref"], c["ref_kind"]))
    ]
    mcp = []
    workflows = []
    resources = []
    for loc in _static(agent):
        if agent["kind"] == "mcp_server_config":
            mcp.append({"file": loc["file"], "line": loc["line_start"], "server": agent["name"]})
        elif agent["kind"] == "ci_agent":
            entry = next(e for e in actions if e["applies_to"].get("kind") == "ci_agent")
            workflow = safe(PurePosixPath(loc["file"]).name, "<workflow-file>")
            workflows.append({"file": loc["file"], **_command(entry, workflow=workflow)})
        elif agent["kind"] == "k8s_workload":
            entry = next(e for e in actions if e["applies_to"].get("kind") == "k8s_workload")
            resources.append(
                {
                    "file": loc["file"],
                    "line": loc["line_start"],
                    **_command(entry, name=safe(agent["name"], "<name>")),
                }
            )
        elif agent["kind"] == "managed_cloud_agent":
            m = _RESOURCE.match(loc["anchor"])
            rtype = m.group(1) if m else ""
            cloud: Mapping[str, Any] | None = next(
                (e for e in actions if e["applies_to"].get("resource_type") == rtype), None
            )
            if cloud is not None:
                resources.append(
                    {"file": loc["file"], "line": loc["line_start"], **_command(cloud)}
                )
    verify = list(VERIFY_ALWAYS) + ([VERIFY_MCP] if mcp else [])
    return {
        "schema_version": "1",
        "agent_id": agent["id"],
        "name": agent["name"],
        "kind": agent["kind"],
        "risk": agent["risk"],
        "rotate_credentials": credentials,
        "disable_mcp_entries": mcp,
        "disable_ci_workflows": workflows,
        "stop_resources": resources,
        "verify": verify,
        "notes": [
            "ORTHRUS never runs these commands. Replace each <placeholder> before running one.",
            "Credentials are named by reference; rotate them where they are issued.",
        ],
        "policy_versions": dict(sorted(versions.items())),
    }


def _row(cells: Sequence[str]) -> str:
    return "| " + " | ".join(cells) + " |"


def _code(command: str) -> str:
    """A fenced block that the command cannot close (ADR-0024 O3)."""
    fence = "`" * max(3, max((len(r) for r in re.findall(r"`+", command)), default=0) + 1)
    return f"{fence}\n{command}\n{fence}"


def render_markdown(book: Mapping[str, Any]) -> str:
    risk = book["risk"]
    out = [
        f"# Revocation playbook: {md_escape(book['name'])}",
        "",
        f"Agent `{md_escape(book['agent_id'])}` ({md_escape(book['kind'])}); risk: "
        + (f"{risk['band']} ({risk['score']})" if risk else "not scored")
        + ".",
        "",
    ]
    out += [f"> {md_escape(n)}" for n in book["notes"]] + [""]
    out += ["## Rotate credentials", ""]
    if book["rotate_credentials"]:
        out += [_row(["Reference", "Kind", "Configured in"]), _row(["---"] * 3)]
        out += [
            _row([md_escape(c["ref"]), c["ref_kind"], md_escape(", ".join(c["configured_in"]))])
            for c in book["rotate_credentials"]
        ]
    else:
        out.append("None found in the inventory.")
    out += ["", "## Disable MCP server entries", ""]
    if book["disable_mcp_entries"]:
        out += [
            f"- `{md_escape(m['server'])}` in {md_escape(m['file'])}, line {m['line']}: "
            "`orthrus cutoff --plan` shows the edit; `--apply` makes it for allowlisted files."
            for m in book["disable_mcp_entries"]
        ]
    else:
        out.append("None.")
    out += ["", "## Disable CI workflows", ""]
    for w in book["disable_ci_workflows"]:
        out += [f"{md_escape(w['action'])} ({md_escape(w['file'])}):", "", _code(w["command"]), ""]
    if not book["disable_ci_workflows"]:
        out += ["None.", ""]
    out += ["## Stop workloads and cloud resources", ""]
    for r in book["stop_resources"]:
        out += [
            f"{md_escape(r['action'])} ({md_escape(r['file'])}, line {r['line']}):",
            "",
            _code(r["command"]),
            "",
        ]
    if not book["stop_resources"]:
        out += ["None.", ""]
    out += ["## Verify after the cut-off", ""]
    out += [f"{i}. {v}" for i, v in enumerate(book["verify"], 1)]
    return "\n".join(out) + "\n"
