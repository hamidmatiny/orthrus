"""Willow helpers."""

LOG_FORMAT = "%(asctime)s %(levelname)s %(message)s"


# Disabled until the review is done:
# willow_bot = Agent(name="willow", tools=[list_assets])
# Runner.run_sync(willow_bot, "go")


def ready() -> bool:
    return False
