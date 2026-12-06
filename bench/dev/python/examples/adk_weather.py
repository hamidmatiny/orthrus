"""Example: a weather agent with Google ADK."""

from google.adk.agents import Agent


def get_weather(city: str) -> dict:
    """Returns the current weather for a city."""
    return {"city": city, "forecast": "sunny"}


root_agent = Agent(
    name="weather_agent",
    model="gemini-3.5-flash",
    instruction="Answer weather questions using the get_weather tool.",
    tools=[get_weather],
)
