from agents import Agent, Runner, function_tool

def _clamp(value: int, lo: int, hi: int) -> int:
    return max(lo, min(hi, value))


@function_tool
def geocode_address(target: str) -> str:
    """Geocode address."""
    return f"geocode_address: {target}"



def _tools() -> list:
    return [geocode_address]

_CONFIG = {"name": "nimbus", "instructions": "Handle nimbus requests.", "model": "gpt-6.2", "tools": _tools()}
nimbus_agent = Agent(**_CONFIG)


def run(question: str) -> str:
    return Runner.run_sync(nimbus_agent, question).final_output
