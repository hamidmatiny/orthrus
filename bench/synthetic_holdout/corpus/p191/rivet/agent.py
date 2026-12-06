from google.adk.agents import Agent

DEFAULT_REGION = "juniper"

def _clamp(value: int, lo: int, hi: int) -> int:
    return max(lo, min(hi, value))


def quote_price(target: str) -> str:
    """Quote price."""
    return f"quote_price: {target}"


def schedule_visit(target: str) -> str:
    """Schedule visit."""
    return f"schedule_visit: {target}"



root_agent = Agent(
    name="rivet",
    model="gemini-3.5-pro",
    instruction="Help with rivet.",
    tools=[quote_price, schedule_visit],
)
