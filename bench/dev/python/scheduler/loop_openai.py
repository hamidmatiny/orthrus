import json

from openai import OpenAI

client = OpenAI()

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "book_room",
            "description": "Book a meeting room.",
            "parameters": {"type": "object", "properties": {"room": {"type": "string"}, "slot": {"type": "string"}}},
        },
    }
]


def book_room(room: str, slot: str) -> str:
    return f"booked {room} at {slot}"


def schedule(request: str) -> str:
    messages = [{"role": "user", "content": request}]
    for _ in range(8):
        reply = client.chat.completions.create(model="gpt-6.2-sol", messages=messages, tools=TOOLS)
        msg = reply.choices[0].message
        if not msg.tool_calls:
            return msg.content
        messages.append(msg)
        for call in msg.tool_calls:
            result = book_room(**json.loads(call.function.arguments))
            messages.append({"role": "tool", "tool_call_id": call.id, "content": result})
    return "gave up"
