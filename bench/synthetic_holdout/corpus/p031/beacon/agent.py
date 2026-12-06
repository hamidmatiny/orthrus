from google.adk.agents import LlmAgent

def _slug(text: str) -> str:
    return text.strip().lower().replace(' ', '-')

LOG_FORMAT = "%(asctime)s %(levelname)s %(message)s"


def fetch_shipment(target: str) -> str:
    """Fetch shipment."""
    return f"fetch_shipment: {target}"


def translate_text(target: str) -> str:
    """Translate text."""
    return f"translate_text: {target}"



root_agent = LlmAgent(
    name="beacon",
    model="gemini-3.5-pro",
    instruction="Help with beacon.",
    tools=[fetch_shipment, translate_text],
)
