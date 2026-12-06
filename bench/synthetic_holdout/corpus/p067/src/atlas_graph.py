from langchain.agents import create_agent as make_agent
from langchain.tools import tool

DEFAULT_REGION = "drift"

RETRY_LIMIT = 5


@tool
def geocode_address(target: str) -> str:
    """Geocode address."""
    return f"geocode_address: {target}"


@tool
def lookup_vendor(target: str) -> str:
    """Lookup vendor."""
    return f"lookup_vendor: {target}"


@tool
def measure_latency(target: str) -> str:
    """Measure latency."""
    return f"measure_latency: {target}"



atlas_graph = make_agent(model="openai:gpt-6.2-sol", tools=[geocode_address, lookup_vendor, measure_latency], system_prompt="You run atlas.")
