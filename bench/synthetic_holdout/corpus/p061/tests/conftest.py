import pytest
from agents import Agent, function_tool


@function_tool
def reserve_slot(x: str) -> str:
    return x


@pytest.fixture
def zephyr_agent():
    return Agent(name="zephyr-under-test", instructions="t", tools=[reserve_slot])
