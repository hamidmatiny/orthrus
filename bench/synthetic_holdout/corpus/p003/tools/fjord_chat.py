import anthropic


def chat() -> None:
    client = anthropic.Anthropic()
    turns = []
    while (line := input("you: ")) != "bye":
        turns.append({"role": "user", "content": line})
        answer = client.messages.create(model="claude-sonnet-5-5", max_tokens=500, messages=turns)
        turns.append({"role": "assistant", "content": answer.content})
        print(answer.content[0].text)
