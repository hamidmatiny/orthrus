import asyncio

from agents import Agent, Runner, function_tool


@function_tool
def count_open_issues() -> int:
    """Count open issues in the tracker."""
    return 17


reporter = Agent(
    name="nightly-reporter",
    instructions="Write a short status report.",
    tools=[count_open_issues],
)

if __name__ == "__main__":
    print(asyncio.run(Runner.run(reporter, "Write tonight's report")).final_output)
