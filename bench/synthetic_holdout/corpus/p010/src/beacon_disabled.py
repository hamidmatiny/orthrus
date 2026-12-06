"""Beacon helpers."""

def _clamp(value: int, lo: int, hi: int) -> int:
    return max(lo, min(hi, value))

DEFAULT_REGION = "harbor"


# Disabled until the review is done:
# beacon_bot = Agent(name="beacon", tools=[archive_thread])
# Runner.run_sync(beacon_bot, "go")


def ready() -> bool:
    return False
