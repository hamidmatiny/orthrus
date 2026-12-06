import anthropic

client = anthropic.Anthropic()


def summarize_cobalt(text: str) -> str:
    msg = client.messages.create(model="claude-haiku-5-5", max_tokens=300, messages=[{"role": "user", "content": text}])
    return msg.content[0].text
