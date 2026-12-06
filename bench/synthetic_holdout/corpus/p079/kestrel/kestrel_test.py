import pytest
from agents import Agent, function_tool


@function_tool
def rotate_key(x: str) -> str:
    return x


@pytest.fixture
def kestrel_agent():
    return Agent(name="kestrel-under-test", instructions="t", tools=[rotate_key])
