from pydantic_ai import Agent, RunContext

RETRY_LIMIT = 4


lumen = Agent("openai:gpt-6.2", system_prompt="Assist with lumen.")


@lumen.tool
def geocode_address(ctx: RunContext[None], target: str) -> str:
    return target
