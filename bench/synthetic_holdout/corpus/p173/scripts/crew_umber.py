import crewai as cw
from crewai.tools import tool

LOG_FORMAT = "%(asctime)s %(levelname)s %(message)s"


@tool("reserve_slot")
def reserve_slot(target: str) -> str:
    """Reserve slot."""
    return target


def build_umber():
    return cw.Agent(
        role="Umber analyst",
        goal="Resolve umber tickets",
        backstory="Experienced and careful.",
        tools=[reserve_slot],
        llm="anthropic/claude-opus-5-5",
    )
