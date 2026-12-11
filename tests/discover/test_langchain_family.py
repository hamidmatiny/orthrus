"""LangChain, LangGraph and Deep Agents entry points (ADR-0018, F04)."""

from __future__ import annotations

import pytest

from tests.discover.helpers import k1

POSITIVES = [
    # (path, source, signature id, tool names)
    (
        "a.py",
        "from langchain.agents import create_agent\nbot = create_agent(llm, [search, fetch])\n",
        "py-langchain-create-agent",
        ("fetch", "search"),
    ),
    (
        "a.py",
        "from langgraph.prebuilt import create_react_agent\n"
        "bot = create_react_agent(model, [search])\n",
        "py-langgraph-react-agent",
        ("search",),
    ),
    (
        "a.py",
        "from langgraph.prebuilt import create_react_agent\n"
        "bot = create_react_agent(model='openai:gpt-4o', tools=tools)\n",
        "py-langgraph-react-agent",
        ("tools",),
    ),
    (
        "a.py",
        "from langchain.agents import AgentExecutor\n"
        "ex = AgentExecutor(agent=agent, tools=[search])\n",
        "py-langchain-agent-executor",
        ("search",),
    ),
    (
        "a.py",
        "from langchain_classic.agents import AgentExecutor\n"
        "ex = AgentExecutor.from_agent_and_tools(agent=agent, tools=[search])\n",
        "py-langchain-agent-executor",
        ("search",),
    ),
    (
        "a.py",
        "from langchain.agents import initialize_agent\n"
        "ex = initialize_agent([search], llm, agent='zero-shot-react-description')\n",
        "py-langchain-initialize-agent",
        ("search",),
    ),
    (
        "a.py",
        "from deepagents import create_deep_agent\nbot = create_deep_agent(model='claude')\n",
        "py-deepagents",
        (),
    ),
    (
        "a.ts",
        "import { createReactAgent } from '@langchain/langgraph/prebuilt'\n"
        "const bot = createReactAgent({ llm, tools: [search] })\n",
        "ts-langgraph-react-agent",
        ("search",),
    ),
    (
        "a.ts",
        "import { AgentExecutor } from 'langchain/agents'\n"
        "const ex = new AgentExecutor({ agent, tools: [search] })\n",
        "ts-langchain-agent-executor",
        ("search",),
    ),
    (
        "a.js",
        "import { initializeAgentExecutorWithOptions } from 'langchain/agents'\n"
        "const ex = await initializeAgentExecutorWithOptions([search], llm, { agentType: 'x' })\n",
        "ts-langchain-initialize-agent",
        ("search",),
    ),
    (
        "a.ts",
        "import { createDeepAgent } from 'deepagents'\nconst bot = createDeepAgent({ model })\n",
        "ts-deepagents",
        (),
    ),
]


@pytest.mark.parametrize(("path", "src", "sig", "tools"), POSITIVES)
def test_positive(path: str, src: str, sig: str, tools: tuple[str, ...]) -> None:
    (f,) = k1(path, src)
    assert (f.signature, f.framework, f.line_start) == (sig, "langchain", 2)
    assert tuple(t.name for t in f.tools) == tools


NEGATIVES = {
    # The classic create_react_agent returns a runnable with no loop (ADR-0018).
    "classic create_react_agent": (
        "a.py",
        "from langchain.agents import create_react_agent\na = create_react_agent(llm, [s], p)\n",
    ),
    "langgraph without tools": (
        "a.py",
        "from langgraph.prebuilt import create_react_agent\nbot = create_react_agent(model, [])\n",
    ),
    "a local AgentExecutor": (
        "a.py",
        "from langchain.agents import tool\n"
        "class AgentExecutor: ...\nex = AgentExecutor(agent=a, tools=[s])\n",
    ),
    "initialize_agent without tools": (
        "a.py",
        "from langchain.agents import initialize_agent\nex = initialize_agent([], llm)\n",
    ),
    "createReactAgent from elsewhere": (
        "a.ts",
        "import { ToolNode } from '@langchain/langgraph/prebuilt'\n"
        "import { createReactAgent } from './mine'\nconst b = createReactAgent({ llm, tools: [s] })\n",
    ),
    "js executor without tools": (
        "a.ts",
        "import { AgentExecutor } from 'langchain/agents'\n"
        "const ex = new AgentExecutor({ agent, tools: [] })\n",
    ),
    "createDeepAgent from elsewhere": (
        "a.ts",
        "import type { SubAgent } from 'deepagents'\n"
        "import { createDeepAgent } from './local'\nconst b = createDeepAgent({ model })\n",
    ),
    "create_deep_agent from elsewhere": (
        "a.py",
        "import deepagents\nfrom mylib import create_deep_agent\nb = create_deep_agent(model='x')\n",
    ),
}


@pytest.mark.parametrize("case", sorted(NEGATIVES))
def test_negative(case: str) -> None:
    path, src = NEGATIVES[case]
    assert k1(path, src) == []
