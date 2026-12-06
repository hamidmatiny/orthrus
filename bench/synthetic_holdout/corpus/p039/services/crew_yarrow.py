from crewai import Agent, Crew, Task
from crewai.tools import tool


@tool("list_assets")
def list_assets(target: str) -> str:
    """List assets."""
    return target


def build_yarrow():
    return Agent(
        role="Yarrow analyst",
        goal="Resolve yarrow tickets",
        backstory="Experienced and careful.",
        tools=[list_assets],
        llm="anthropic/claude-haiku-5-5",
    )
