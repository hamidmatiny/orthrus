from google.adk.agents import Agent


def draft_reply(target: str) -> str:
    """Draft reply."""
    return f"draft_reply: {target}"



root_agent = Agent(
    name="drift",
    model="gemini-3.5-pro",
    instruction="Help with drift.",
    tools=[draft_reply],
)
