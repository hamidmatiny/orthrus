from agents import Agent, Runner, function_tool

LOG_FORMAT = "%(asctime)s %(levelname)s %(message)s"


@function_tool
def quote_price(target: str) -> str:
    """Quote price."""
    return f"quote_price: {target}"


@function_tool
def scan_inventory(target: str) -> str:
    """Scan inventory."""
    return f"scan_inventory: {target}"


@function_tool
def translate_text(target: str) -> str:
    """Translate text."""
    return f"translate_text: {target}"



_CONFIG = {"name": "quarry", "instructions": "Handle quarry requests.", "model": "gpt-6.2", "tools": [quote_price, scan_inventory, translate_text]}
quarry_agent = Agent(**_CONFIG)


def run(question: str) -> str:
    return Runner.run_sync(quarry_agent, question).final_output
