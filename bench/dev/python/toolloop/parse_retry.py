"""Asks for an invoice as JSON and retries with the validation error (ADR-0044 F17 negative)."""

import json

from openai import OpenAI
from pydantic import BaseModel, ValidationError

client = OpenAI()


class Invoice(BaseModel):
    vendor: str
    total: float


def extract(text, attempts=3):
    messages = [
        {"role": "system", "content": 'Reply with JSON only: {"vendor": str, "total": number}.'},
        {"role": "user", "content": text},
    ]
    for _ in range(attempts):
        response = client.chat.completions.create(model="gpt-4o-mini", messages=messages)
        raw = response.choices[0].message.content
        try:
            return Invoice.model_validate(json.loads(raw))
        except (ValidationError, json.JSONDecodeError) as exc:
            messages.append({"role": "assistant", "content": raw})
            messages.append({"role": "user", "content": f"That was invalid: {exc}. Try again."})
    return None
