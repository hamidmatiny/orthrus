from strands import Agent, tool


@tool
def word_count(text: str) -> int:
    """Count the words in a text."""
    return len(text.split())


agent = Agent(tools=[word_count], system_prompt="You edit drafts.")

if __name__ == "__main__":
    agent("How long is this sentence?")
