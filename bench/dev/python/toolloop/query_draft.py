"""Drafts one SQL query with a submit tool or a decline tool (ADR-0044 F17 rework negative)."""

SUBMIT = {
    "name": "submit_query",
    "description": "Submit the SQL query that answers the question.",
    "input_schema": {"type": "object", "properties": {"sql": {"type": "string"}}},
}
DECLINE = {
    "name": "decline",
    "description": "The question cannot be answered from this schema.",
    "input_schema": {"type": "object", "properties": {"why": {"type": "string"}}},
}


def draft_query(backend, question, schema, attempts=3):
    messages = [{"role": "user", "content": f"{schema}\n\n{question}"}]
    for _ in range(attempts):
        msg = backend.generate(messages=messages, tools=[SUBMIT, DECLINE])
        block = next((b for b in msg.content if b.type == "tool_use"), None)
        if block is None:
            return None
        if block.name == "decline":
            note = summarise(block.input)
            return {"declined": note}
        note = syntax_error(block.input["sql"])
        if note is None:
            return {"sql": block.input["sql"]}
        messages.append({"role": "assistant", "content": msg.content})
        messages.append(
            {
                "role": "user",
                "content": [
                    {"type": "tool_result", "tool_use_id": block.id, "content": note, "is_error": True}
                ],
            }
        )
    return None


def summarise(data):
    return str(data.get("why", "")).strip()


def syntax_error(sql):
    return None if sql.rstrip().endswith(";") else "the query must end with a semicolon"
