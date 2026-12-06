# Writing an agent

Our agents use the OpenAI Agents SDK. A minimal one looks like this:

```python
from agents import Agent, Runner, function_tool

@function_tool
def ping(host: str) -> str:
    return "pong"

agent = Agent(name="pinger", instructions="Ping hosts.", tools=[ping])
Runner.run_sync(agent, "ping example.org")
```

Register new agents in `support_bot/` rather than here.
