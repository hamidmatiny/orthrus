from pydantic_ai import Agent, RunContext

triage = Agent(
    "openai:gpt-6.2-sol",
    system_prompt="Triage incoming bug reports and file them.",
)


@triage.tool
def file_ticket(ctx: RunContext[None], title: str, severity: str) -> str:
    """File a ticket in the tracker."""
    return f"filed: {title} ({severity})"


if __name__ == "__main__":
    print(triage.run_sync("The export button crashes the app").output)
