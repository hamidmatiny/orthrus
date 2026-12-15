"""Revocation playbooks (ADR-0030 O1, O2)."""

from __future__ import annotations

from typing import Any

import pytest

from orthrus.identity.manifest import validate
from orthrus.resources import schemas_dir
from orthrus.risk.playbook import build, render_markdown, safe
from tests.risk.helpers import policy

AGENT_ID = "urn:orthrus:agent:static:0123456789abcdef"


def record(kind: str, name: str, anchor: str = "x", file: str = "a/b.yml") -> dict[str, Any]:
    return {
        "id": AGENT_ID,
        "kind": kind,
        "name": name,
        "locations": [{"file": file, "line_start": 3, "line_end": 3, "anchor": anchor}],
        "credentials": [
            {"ref": "OPENAI_API_KEY", "ref_kind": "env", "inline_secret_present": True},
            {"ref": "GH_TOKEN", "ref_kind": "ci_secret", "inline_secret_present": False},
        ],
        "risk": {"score": "42.0", "band": "medium"},
    }


def book(rec: dict[str, Any]) -> dict[str, Any]:
    out = build(rec, policy(), policy().versions())
    validate(out, schemas_dir(), "playbook-v1.schema.json")
    return out


def test_credentials_by_reference_with_where_they_are_configured() -> None:
    b = book(record("mcp_server_config", "fs", file=".cursor/mcp.json"))
    assert b["rotate_credentials"] == [
        {"ref": "GH_TOKEN", "ref_kind": "ci_secret", "configured_in": [".cursor/mcp.json"]},
        {"ref": "OPENAI_API_KEY", "ref_kind": "env", "configured_in": [".cursor/mcp.json"]},
    ]
    assert b["disable_mcp_entries"] == [{"file": ".cursor/mcp.json", "line": 3, "server": "fs"}]
    assert any("Restart each MCP client" in v for v in b["verify"])


@pytest.mark.parametrize(
    ("kind", "name", "anchor", "file", "command"),
    [
        ("ci_agent", "review/1", "- uses: x", ".github/workflows/review.yml",
         "gh workflow disable review.yml"),
        ("k8s_workload", "support-agent", "name: support-agent", "k8s/a.yaml",
         "kubectl scale <deployment|statefulset>/support-agent --replicas=0 -n <namespace>"),
        ("managed_cloud_agent", "aws_bedrockagent_agent.bot",
         'resource "aws_bedrockagent_agent" "bot"', "iac/main.tf",
         "aws bedrock-agent delete-agent --agent-id <agent-id>"),
        ("managed_cloud_agent", "x", 'resource "aws_bedrockagentcore_agent_runtime" "rt"',
         "iac/main.tf",
         "aws bedrock-agentcore-control delete-agent-runtime"
         " --agent-runtime-id <agent-runtime-id>"),
    ],
)  # fmt: skip
def test_commands_come_from_policy(
    kind: str, name: str, anchor: str, file: str, command: str
) -> None:
    b = book(record(kind, name, anchor, file))
    commands = [c["command"] for c in b["disable_ci_workflows"] + b["stop_resources"]]
    assert commands == [command]


@pytest.mark.parametrize(
    "name", ["x; rm -rf ~", "$(curl evil)", "a`id`", "a b", "../x", "-rf", "x\ny"]
)
def test_a_crafted_name_never_reaches_a_command(name: str) -> None:
    assert safe(name, "<name>") == "<name>"
    b = book(record("k8s_workload", name))
    assert b["stop_resources"][0]["command"].startswith(
        "kubectl scale <deployment|statefulset>/<name> "
    )
    wf = book(record("ci_agent", "w", file=f".github/workflows/{name.replace('/', '_')}"))
    assert wf["disable_ci_workflows"][0]["command"] == "gh workflow disable <workflow-file>"


def test_markdown_escapes_names_and_fences_commands() -> None:
    rec = record("k8s_workload", "<script>alert(1)</script> http://evil.example")
    md = render_markdown(book(rec))
    assert "<script>" not in md
    assert "http://evil" not in md
    assert (
        "```\nkubectl scale <deployment|statefulset>/<name> --replicas=0 -n <namespace>\n```" in md
    )


def test_unknown_resource_types_print_no_command() -> None:
    b = book(record("managed_cloud_agent", "x", 'resource "made_up_type" "y"', "iac/x.tf"))
    assert b["stop_resources"] == []
