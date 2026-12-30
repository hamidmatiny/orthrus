"""A support assistant over an injected completion backend: three tools; each tool call the model
makes is looked up by name in a registry and run, and its result is sent back, until the model
answers in text."""

import json

from shop import orders, tickets

TOOLS = [
    {
        "name": "lookup_order",
        "description": "Fetch an order by id.",
        "parameters": {"type": "object", "properties": {"order_id": {"type": "string"}}},
    },
    {
        "name": "refund",
        "description": "Refund part or all of an order.",
        "parameters": {
            "type": "object",
            "properties": {"order_id": {"type": "string"}, "amount_cents": {"type": "integer"}},
        },
    },
    {
        "name": "escalate",
        "description": "Hand the conversation to a human agent.",
        "parameters": {"type": "object", "properties": {"summary": {"type": "string"}}},
    },
]

HANDLERS = {
    "lookup_order": orders.lookup,
    "refund": orders.refund,
    "escalate": tickets.escalate,
}


class SupportAgent:
    def __init__(self, backend, max_turns=10):
        self.backend = backend
        self.max_turns = max_turns

    def reply(self, message):
        history = [{"role": "user", "content": message}]
        for _ in range(self.max_turns):
            out = self.backend.generate(history, tools=TOOLS)
            if not out.tool_calls:
                return out.text
            history.append({"role": "assistant", "content": out.text, "tool_calls": out.tool_calls})
            for call in out.tool_calls:
                handler = HANDLERS.get(call.name)
                if handler is None:
                    result = {"error": f"unknown tool {call.name}"}
                else:
                    result = handler(**json.loads(call.arguments))
                history.append(
                    {"role": "tool", "tool_call_id": call.id, "content": json.dumps(result)}
                )
        return None
