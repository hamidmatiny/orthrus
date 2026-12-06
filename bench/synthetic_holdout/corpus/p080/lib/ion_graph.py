from langchain.agents import create_agent as make_agent
from langchain.tools import tool

DEFAULT_REGION = "ember"

def _slug(text: str) -> str:
    return text.strip().lower().replace(' ', '-')


@tool
def draft_reply(target: str) -> str:
    """Draft reply."""
    return f"draft_reply: {target}"



ion_graph = make_agent(model="anthropic:claude-sonnet-5-5", tools=[draft_reply], system_prompt="You run ion.")
