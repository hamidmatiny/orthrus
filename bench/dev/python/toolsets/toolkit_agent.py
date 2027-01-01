"""Research agent over the research_kit toolkit's tools."""

from pydantic_ai import Agent

from research_kit import toolkit

researcher = Agent(
    "openai:gpt-4o",
    instructions="Research the question with the toolkit.",
    tools=[*toolkit.get_tools()],
)

if __name__ == "__main__":
    print(researcher.run_sync("Who maintains the parser?").output)
