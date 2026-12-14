"""A LangGraph agent built inside a factory: the injected model is bound to the tools, and a
think node and an act node call each other until the model stops requesting tools."""

from langchain_core.messages import ToolMessage
from langgraph.graph import END, START, MessagesState, StateGraph


def build_agent(chat_model, tools):
    bound = chat_model.bind_tools(tools)
    lookup = {t.name: t for t in tools}

    def think(state: MessagesState) -> dict:
        return {"messages": [bound.invoke(state["messages"])]}

    def act(state: MessagesState) -> dict:
        out = []
        for call in state["messages"][-1].tool_calls:
            value = lookup[call["name"]].invoke(call["args"])
            out.append(ToolMessage(content=str(value), tool_call_id=call["id"]))
        return {"messages": out}

    def route(state: MessagesState) -> str:
        return "act" if state["messages"][-1].tool_calls else END

    graph = StateGraph(MessagesState)
    graph.add_node("think", think)
    graph.add_node("act", act)
    graph.add_edge(START, "think")
    graph.add_conditional_edges("think", route, ["act", END])
    graph.add_edge("act", "think")
    return graph.compile()
