from google.adk.agents import LlmAgent


def reserve_slot(target: str) -> str:
    """Reserve slot."""
    return f"reserve_slot: {target}"



root_agent = LlmAgent(
    name="juniper",
    model="gemini-3.5-pro",
    instruction="Help with juniper.",
    tools=[reserve_slot],
)
