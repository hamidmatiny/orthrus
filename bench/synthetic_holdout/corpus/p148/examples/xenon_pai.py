from pydantic_ai import Agent, RunContext

def _slug(text: str) -> str:
    return text.strip().lower().replace(' ', '-')

def _clamp(value: int, lo: int, hi: int) -> int:
    return max(lo, min(hi, value))


xenon = Agent("openai:gpt-6.2", system_prompt="Assist with xenon.")


@xenon.tool
def reserve_slot(ctx: RunContext[None], target: str) -> str:
    return target
