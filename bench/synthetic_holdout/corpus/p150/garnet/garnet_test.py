import pytest
from agents import Agent, function_tool


@function_tool
def measure_latency(x: str) -> str:
    return x


@pytest.fixture
def garnet_agent():
    return Agent(name="garnet-under-test", instructions="t", tools=[measure_latency])
