"""A strands agent subclass that fixes its own tools, constructed in this file."""

from strands import Agent, tool

ORDERS = {"A1": "shipped"}


@tool
def lookup_order(order_id: str) -> str:
    """Look up an order's status."""
    return ORDERS.get(order_id, "unknown")


@tool
def refund(order_id: str, amount: float) -> str:
    """Refund part of an order."""
    return f"refunded {amount} on {order_id}"


class SupportAgent(Agent):
    def __init__(self, **kwargs):
        super().__init__(
            tools=[lookup_order, refund],
            system_prompt="You handle order questions.",
            **kwargs,
        )


def build():
    return SupportAgent(callback_handler=None)
