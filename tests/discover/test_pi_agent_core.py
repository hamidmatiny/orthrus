"""ADR-0043 F11b: a pi-agent-core Agent with tools in initialState.tools is a K1 agent."""

from __future__ import annotations

from tests.discover.helpers import k1

PI = """\
import { Agent } from "@earendil-works/pi-agent-core";

export function makeAgent(model: unknown) {
  return new Agent({
    initialState: {
      systemPrompt: "You help with orders.",
      model,
      tools: [lookupOrder, refund],
    },
  });
}
"""


def test_a_pi_agent_with_tools_is_an_agent() -> None:
    [f] = k1("src/agent.ts", PI)
    assert (f.framework, f.signature, f.line_start) == ("custom", "ts-pi-agent-core", 4)
    assert [t.name for t in f.tools] == ["lookupOrder", "refund"]


def test_shorthand_tools_count() -> None:
    src = PI.replace("tools: [lookupOrder, refund],", "tools,")
    [f] = k1("src/agent.ts", src)
    assert [t.name for t in f.tools] == ["tools"]


def test_a_pi_agent_without_tools_is_not_an_agent() -> None:
    assert k1("src/agent.ts", PI.replace("      tools: [lookupOrder, refund],\n", "")) == []


def test_an_agent_class_from_another_package_is_not_a_pi_agent() -> None:
    """A package whose name only starts with the listed one is another package."""
    src = PI.replace("@earendil-works/pi-agent-core", "@earendil-works/pi-agent-core-legacy")
    assert k1("src/agent.ts", src) == []


def test_a_local_class_named_agent_is_not_a_pi_agent() -> None:
    """A relative import is the project's own module, inside no listed package."""
    src = PI.replace("@earendil-works/pi-agent-core", "./local-agent")
    assert k1("src/agent.ts", src) == []
