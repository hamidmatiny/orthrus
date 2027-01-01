"""Chat helpers with no tools: they answer from the model alone."""

from agents import Agent

echo = Agent(name="echo", instructions="Repeat the user's text politely.", tools=list())

rephrase = Agent(name="rephrase", instructions="Rephrase the user's text.", tools=[])
