"""A fixed sample inventory used by model, golden and determinism tests.

Agents and their collections are deliberately built out of order so tests catch any
missing sort in serialisation.
"""

from __future__ import annotations

from orthrus.model.agent import (
    Agent,
    Credential,
    Framework,
    Inventory,
    ManifestRef,
    Model,
    Owner,
    PermissionClass,
    Risk,
    RuntimeLocation,
    Skipped,
    StaticLocation,
    Tool,
)
from orthrus.model.ids import agent_id


def sample_agents() -> list[Agent]:
    mcp = Agent(
        id=agent_id("acme", "mcp_server_config", "acme/app", ".cursor/mcp.json", "filesystem"),
        kind="mcp_server_config",
        origin="acquired",
        name="filesystem",
        locations=(StaticLocation(".cursor/mcp.json", 3, 9, '"filesystem": {'),),
        tools=(
            Tool(
                "write_file",
                "mcp_server",
                (PermissionClass("fs_write", "confirmed"), PermissionClass("exec", "possible")),
            ),
            Tool("read_file", "mcp_server"),
        ),
        credentials=(
            Credential("ZZ_TOKEN", "env", inline_secret_present=True),
            Credential("API_KEY", "env"),
        ),
        autonomy="interactive",
    )
    triage = Agent(
        id=agent_id("acme", "framework_agent", "acme/app", "src/triage.py", "triage"),
        kind="framework_agent",
        origin="internal",
        name="triage",
        description="Routes support tickets.",
        locations=(
            RuntimeLocation("squid:proxy-1", "2026-12-01T10:00:00Z", "2026-12-02T10:00:00Z"),
            StaticLocation("src/triage.py", 40, 47, 'Agent(name="triage"'),
            StaticLocation("src/alt.py", 3, 3, "Agent("),
        ),
        framework=Framework("openai-agents", ">=0.20"),
        model=Model("openai", "unknown"),
        tools=(Tool("refund", "function", (PermissionClass("pay", "confirmed"),)),),
        credentials=(Credential("OPENAI_API_KEY", "env"),),
        autonomy="triggered",
        hitl_gates=("refund_approval", "escalation"),
        owner=Owner("@acme/support", "codeowners"),
        manifest=ManifestRef("manifests/triage.json", "unverified"),
        risk=Risk("42.5", "medium"),
    )
    return [triage, mcp]


def sample_inventory() -> Inventory:
    return Inventory(
        tool_version="0.1.0.dev0",
        as_of="2026-12-06",
        policy_versions={
            "surfaces/mcp_clients.yaml": "2026.12.06-1",
            "limits.yaml": "2026.12.06-1",
        },
        agents=tuple(sample_agents()),
        # Out of order on purpose: serialisation must sort them (ADR-0011).
        skipped=(
            Skipped("vendor/deep.json", "safety limit exceeded: max_json_depth"),
            Skipped("src/big.py", "file larger than max_file_bytes"),
        ),
    )
