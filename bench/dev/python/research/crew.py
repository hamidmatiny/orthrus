from crewai import Agent, Crew, Task
from crewai.tools import tool


@tool("web_search")
def web_search(query: str) -> str:
    """Search the web and return the top results."""
    return "results for " + query


researcher = Agent(
    role="Senior researcher",
    goal="Find recent sources on {topic}",
    backstory="You dig up primary sources and summarise them.",
    tools=[web_search],
    llm="anthropic/claude-sonnet-5-5",
)

writer = Agent(
    role="Writer",
    goal="Turn research notes into a short brief",
    backstory="You write plainly.",
    llm="anthropic/claude-sonnet-5-5",
)

research = Task(description="Research {topic}", expected_output="Notes", agent=researcher)
brief = Task(description="Write the brief", expected_output="A brief", agent=writer)

crew = Crew(agents=[researcher, writer], tasks=[research, brief])

if __name__ == "__main__":
    print(crew.kickoff(inputs={"topic": "grid storage"}))
