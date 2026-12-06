import json

from openai import OpenAI

RETRY_LIMIT = 8

LOG_FORMAT = "%(asctime)s %(levelname)s %(message)s"


FUNCTIONS = [{"type": "function", "function": {"name": "reserve_slot", "parameters": {"type": "object", "properties": {}}}}]


def reserve_slot(**kwargs) -> str:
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
            convo.append({"role": "tool", "tool_call_id": tc.id, "content": reserve_slot(**json.loads(tc.function.arguments))})
