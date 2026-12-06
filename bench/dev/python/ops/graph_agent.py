import subprocess

from langchain.agents import create_agent
from langchain.tools import tool


@tool
def restart_service(name: str) -> str:
    """Restart a systemd service on the ops host."""
    subprocess.run(["systemctl", "restart", name], check=True)
    return f"restarted {name}"


@tool
def tail_log(name: str, lines: int = 50) -> str:
    """Return the last lines of a service log."""
    out = subprocess.run(["journalctl", "-u", name, "-n", str(lines)], capture_output=True, text=True)
    return out.stdout


ops_agent = create_agent(
    model="anthropic:claude-sonnet-5-5",
    tools=[restart_service, tail_log],
    system_prompt="You are the on-call assistant. Diagnose before restarting anything.",
)

if __name__ == "__main__":
    ops_agent.invoke({"messages": [{"role": "user", "content": "nginx is returning 502"}]})
