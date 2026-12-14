"""One routing call: the model picks a tool name once and the caller branches on it. The tool is
never run and nothing is sent back to the model."""

from langchain_core.messages import HumanMessage


def route(chat, handlers, ticket: str) -> str:
    bound = chat.bind_tools(handlers)
    reply = bound.invoke([HumanMessage(content=ticket)])
    if not reply.tool_calls:
        return "manual"
    return reply.tool_calls[0]["name"]
