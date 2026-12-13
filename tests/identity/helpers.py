"""Shared fixtures for the identity tests: a tiny repository, ephemeral keys, trust files.

Every key here is generated fresh in the test run and lives only in memory or under pytest's
``tmp_path``; no private key is ever committed (ADR-0025 O5).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from orthrus.discover.static.scan import scan
from orthrus.identity.keys import TrustedKey, key_id, parse_trust, trust_entry
from orthrus.identity.manifest import manifest_of, observed_agents
from tests.discover.helpers import policy, write_tree

AS_OF = "2026-12-13"
SECRET = "ghp_S4CANARYdoNotEmit0123456789"
MCP = {
    "mcpServers": {
        "github": {
            "command": "npx",
            "args": ["-y", "@modelcontextprotocol/server-github"],
            "env": {"GITHUB_TOKEN": SECRET},
        }
    }
}
AGENT_PY = "from agents import Agent\nsupport = Agent(name='support', tools=[lookup])\n"


def make_repo(root: Path, mcp: dict[str, Any] | None = None, agent_py: str = AGENT_PY) -> Path:
    return write_tree(
        root, {".cursor/mcp.json": json.dumps(mcp or MCP, indent=2), "app/agent.py": agent_py}
    )


def observed(root: Path) -> dict[str, dict[str, Any]]:
    p = policy()
    return observed_agents(scan(root, p), p, "local", AS_OF)


def manifest_for(root: Path, name: str) -> dict[str, Any]:
    agents = observed(root)
    return manifest_of(next(a for a in agents.values() if a["name"] == name))


def trust_doc(
    *keys: Ed25519PrivateKey, not_before: str = "2026-01-01", not_after: str = "2027-12-31"
) -> dict[str, Any]:
    return {
        "schema_version": "1",
        "keys": [
            trust_entry(k.public_key(), f"key-{i}", not_before, not_after)
            for i, k in enumerate(keys)
        ],
    }


def trusted(*keys: Ed25519PrivateKey, **window: str) -> dict[str, TrustedKey]:
    return parse_trust(trust_doc(*keys, **window))


def kid(key: Ed25519PrivateKey) -> str:
    return key_id(key.public_key())
