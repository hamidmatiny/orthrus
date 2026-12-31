"""A shop assistant whose model picks one helper per turn (ADR-0044 F17 positive)."""

import json

from shop import catalogue, orders

ACTIONS = {
    "find_product": catalogue.search,
    "order_status": orders.status,
}

SPECS = [
    {"name": "find_product", "parameters": {"query": "string"}},
    {"name": "order_status", "parameters": {"order_id": "string"}},
]


class ShopAssistant:
    def __init__(self, backend, max_steps=8):
        self.backend = backend
        self.max_steps = max_steps

    def answer(self, question):
        convo = [{"role": "user", "content": question}]
        for _ in range(self.max_steps):
            reply = self.backend.complete(convo, catalog=SPECS)
            if reply.get("name") is None:
                return reply.get("text", "")
            fn = ACTIONS[reply["name"]]
            output = fn(**json.loads(reply.get("arguments", "{}")))
            convo.append({"role": "assistant", "content": json.dumps(reply)})
            convo.append({"role": "tool", "name": reply["name"], "content": json.dumps(output)})
        return ""
