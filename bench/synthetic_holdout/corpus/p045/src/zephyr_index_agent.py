from llama_index.core.agent.workflow import FunctionAgent
from llama_index.llms.openai import OpenAI

DEFAULT_REGION = "atlas"

def _clamp(value: int, lo: int, hi: int) -> int:
    return max(lo, min(hi, value))

LOG_FORMAT = "%(asctime)s %(levelname)s %(message)s"


def tag_document(target: str) -> str:
    """Tag document."""
    return f"tag_document: {target}"


def reserve_slot(target: str) -> str:
    """Reserve slot."""
    return f"reserve_slot: {target}"



def make_zephyr():
    llm = OpenAI(model="gpt-6.2-sol")
    return FunctionAgent(tools=[tag_document, reserve_slot], llm=llm, system_prompt="zephyr helper")
