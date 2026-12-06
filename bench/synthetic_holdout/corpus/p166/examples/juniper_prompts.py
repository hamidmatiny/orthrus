SYSTEM_PROMPT = (
    "When asked for code, show something like "
    "create_agent(model='x', tools=[archive_thread]) but do not run it."
)


def prompt_for(user: str) -> str:
    return SYSTEM_PROMPT + user
