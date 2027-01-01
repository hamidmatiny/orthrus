"""ADR-0050 nearest negative: a look-alike host that only contains DeepSeek's host name."""

import json

from openai import OpenAI

client = OpenAI(base_url="https://api.deepseek.com.proxy.example.net/v1")

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "lookup_flight",
            "description": "Look up a flight.",
            "parameters": {"type": "object", "properties": {"q": {"type": "string"}}},
        },
    }
]


def lookup_flight(q: str) -> str:
    return f"flight {q}: on time"


def answer(question: str) -> str:
    messages = [{"role": "user", "content": question}]
    for _ in range(8):
        reply = client.chat.completions.create(model="deepseek-v4-pro", messages=messages, tools=TOOLS)
        msg = reply.choices[0].message
        if not msg.tool_calls:
            return msg.content
        messages.append(msg)
        for call in msg.tool_calls:
            result = lookup_flight(**json.loads(call.function.arguments))
            messages.append({"role": "tool", "tool_call_id": call.id, "content": result})
    return "gave up"
