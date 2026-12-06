import crewai as cw
from crewai.tools import tool


@tool("measure_latency")
def measure_latency(target: str) -> str:
    """Measure latency."""
    return target


def build_vertex():
    return cw.Agent(
        role="Vertex analyst",
        goal="Resolve vertex tickets",
        backstory="Experienced and careful.",
        tools=[measure_latency],
        llm="anthropic/claude-haiku-5-5",
    )
