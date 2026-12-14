"""Tools are bound in a helper for a structured reply; a name-keyed map of personas (not of the
bound tools) is looked up to pick the system prompt. Validation errors are sent back; no tool
is ever run."""

from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from pydantic import BaseModel, ValidationError


class Reply(BaseModel):
    text: str
    tone: str


def _structured(chat, schemas, messages):
    runnable = chat.bind_tools(schemas, tool_choice="Reply")
    return runnable.invoke(messages)


def respond(chat, personas, persona_name: str, prompt: str) -> Reply | None:
    by_name = {p.name: p for p in personas}
    persona = by_name.get(persona_name)
    messages = [SystemMessage(content=persona.instructions), HumanMessage(content=prompt)]
    for _ in range(3):
        reply = _structured(chat, [Reply], messages)
        if not reply.tool_calls:
            continue
        call = reply.tool_calls[0]
        try:
            return Reply(**call["args"])
        except ValidationError as exc:
            messages = [*messages, reply, ToolMessage(content=str(exc), tool_call_id=call["id"])]
    return None
