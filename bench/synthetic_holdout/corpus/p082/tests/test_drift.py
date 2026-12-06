import pytest
from agents import Agent, function_tool


@function_tool
def lookup_vendor(x: str) -> str:
    return x


@pytest.fixture
def drift_agent():
    return Agent(name="drift-under-test", instructions="t", tools=[lookup_vendor])
