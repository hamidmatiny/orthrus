from openai import OpenAI

client = OpenAI()


def main() -> None:
    reply = client.chat.completions.create(
        model="gpt-4.1-mini",
        messages=[{"role": "user", "content": "Write a release title."}],
    )
    print(reply.choices[0].message.content)


if __name__ == "__main__":
    main()
