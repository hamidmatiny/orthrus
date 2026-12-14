"""Structured output through tool calling, written in one function: the schema is the only bound
tool and a validation error goes back as a ToolMessage. No tool is ever run."""

from langchain_core.messages import HumanMessage, ToolMessage
from pydantic import BaseModel, ValidationError


class Address(BaseModel):
    street: str
    city: str
    postcode: str


def parse_address(chat, text: str) -> Address | None:
    bound = chat.bind_tools([Address], tool_choice="Address")
    messages = [HumanMessage(content=text)]
    for _ in range(3):
        reply = bound.invoke(messages)
        if not reply.tool_calls:
            continue
        call = reply.tool_calls[0]
        try:
            return Address(**call["args"])
        except ValidationError as exc:
            messages = [*messages, reply, ToolMessage(content=str(exc), tool_call_id=call["id"])]
    return None
