"""Tools are bound inside a helper on each turn; the loop dispatches the chosen tool by name
through a map of the same tools and sends the result back."""

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage


def _turn(chat, offered, messages):
    runnable = chat.bind_tools(offered)
    return runnable.invoke(messages)


def _run_chosen(table, name, args):
    chosen = table.get(name)
    if chosen is None:
        return f"no tool named {name}"
    return str(chosen.invoke(args))


def _with_result(messages, reply, call, text):
    return [*messages, reply, ToolMessage(content=text, tool_call_id=call["id"])]


def plan_trip(chat, travel_tools, request: str) -> AIMessage | None:
    table = {t.name: t for t in travel_tools}
    messages = [HumanMessage(content=request)]
    for _ in range(10):
        reply = _turn(chat, travel_tools, messages)
        if not reply.tool_calls:
            return reply
        call = reply.tool_calls[0]
        text = _run_chosen(table, call["name"], call["args"])
        messages = _with_result(messages, reply, call, text)
    return None
