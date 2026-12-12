"""K1 framework_agent predicate (ADR-0010 O3, ADR-0002 K1) across language families."""

from __future__ import annotations

import pytest

from orthrus.discover.static.frameworks import Signature, chain_matches
from orthrus.discover.static.ir import Call, Value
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
    # a dotted constructor or a fluent chain whose framework is never imported (import gate)
    ("a.py", "executor = AgentExecutor.from_agent_and_tools(agent=a, tools=[search])\n"),
    (
        "A.java",
        "class A { Object f(){ return AiServices.builder(X.class).tools(t).build(); } }\n",
    ),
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


# ---------------------------------------------------------------- ADR-0022 (E203)
def _chain_sig() -> Signature:
    return Signature(
        id="t-chain",
        language="java",
        framework="langchain4j",
        kind="chain",
        imports=("dev.langchain4j",),
        constructors=("AiServices.builder",),
        chain_methods=("tools", "toolProvider"),
    )


def _chain_call(chain: tuple[str, ...], args: dict[str, Value], outermost: bool = True) -> Call:
    return Call(
        callee="AiServices.builder",
        qualname="dev.langchain4j.service.AiServices.builder",
        line_start=1,
        line_end=1,
        chain=chain,
        chain_root="AiServices",
        chain_args=args,
        outermost=outermost,
    )


TOOLS_ARG = Value(identifiers=("new OrderTools",))


def test_chain_with_a_tool_method_matches() -> None:
    call = _chain_call(("builder", "chatModel", "tools", "build"), {"tools": TOOLS_ARG})
    assert chain_matches(_chain_sig(), call)


def test_chain_without_a_tool_method_does_not_match() -> None:
    call = _chain_call(("builder", "chatModel", "build"), {"chatModel": TOOLS_ARG})
    assert not chain_matches(_chain_sig(), call)


def test_chain_with_an_empty_tool_method_does_not_match() -> None:
    call = _chain_call(("builder", "tools", "build"), {"tools": Value(empty=True)})
    assert not chain_matches(_chain_sig(), call)


def test_inner_link_of_a_chain_does_not_match() -> None:
    call = _chain_call(("builder", "tools", "build"), {"tools": TOOLS_ARG}, outermost=False)
    assert not chain_matches(_chain_sig(), call)
