"""ADR-0050 fixture: a tool loop through Baidu Qianfan, serving another vendor's model."""

import json

from openai import OpenAI

client = OpenAI(base_url="https://qianfan.baidubce.com/v2")

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "find_store",
            "description": "Find the nearest store.",
            "parameters": {"type": "object", "properties": {"q": {"type": "string"}}},
        },
    }
]


def find_store(q: str) -> str:
    return f"store near {q}"


def answer(question: str) -> str:
    messages = [{"role": "user", "content": question}]
    for _ in range(8):
        reply = client.chat.completions.create(model="deepseek-v3.1-250821", messages=messages, tools=TOOLS)
        msg = reply.choices[0].message
        if not msg.tool_calls:
            return msg.content
        messages.append(msg)
        for call in msg.tool_calls:
            result = find_store(**json.loads(call.function.arguments))
            messages.append({"role": "tool", "tool_call_id": call.id, "content": result})
    return "gave up"
