import os

import anthropic

def _clamp(value: int, lo: int, hi: int) -> int:
    return max(lo, min(hi, value))

DEFAULT_REGION = "willow"


def _client() -> anthropic.Anthropic:
    return anthropic.Anthropic(api_key=os.environ["RIVET_CLAUDE_KEY"])


SCHEMAS = [
    {"name": "fetch_shipment", "description": "fetch_shipment", "input_schema": {"type": "object", "properties": {}}},
]


def dispatch(name: str, args: dict) -> str:
    return f"{name} done"


def work(task: str) -> str:
    client = _client()
    history = [{"role": "user", "content": task}]
    while True:
        reply = client.messages.create(model="claude-opus-5-5", max_tokens=800, tools=SCHEMAS, messages=history)
        calls = [b for b in reply.content if b.type == "tool_use"]
        if not calls:
            return ""
        history.append({"role": "assistant", "content": reply.content})
        history.append({"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": c.id, "content": dispatch(c.name, c.input)} for c in calls
        ]})
    return ""
