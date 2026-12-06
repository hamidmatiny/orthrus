from agents import Agent, function_tool


@function_tool
def fake_lookup(order_id: str) -> str:
    return "shipped"


def test_agent_has_tools() -> None:
    agent = Agent(name="support-test", instructions="test", tools=[fake_lookup])
    assert agent.tools
