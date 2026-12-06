import json
import os

import anthropic

client = anthropic.Anthropic(api_key=os.environ["BILLING_ANTHROPIC_KEY"])

TOOLS = [
    {
        "name": "get_invoice",
        "description": "Fetch an invoice by id.",
        "input_schema": {"type": "object", "properties": {"invoice_id": {"type": "string"}}},
    },
    {
        "name": "send_reminder",
        "description": "Email a payment reminder for an invoice.",
        "input_schema": {"type": "object", "properties": {"invoice_id": {"type": "string"}}},
    },
]


def run_tool(name: str, args: dict) -> str:
    if name == "get_invoice":
        return json.dumps({"id": args["invoice_id"], "status": "overdue"})
    if name == "send_reminder":
        return "sent"
    raise ValueError(name)


def chase(invoice_id: str) -> str:
    messages = [{"role": "user", "content": f"Chase invoice {invoice_id} if overdue."}]
    while True:
        response = client.messages.create(
            model="claude-opus-5-5",
            max_tokens=1024,
            tools=TOOLS,
            messages=messages,
        )
        if response.stop_reason != "tool_use":
            return "".join(b.text for b in response.content if b.type == "text")
        messages.append({"role": "assistant", "content": response.content})
        results = []
        for block in response.content:
            if block.type == "tool_use":
                results.append(
                    {"type": "tool_result", "tool_use_id": block.id, "content": run_tool(block.name, block.input)}
                )
        messages.append({"role": "user", "content": results})
