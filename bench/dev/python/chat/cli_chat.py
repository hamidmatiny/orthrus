"""Interactive chat in the terminal. A human writes every turn; no tools."""

from openai import OpenAI

client = OpenAI()


def main() -> None:
    history = [{"role": "system", "content": "You are a friendly assistant."}]
    while True:
        user = input("> ")
        if user in {"exit", "quit"}:
            break
        history.append({"role": "user", "content": user})
        reply = client.chat.completions.create(model="gpt-6.2-sol", messages=history)
        text = reply.choices[0].message.content
        history.append({"role": "assistant", "content": text})
        print(text)


if __name__ == "__main__":
    main()
