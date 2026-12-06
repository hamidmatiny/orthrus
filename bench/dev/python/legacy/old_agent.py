"""Old prototype, kept for reference. Nothing here runs."""

PROMPT_TEMPLATE = """
You can write code like:
    agent = Agent(name="drafter", tools=[send_email])
but you must never run it.
"""

# from agents import Agent, function_tool
#
# @function_tool
# def send_email(to: str, body: str) -> str:
#     ...
#
# drafter = Agent(name="drafter", tools=[send_email], model="gpt-5")


def describe() -> str:
    """Returns a description. Example: Agent(name="x", tools=[y]) builds an agent."""
    return PROMPT_TEMPLATE
