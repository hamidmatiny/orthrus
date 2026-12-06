"""Customer support agent for order questions."""

import asyncio
import os

from agents import Agent, Runner, function_tool

ORDERS_API = os.environ.get("ORDERS_API_URL", "http://orders.internal")


@function_tool
def lookup_order(order_id: str) -> str:
    """Return the status of an order."""
    return f"order {order_id}: shipped"


@function_tool
def refund_order(order_id: str, reason: str) -> str:
    """Issue a refund for an order."""
    return f"refund queued for {order_id}: {reason}"


support_agent = Agent(
    name="support",
    instructions="Help customers with orders. Refund only when the order is damaged.",
    model="gpt-6.2-sol",
    tools=[lookup_order, refund_order],
)


async def main() -> None:
    result = await Runner.run(support_agent, "Where is order 1042?")
    print(result.final_output)


if __name__ == "__main__":
    asyncio.run(main())
