import asyncio

from llama_index.core.agent.workflow import FunctionAgent
from llama_index.llms.openai import OpenAI


def multiply(a: float, b: float) -> float:
    """Multiply two numbers."""
    return a * b


def search_docs(query: str) -> str:
    """Search internal documentation."""
    return "doc hits for " + query


agent = FunctionAgent(
    tools=[multiply, search_docs],
    llm=OpenAI(model="gpt-6.2-sol"),
    system_prompt="You answer questions about our product docs.",
)


async def main() -> None:
    print(await agent.run("How many seats does the team plan include, times 3?"))


if __name__ == "__main__":
    asyncio.run(main())
