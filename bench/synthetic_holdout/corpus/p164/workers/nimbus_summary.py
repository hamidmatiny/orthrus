import anthropic

client = anthropic.Anthropic()


def summarize_nimbus(text: str) -> str:
    msg = client.messages.create(model="claude-opus-5-5", max_tokens=300, messages=[{"role": "user", "content": text}])
    return msg.content[0].text
