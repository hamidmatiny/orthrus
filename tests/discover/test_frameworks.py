"""K1 framework_agent predicate (ADR-0010 O3, ADR-0002 K1) across language families."""

from __future__ import annotations

import pytest

from tests.discover.helpers import k1

POSITIVES = [
    (
        "a.py",
        "from agents import Agent\nsupport = Agent(name='support', tools=[lookup])\n",
        "openai-agents",
        "support",
        2,
    ),
    (
        "a.py",
        "from langchain.agents import create_agent\nbot = create_agent(model='gpt-4o', tools=[search])\n",
        "langchain",
        "bot",
        2,
    ),
    (
        "a.py",
        "from smolagents import CodeAgent\ncoder = CodeAgent(model=m, tools=[])\n",
        "smolagents",
        "coder",
        2,
    ),
    (
        "a.py",
        "import anthropic\nclient = anthropic.Anthropic()\nwhile True:\n    r = client.messages.create(model='claude-x', tools=TOOLS)\n",
        "anthropic-sdk",
        "r",
        4,
    ),
    (
        "a.py",
        "from pydantic_ai import Agent\nagent = Agent('openai:gpt-4o')\n@agent.tool\ndef lookup(ctx): ...\n",
        "pydantic-ai",
        "agent",
        2,
    ),
    (
        "a.ts",
        "import { Agent } from '@openai/agents';\nexport const triage = new Agent({ name: 'triage', tools: [search] });\n",
        "openai-agents",
        "triage",
        2,
    ),
    (
        "a.ts",
        "import { generateText, stepCountIs } from 'ai';\nconst out = await generateText({ model, tools: { weather }, stopWhen: stepCountIs(5) });\n",
        "vercel-ai",
        "out",
        2,
    ),
    (
        "a.go",
        'package m\nimport "google.golang.org/adk/agent/llmagent"\nfunc f(){ a, _ := llmagent.New(llmagent.Config{Name: "goagent", Tools: []tool.Tool{t}}); _ = a }\n',
        "google-adk",
        "goagent",
        3,
    ),
    (
        "A.java",
        "import dev.langchain4j.service.AiServices;\nclass A { Object f(){ return AiServices.builder(X.class).chatModel(m).tools(new T()).build(); } }\n",
        "langchain4j",
        "build#1",
        2,
    ),
    (
        "a.cs",
        'using Microsoft.Agents.AI;\nAIAgent writer = client.AsAIAgent(name: "writer", tools: [AIFunctionFactory.Create(F)]);\n',
        "agent-framework",
        "writer",
        2,
    ),
]


@pytest.mark.parametrize(("path", "src", "framework", "name", "line"), POSITIVES)
def test_positive(path: str, src: str, framework: str, name: str, line: int) -> None:
    found = k1(path, src)
    assert [(f.framework, f.declared_name, f.line_start) for f in found] == [
        (framework, name, line)
    ]


NEGATIVES = [
    # no tools bound and no built-in actions: a chat wrapper, not an agent
    ("a.py", "from agents import Agent\nsupport = Agent(name='support')\n"),
    ("a.py", "from agents import Agent\nsupport = Agent(name='support', tools=[])\n"),
    # same constructor name, not imported from the framework
    ("a.py", "import agents\nfrom mylib import Agent\nsupport = Agent(name='s', tools=[x])\n"),
    # framework never imported: a loop calling a same-shaped method is not the SDK
    ("a.py", "while True:\n    r = client.messages.create(model='m', tools=TOOLS)\n"),
    ("a.py", "import agents\nclass Agent: ...\nsupport = Agent(name='s', tools=[x])\n"),
    # raw SDK call outside a loop
    ("a.py", "import anthropic\nr = client.messages.create(model='m', tools=TOOLS)\n"),
    # generateText without stopWhen is a single call
    (
        "a.ts",
        "import { generateText } from 'ai';\nconst out = await generateText({ model, tools: { weather } });\n",
    ),
    # framework imported but only mentioned in a comment
    ("a.ts", "import { Agent } from '@openai/agents';\n// new Agent({ tools: [x] })\n"),
    # Java chain without .tools(...)
    (
        "A.java",
        "import dev.langchain4j.service.AiServices;\nclass A { Object f(){ return AiServices.builder(X.class).chatModel(m).build(); } }\n",
    ),
]


@pytest.mark.parametrize(("path", "src"), NEGATIVES)
def test_negative(path: str, src: str) -> None:
    assert k1(path, src) == []


def test_model_and_provider_from_string() -> None:
    (f,) = k1(
        "a.py",
        "from agents import Agent\na = Agent(name='a', tools=[t], model='claude-sonnet-x')\n",
    )
    assert (f.model_id, f.provider) == ("claude-sonnet-x", "anthropic")


def test_credentials_are_names_only() -> None:
    (f,) = k1(
        "a.py",
        "import os\nfrom agents import Agent\nk = os.environ['OPENAI_API_KEY']\nr = os.getenv('REGION')\na = Agent(name='a', tools=[t])\n",
    )
    assert [(c.ref, c.ref_kind, c.inline_secret_present) for c in f.credentials] == [
        ("OPENAI_API_KEY", "env", False)
    ]


def test_tool_names_recorded() -> None:
    (f,) = k1("a.py", "from agents import Agent\na = Agent(name='a', tools=[mod.lookup, search])\n")
    assert [(t.name, t.source) for t in f.tools] == [("lookup", "function"), ("search", "function")]


def test_unnamed_agents_numbered_by_order() -> None:
    found = k1("a.py", "from agents import Agent\nrun(Agent(tools=[a]))\nrun(Agent(tools=[b]))\n")
    assert [f.declared_name for f in found] == ["Agent#1", "Agent#2"]


def test_anchor_is_prefix_ending_at_callee() -> None:
    (f,) = k1(
        "a.py",
        "from agents import Agent\nsupport = Agent(name='s', api_key='sk-live-123', tools=[t])\n",
    )
    assert f.anchor == "support = Agent"
