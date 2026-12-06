import json

from openai import OpenAI

def _slug(text: str) -> str:
    return text.strip().lower().replace(' ', '-')


FUNCTIONS = [{"type": "function", "function": {"name": "translate_text", "parameters": {"type": "object", "properties": {}}}}]


def translate_text(**kwargs) -> str:
    return "ok"


def solve(prompt: str, client: OpenAI | None = None) -> str:
    client = client or OpenAI()
    convo = [{"role": "user", "content": prompt}]
    while True:
        out = client.chat.completions.create(
            model="gpt-6.2-sol",
            messages=convo,
            tools=FUNCTIONS,
        )
        message = out.choices[0].message
        if not message.tool_calls:
            return message.content
        convo.append(message)
        for tc in message.tool_calls:
            convo.append({"role": "tool", "tool_call_id": tc.id, "content": translate_text(**json.loads(tc.function.arguments))})
