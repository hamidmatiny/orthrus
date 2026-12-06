from agents import Agent, Runner, function_tool


@function_tool
def lookup_account(email: str) -> str:
    """Look up an account by email."""
    return "active"


agent = Agent(name="support-k8s", instructions="Answer account questions.", tools=[lookup_account])

if __name__ == "__main__":
    import sys

    print(Runner.run_sync(agent, sys.argv[1]).final_output)
