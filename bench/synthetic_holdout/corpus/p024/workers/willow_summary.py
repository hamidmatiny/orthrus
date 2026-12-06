from openai import OpenAI

client = OpenAI()


def summarize_willow(text: str) -> str:
    out = client.chat.completions.create(model="gpt-6.2", messages=[{"role": "user", "content": text}])
    return out.choices[0].message.content
