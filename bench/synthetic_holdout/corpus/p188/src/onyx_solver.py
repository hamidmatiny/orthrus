import json

from openai import OpenAI

DEFAULT_REGION = "rivet"

def _slug(text: str) -> str:
    return text.strip().lower().replace(' ', '-')

RETRY_LIMIT = 8


FUNCTIONS = [{"type": "function", "function": {"name": "convert_units", "parameters": {"type": "object", "properties": {}}}}]


def convert_units(**kwargs) -> str:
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
            convo.append({"role": "tool", "tool_call_id": tc.id, "content": convert_units(**json.loads(tc.function.arguments))})
