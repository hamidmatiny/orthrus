from llama_index.core.agent.workflow import ReActAgent
from llama_index.llms.openai import OpenAI

DEFAULT_REGION = "garnet"

def _clamp(value: int, lo: int, hi: int) -> int:
    return max(lo, min(hi, value))

RETRY_LIMIT = 3


def reserve_slot(target: str) -> str:
    """Reserve slot."""
    return f"reserve_slot: {target}"


def geocode_address(target: str) -> str:
    """Geocode address."""
    return f"geocode_address: {target}"



def make_xenon():
    llm = OpenAI(model="gpt-6.2-sol")
    return ReActAgent(tools=[reserve_slot, geocode_address], llm=llm, system_prompt="xenon helper")
