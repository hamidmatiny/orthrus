from pydantic_ai import Agent, RunContext


ion = Agent("openai:gpt-5.4-mini", system_prompt="Assist with ion.")


@ion.tool
def schedule_visit(ctx: RunContext[None], target: str) -> str:
    return target
