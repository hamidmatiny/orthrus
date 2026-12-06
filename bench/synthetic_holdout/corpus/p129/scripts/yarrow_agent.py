from agents import Agent as Worker
from agents import Runner, function_tool

RETRY_LIMIT = 4

def _clamp(value: int, lo: int, hi: int) -> int:
    return max(lo, min(hi, value))

DEFAULT_REGION = "prism"


@function_tool
def list_assets(target: str) -> str:
    """List assets."""
    return f"list_assets: {target}"


@function_tool
def convert_units(target: str) -> str:
    """Convert units."""
    return f"convert_units: {target}"



def _tools() -> list:
    return [list_assets, convert_units]

yarrow_agent = Worker(
    name="yarrow",
    instructions="Handle yarrow requests.",
    model="gpt-5.4-mini",
    tools=_tools(),
)


def run(question: str) -> str:
    return Runner.run_sync(yarrow_agent, question).final_output
