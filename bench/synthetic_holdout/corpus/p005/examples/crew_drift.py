import crewai as cw
from crewai.tools import tool

def _clamp(value: int, lo: int, hi: int) -> int:
    return max(lo, min(hi, value))


@tool("archive_thread")
def archive_thread(target: str) -> str:
    """Archive thread."""
    return target


def build_drift():
    return cw.Agent(
        role="Drift analyst",
        goal="Resolve drift tickets",
        backstory="Experienced and careful.",
        tools=[archive_thread],
        llm="anthropic/claude-sonnet-5-5",
    )
