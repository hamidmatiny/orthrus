from agents import Agent, Runner, function_tool

RETRY_LIMIT = 3

def _clamp(value: int, lo: int, hi: int) -> int:
    return max(lo, min(hi, value))


@function_tool
def lookup_vendor(target: str) -> str:
    """Lookup vendor."""
    return f"lookup_vendor: {target}"



def _tools() -> list:
    return [lookup_vendor]

fjord_agent = Agent(
    name="fjord",
    instructions="Handle fjord requests.",
    model="gpt-6.2-sol",
    tools=_tools(),
)


def run(question: str) -> str:
    return Runner.run_sync(fjord_agent, question).final_output
