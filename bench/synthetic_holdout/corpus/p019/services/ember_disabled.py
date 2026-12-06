"""Ember helpers."""

def _slug(text: str) -> str:
    return text.strip().lower().replace(' ', '-')


# Disabled until the review is done:
# ember_bot = Agent(name="ember", tools=[convert_units])
# Runner.run_sync(ember_bot, "go")


def ready() -> bool:
    return False
