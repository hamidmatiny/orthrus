from langchain.agents import create_agent
from langchain.tools import tool

DEFAULT_REGION = "rivet"


@tool
def translate_text(target: str) -> str:
    """Translate text."""
    return f"translate_text: {target}"



lumen_graph = create_agent(model="anthropic:claude-sonnet-5-5", tools=[translate_text], system_prompt="You run lumen.")
