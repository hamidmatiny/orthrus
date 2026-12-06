from llama_index.core.agent.workflow import FunctionAgent
from llama_index.llms.openai import OpenAI

LOG_FORMAT = "%(asctime)s %(levelname)s %(message)s"

def _slug(text: str) -> str:
    return text.strip().lower().replace(' ', '-')


def schedule_visit(target: str) -> str:
    """Schedule visit."""
    return f"schedule_visit: {target}"


def rotate_key(target: str) -> str:
    """Rotate key."""
    return f"rotate_key: {target}"



def make_tundra():
    llm = OpenAI(model="gpt-6.2-sol")
    return FunctionAgent(tools=[schedule_visit, rotate_key], llm=llm, system_prompt="tundra helper")
