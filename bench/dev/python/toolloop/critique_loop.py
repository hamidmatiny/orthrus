"""Drafts an answer, has a second model call critique it, and revises (ADR-0044 F17 negative)."""

from anthropic import Anthropic

client = Anthropic()
MODEL = "claude-sonnet-4-5"


def write(task, rounds=3):
    messages = [{"role": "user", "content": task}]
    draft = ""
    for _ in range(rounds):
        msg = client.messages.create(model=MODEL, max_tokens=1024, messages=messages)
        draft = msg.content[0].text
        review = client.messages.create(
            model=MODEL,
            max_tokens=512,
            messages=[{"role": "user", "content": f"Critique this answer:\n{draft}"}],
        )
        critique = review.content[0].text
        messages.append({"role": "assistant", "content": draft})
        messages.append({"role": "user", "content": f"Revise it using this critique:\n{critique}"})
    return draft
