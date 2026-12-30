"""One answer tool through an injected completion backend: the model must call
``record_verdict``, and its arguments are the answer. A turn without that call is retried with a
reminder. No tool is ever run."""

import json

VERDICT_TOOL = {
    "name": "record_verdict",
    "description": "Record whether the claim is supported by the passage.",
    "parameters": {
        "type": "object",
        "properties": {"supported": {"type": "boolean"}, "reason": {"type": "string"}},
        "required": ["supported", "reason"],
    },
}


class ClaimChecker:
    def __init__(self, backend, attempts=4):
        self.backend = backend
        self.attempts = attempts

    def check(self, claim, passage):
        history = [{"role": "user", "content": f"Claim: {claim}\nPassage: {passage}"}]
        for _ in range(self.attempts):
            out = self.backend.generate(history, tools=[VERDICT_TOOL])
            for call in out.tool_calls:
                if call.name == "record_verdict":
                    return json.loads(call.arguments)
            history.append({"role": "assistant", "content": out.text})
            history.append({"role": "user", "content": "Answer by calling record_verdict."})
        return None
