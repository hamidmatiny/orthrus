import anthropic

client = anthropic.Anthropic()
TOOLS = [{"name": "fetch_shipment", "description": "fetch_shipment", "input_schema": {"type": "object", "properties": {}}}]


def main() -> None:
    msgs = [{"role": "user", "content": "start"}]
    while True:
        res = client.messages.create(model="claude-haiku-5-5", max_tokens=400, tools=TOOLS, messages=msgs)
        if res.stop_reason != "tool_use":
            break
        msgs.append({"role": "assistant", "content": res.content})
        msgs.append({"role": "user", "content": [{"type": "tool_result", "tool_use_id": b.id, "content": "ok"} for b in res.content if b.type == "tool_use"]})


if __name__ == "__main__":
    main()
