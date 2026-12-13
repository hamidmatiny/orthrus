"""Inventories for the export and report tests (ADR-0023, ADR-0024).

``report_inventory`` covers every risk band, an unscored agent, a runtime-only agent and a path
that needs percent-encoding. ``hostile_inventory`` carries the S6 strings in every field a
report shows. ``diff_pair`` is an old and a new inventory with one of each kind of change.
"""

from __future__ import annotations

from dataclasses import replace

from orthrus.model.agent import (
    Agent,
    Credential,
    Framework,
    Inventory,
    Model,
    PermissionClass,
    Risk,
    RuntimeLocation,
    StaticLocation,
    Tool,
)
from orthrus.model.ids import agent_id
from tests.sample_inventory import sample_agents, sample_inventory

HOSTILE = '<script>alert("x")</script> \'q\' "dq" javascript:alert(1) https://evil.example/p'


def _agent(kind: str, name: str, path: str, band: str | None, **kw: object) -> Agent:
    return Agent(
        id=agent_id("acme", kind, "acme/app", path, name),
        kind=kind,
        origin="internal",
        name=name,
        locations=(StaticLocation(path, 5, 7, f"{name}("),),
        risk=Risk({"low": "10.0", "medium": "40.0", "high": "70.0", "critical": "95.0"}[band], band)
        if band
        else None,
        **kw,  # type: ignore[arg-type]
    )


def extra_agents() -> list[Agent]:
    return [
        _agent(
            "ci_agent",
            "review",
            ".github/workflows/review.yml",
            "high",
            credentials=(Credential("secrets.ANTHROPIC_API_KEY", "ci_secret"),),
        ),
        _agent("k8s_workload", "worker", "deploy/worker deploy.yaml", "critical"),
        _agent(
            "framework_agent",
            "helper",
            "src/helper.py",
            "low",
            framework=Framework("langchain"),
            model=Model("anthropic", "claude-sonnet-4"),
            tools=(Tool("search", "function", (PermissionClass("net", "possible"),)),),
        ),
        Agent(
            id=agent_id("acme", "runtime_observed", "proxy-1", "", "10.0.0.7"),
            kind="runtime_observed",
            origin="unknown",
            name="10.0.0.7",
            locations=(
                RuntimeLocation("squid:proxy-1", "2026-12-01T00:00:00Z", "2026-12-02T00:00:00Z"),
            ),
            model=Model("openai", "unknown"),
        ),
    ]


def report_inventory() -> Inventory:
    base = sample_inventory()
    return replace(base, agents=(*base.agents, *extra_agents()))


def hostile_inventory() -> Inventory:
    agent = Agent(
        id=agent_id("acme", "framework_agent", "acme/app", "src/x.py", HOSTILE),
        kind="framework_agent",
        origin="internal",
        name=HOSTILE,
        description=HOSTILE,
        locations=(StaticLocation(f"src/{HOSTILE}.py", 1, 2, HOSTILE),),
        framework=Framework(HOSTILE, HOSTILE),
        model=Model(HOSTILE, HOSTILE),
        tools=(Tool(HOSTILE, "function", (PermissionClass("exec", "confirmed"),)),),
        credentials=(Credential(HOSTILE, "env"),),
        hitl_gates=(HOSTILE,),
    )
    base = sample_inventory()
    return replace(base, agents=(agent,), policy_versions={HOSTILE: HOSTILE})


def diff_pair() -> tuple[Inventory, Inventory]:
    """Old and new: one agent removed, one added, one with a permission change and a move."""
    old = report_inventory()
    agents = {a.name: a for a in old.agents}
    triage, mcp = sample_agents()
    write_file = next(t for t in mcp.tools if t.name == "write_file")
    tools = (
        *(
            replace(t, permission_classes=(PermissionClass("fs_write", "confirmed"),))
            if t is write_file
            else t
            for t in mcp.tools
        ),
        Tool("delete_file", "mcp_server", (PermissionClass("fs_write", "possible"),)),
    )
    changed_mcp = replace(mcp, tools=tools)
    moved_triage = replace(
        triage,
        locations=tuple(
            replace(loc, line_start=loc.line_start + 3, line_end=loc.line_end + 3)
            if isinstance(loc, StaticLocation)
            else loc
            for loc in triage.locations
        ),
    )
    kept = [a for n, a in agents.items() if n not in ("worker", "triage", "filesystem")]
    added = _agent("ci_agent", "nightly", ".github/workflows/nightly.yml", None)
    new = replace(
        old,
        as_of="2026-12-13",
        agents=(*kept, moved_triage, changed_mcp, added),
        policy_versions={**old.policy_versions, "limits.yaml": "2026.12.13-1"},
    )
    return old, new
