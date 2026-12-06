import anthropic

client = anthropic.Anthropic()
TOOLS = [{"name": "close_issue", "description": "Close a stale issue.", "input_schema": {"type": "object", "properties": {"id": {"type": "string"}}}}]


def triage(issues: list[str]) -> None:
    messages = [{"role": "user", "content": "Close stale issues: " + ", ".join(issues)}]
    while True:
        response = client.messages.create(model="claude-haiku-5-5", max_tokens=512, tools=TOOLS, messages=messages)
        if response.stop_reason != "tool_use":
            return
        messages.append({"role": "assistant", "content": response.content})
        messages.append({"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": b.id, "content": "closed"} for b in response.content if b.type == "tool_use"
        ]})
