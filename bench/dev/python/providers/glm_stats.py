"""ADR-0050 nearest negative: glm here is a generalised linear model, not Zhipu's GLM."""

import json

from openai import OpenAI

client = OpenAI()

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "fit_glm",
            "description": "Fit a generalised linear model to a named dataset.",
            "parameters": {"type": "object", "properties": {"q": {"type": "string"}}},
        },
    }
]


def fit_glm(q: str) -> str:
    return f"glm fitted on {q}"


def answer(question: str) -> str:
    messages = [{"role": "user", "content": question}]
    for _ in range(8):
        reply = client.chat.completions.create(model="gpt-6.2-sol", messages=messages, tools=TOOLS)
        msg = reply.choices[0].message
        if not msg.tool_calls:
            return msg.content
        messages.append(msg)
        for call in msg.tool_calls:
            result = fit_glm(**json.loads(call.function.arguments))
            messages.append({"role": "tool", "tool_call_id": call.id, "content": result})
    return "gave up"
