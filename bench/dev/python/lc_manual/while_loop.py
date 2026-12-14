"""A hand-written tool loop over an injected chat model: bind, invoke, run the chosen tools,
send each result back as a ToolMessage, repeat until the model stops asking."""

from langchain_core.messages import HumanMessage, ToolMessage


def answer(chat, tools, question: str, max_rounds: int = 8) -> str:
    bound = chat.bind_tools(tools)
    registry = {t.name: t for t in tools}
    messages = [HumanMessage(content=question)]
    while max_rounds > 0:
        reply = bound.invoke(messages)
        messages.append(reply)
        if not reply.tool_calls:
            return str(reply.content)
        for call in reply.tool_calls:
            output = registry[call["name"]].invoke(call["args"])
            messages.append(ToolMessage(content=str(output), tool_call_id=call["id"]))
        max_rounds -= 1
    return ""
