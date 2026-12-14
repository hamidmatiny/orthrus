"""The bound model is handed to a small helper that performs the call; the loop around it runs
the chosen tools and feeds the results back."""

import time

from langchain_core.messages import HumanMessage, ToolMessage


def _timed(runnable, messages):
    started = time.monotonic()
    reply = runnable.invoke(messages)
    return reply, time.monotonic() - started


def investigate(llm, toolset, task: str) -> list:
    with_tools = llm.bind_tools(toolset)
    index = {t.name: t for t in toolset}
    history = [HumanMessage(content=task)]
    for _ in range(6):
        reply, _elapsed = _timed(with_tools, history)
        history.append(reply)
        if not reply.tool_calls:
            break
        for call in reply.tool_calls:
            result = index[call["name"]].invoke(call["args"])
            history.append(ToolMessage(content=str(result), tool_call_id=call["id"]))
    return history
