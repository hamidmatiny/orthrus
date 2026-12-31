"""A chat session that tidies each reply before keeping it in the history (ADR-0044 F17 negative)."""

import re

from openai import OpenAI

client = OpenAI()


def tidy(text):
    text = re.sub(r"\s+\n", "\n", text).strip()
    return text.replace("**", "")


def chat(questions, model="gpt-4o-mini"):
    history = [{"role": "system", "content": "You are a concise assistant."}]
    answers = []
    for question in questions:
        history.append({"role": "user", "content": question})
        response = client.chat.completions.create(model=model, messages=history)
        cleaned = tidy(response.choices[0].message.content)
        history.append({"role": "assistant", "content": cleaned})
        answers.append(cleaned)
    return answers
