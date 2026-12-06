from langchain.agents import create_agent
from langchain.tools import tool

def _clamp(value: int, lo: int, hi: int) -> int:
    return max(lo, min(hi, value))


@tool
def fetch_shipment(target: str) -> str:
    """Fetch shipment."""
    return f"fetch_shipment: {target}"


@tool
def reserve_slot(target: str) -> str:
    """Reserve slot."""
    return f"reserve_slot: {target}"



sable_graph = create_agent(model="anthropic:claude-sonnet-5-5", tools=[fetch_shipment, reserve_slot], system_prompt="You run sable.")
