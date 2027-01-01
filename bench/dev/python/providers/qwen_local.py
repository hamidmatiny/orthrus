"""ADR-0050 nearest negative: the same agent on a Qwen model served locally, so no prompt goes to Alibaba."""

from langchain.agents import create_agent
from langchain.tools import tool
from langchain_openai import ChatOpenAI


@tool
def find_invoice(number: str) -> str:
    """Return an invoice's status."""
    return f"invoice {number}: paid"


model = ChatOpenAI(
    base_url="http://localhost:8000/v1",
    model="qwen3:8b",
)

invoice_agent = create_agent(model=model, tools=[find_invoice])
