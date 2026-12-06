import os

import anthropic

LOG_FORMAT = "%(asctime)s %(levelname)s %(message)s"

def _slug(text: str) -> str:
    return text.strip().lower().replace(' ', '-')

def _clamp(value: int, lo: int, hi: int) -> int:
    return max(lo, min(hi, value))


def _client() -> anthropic.Anthropic:
    return anthropic.Anthropic(api_key=os.environ["EMBER_CLAUDE_KEY"])


SCHEMAS = [
    {"name": "geocode_address", "description": "geocode_address", "input_schema": {"type": "object", "properties": {}}},
]


def dispatch(name: str, args: dict) -> str:
    return f"{name} done"


def work(task: str) -> str:
    client = _client()
    history = [{"role": "user", "content": task}]
    for _step in range(12):
        reply = client.messages.create(model="claude-sonnet-5-5", max_tokens=800, tools=SCHEMAS, messages=history)
        calls = [b for b in reply.content if b.type == "tool_use"]
        if not calls:
            return ""
        history.append({"role": "assistant", "content": reply.content})
        history.append({"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": c.id, "content": dispatch(c.name, c.input)} for c in calls
        ]})
    return ""
