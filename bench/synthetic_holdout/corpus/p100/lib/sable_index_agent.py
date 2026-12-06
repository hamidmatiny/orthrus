from llama_index.core.agent.workflow import ReActAgent
from llama_index.llms.openai import OpenAI

DEFAULT_REGION = "sable"


def lookup_vendor(target: str) -> str:
    """Lookup vendor."""
    return f"lookup_vendor: {target}"


def draft_reply(target: str) -> str:
    """Draft reply."""
    return f"draft_reply: {target}"



def make_sable():
    llm = OpenAI(model="gpt-5.4-mini")
    return ReActAgent(tools=[lookup_vendor, draft_reply], llm=llm, system_prompt="sable helper")
