import anthropic

client = anthropic.Anthropic()
EXTRACT = {"name": "save_kestrel", "description": "Save fields", "input_schema": {"type": "object", "properties": {"title": {"type": "string"}}}}


def extract(doc: str) -> dict:
    resp = client.messages.create(
        model="claude-sonnet-5-5",
        max_tokens=256,
        tools=[EXTRACT],
        tool_choice={"type": "tool", "name": "save_kestrel"},
        messages=[{"role": "user", "content": doc}],
    )
    return next(b.input for b in resp.content if b.type == "tool_use")
