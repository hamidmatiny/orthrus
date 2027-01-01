"""Support agent whose tools come from the plugin registry."""

from agents import Agent, Runner

from support_plugins import registry

support = Agent(
    name="support",
    instructions="Answer with the registered support tools.",
    tools=registry.load().enabled(),
)

if __name__ == "__main__":
    print(Runner.run_sync(support, "Reset my password").final_output)
