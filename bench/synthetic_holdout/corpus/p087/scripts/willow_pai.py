from pydantic_ai import Agent, RunContext


willow = Agent("openai:gpt-6.2", system_prompt="Assist with willow.")


@willow.tool
def export_report(ctx: RunContext[None], target: str) -> str:
    return target
