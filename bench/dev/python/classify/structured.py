"""Label support tickets. The tool schema only forces JSON output; nothing is executed."""

import anthropic

client = anthropic.Anthropic()

LABEL_TOOL = {
    "name": "record_label",
    "description": "Record the ticket category.",
    "input_schema": {
        "type": "object",
        "properties": {"category": {"enum": ["billing", "shipping", "other"]}},
        "required": ["category"],
    },
}


def classify(ticket: str) -> str:
    response = client.messages.create(
        model="claude-haiku-5-5",
        max_tokens=200,
        tools=[LABEL_TOOL],
        tool_choice={"type": "tool", "name": "record_label"},
        messages=[{"role": "user", "content": ticket}],
    )
    block = next(b for b in response.content if b.type == "tool_use")
    return block.input["category"]
