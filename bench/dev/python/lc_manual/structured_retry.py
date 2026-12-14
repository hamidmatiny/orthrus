"""Structured output through tool calling: the schema is offered as the only tool, bound in a
helper, and a validation error is sent back for a retry. No tool is ever run."""

from langchain_core.messages import HumanMessage, ToolMessage
from pydantic import BaseModel, ValidationError


class Invoice(BaseModel):
    number: str
    total_cents: int


def _ask(chat, schemas, messages):
    runnable = chat.bind_tools(schemas, tool_choice="Invoice")
    return runnable.invoke(messages)


def _with_error(messages, reply, call, detail):
    return [*messages, reply, ToolMessage(content=detail, tool_call_id=call["id"])]


def extract_invoice(chat, text: str) -> Invoice | None:
    messages = [HumanMessage(content=text)]
    for _ in range(3):
        reply = _ask(chat, [Invoice], messages)
        if not reply.tool_calls:
            continue
        call = reply.tool_calls[0]
        try:
            return Invoice(**call["args"])
        except ValidationError as exc:
            messages = _with_error(messages, reply, call, str(exc))
    return None
