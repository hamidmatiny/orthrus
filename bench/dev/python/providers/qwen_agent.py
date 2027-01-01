"""ADR-0050 fixture: a LangChain agent on Qwen through Alibaba Model Studio's OpenAI-compatible endpoint."""

from langchain.agents import create_agent
from langchain.tools import tool
from langchain_openai import ChatOpenAI


@tool
def find_invoice(number: str) -> str:
    """Return an invoice's status."""
    return f"invoice {number}: paid"


model = ChatOpenAI(
    base_url="https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
    model="qwen-plus",
)

invoice_agent = create_agent(model=model, tools=[find_invoice])
