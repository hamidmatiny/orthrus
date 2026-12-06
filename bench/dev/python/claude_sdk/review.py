import asyncio

from claude_agent_sdk import ClaudeAgentOptions, query


async def review(path: str) -> None:
    options = ClaudeAgentOptions(
        system_prompt="Review the code for security issues.",
        allowed_tools=["Read", "Grep", "Glob"],
    )
    async for message in query(prompt=f"Review {path}", options=options):
        print(message)


if __name__ == "__main__":
    asyncio.run(review("src/"))
