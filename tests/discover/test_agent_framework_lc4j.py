"""Microsoft Agent Framework and LangChain4j coverage (ADR-0019, F05)."""

from __future__ import annotations

import pytest

from orthrus.discover.static.ir import Value
from tests.discover.helpers import k1, parse

CS = "using Microsoft.Agents.AI;\nusing Microsoft.Extensions.AI;\n"
OFF = (
    "DisableWebSearch = true, DisableFileMemory = true, DisableTodoProvider = true, "
    "DisableAgentModeProvider = true, DisableAgentSkillsProvider = true"
)


# ---------------------------------------------------------------- IR
def test_csharp_initializer_members_are_nested() -> None:
    ir = parse(
        "a.cs",
        CS + "var a = c.F(new O { Flag = true, Inner = new P { Tools = [T.A, T.B] } });\n",
    )
    (arg,) = next(c for c in ir.calls if c.last == "F").args
    assert arg.member("Flag") == Value(truth=True)
    tools = arg.member("Inner.Tools")
    assert tools is not None and tools.identifiers == ("T.A", "T.B")
    assert arg.member("Inner.Missing") is None
    assert arg.member("Nope.Tools") is None


def test_js_object_literal_members_are_nested() -> None:
    ir = parse("a.ts", "f({ a: false, options: { tools: [x] } })\n")
    (arg,) = ir.calls[0].args
    assert arg.member("a") == Value(truth=False)
    inner = arg.member("options.tools")
    assert inner is not None and inner.identifiers == ("x",)


# ---------------------------------------------------------------- positives
POSITIVES = [
    # (path, source, signature id, tool names)
    (
        "a.cs",
        CS + "AIAgent a = client.AsAIAgent(new ChatClientAgentOptions\n"
        '{ Name = "n", ChatOptions = new ChatOptions { Tools = [Tools.Search] } });\n',
        "cs-agent-framework",
        ("Search",),
    ),
    (
        "a.cs",
        CS + 'var a = new ChatClientAgent(client, instructions: "x", tools: [Tools.Search]);\n',
        "cs-agent-framework",
        ("Search",),
    ),
    (
        "a.cs",
        CS + "AIAgent a = client.AsHarnessAgent(new HarnessAgentOptions\n"
        "{ " + OFF + ", ChatOptions = new ChatOptions { Tools = [Tools.Search] } });\n",
        "cs-agent-framework-harness",
        ("Search",),
    ),
    (
        "a.cs",
        CS
        + "var a = client.AsHarnessAgent(new HarnessAgentOptions { DisableWebSearch = true });\n",
        "cs-agent-framework-harness",
        (),
    ),
    (
        "a.cs",
        CS + "var a = client.AsHarnessAgent(options);\n",
        "cs-agent-framework-harness",
        (),
    ),
    (
        "a.cs",
        CS
        + "var a = client.AsHarnessAgent(new HarnessAgentOptions { "
        + OFF.replace("DisableTodoProvider = true", "DisableTodoProvider = false")
        + " });\n",
        "cs-agent-framework-harness",
        (),
    ),
    (
        "a.py",
        "from agent_framework import ChatAgent\n"
        "bot = ChatAgent(chat_client=c, instructions='x', tools=[get_weather])\n",
        "py-agent-framework-chat-agent",
        ("get_weather",),
    ),
    (
        "A.java",
        "import dev.langchain4j.service.AiServices;\nclass A { void f() {\n"
        "Bot b = AiServices.builder(Bot.class).chatModel(m).toolProvider(provider).build();\n}}\n",
        "java-langchain4j-aiservices",
        ("provider",),
    ),
    (
        "A.java",
        "import dev.langchain4j.agentic.AgenticServices;\nclass A { void f() {\n"
        "Bot b = AgenticServices.agentBuilder(Bot.class).chatModel(m).tools(new Booking()).build();\n}}\n",
        "java-langchain4j-agentic",
        ("Booking",),
    ),
]


@pytest.mark.parametrize(("path", "src", "sig", "tools"), POSITIVES)
def test_positive(path: str, src: str, sig: str, tools: tuple[str, ...]) -> None:
    (f,) = k1(path, src)
    assert f.signature == sig
    assert tuple(t.name for t in f.tools) == tools


# ---------------------------------------------------------------- negatives
NEGATIVES = {
    "options without tools": (
        "a.cs",
        CS + "var a = client.AsAIAgent(new ChatClientAgentOptions\n"
        '{ Name = "n", ChatOptions = new ChatOptions { Instructions = "x" } });\n',
    ),
    "options with an empty tool list": (
        "a.cs",
        CS + "var a = client.AsAIAgent(new ChatClientAgentOptions\n"
        "{ ChatOptions = new ChatOptions { Tools = [] } });\n",
    ),
    "tools under another options key": (
        "a.cs",
        CS + "var a = client.AsAIAgent(new ChatClientAgentOptions\n"
        "{ Other = new ChatOptions { Tools = [Tools.Search] } });\n",
    ),
    "harness with every built-in off and no tools": (
        "a.cs",
        CS + 'var a = client.AsHarnessAgent(new HarnessAgentOptions { Name = "n", ' + OFF + ",\n"
        'ChatOptions = new ChatOptions { Instructions = "x" } });\n',
    ),
    "ChatAgent without tools": (
        "a.py",
        "from agent_framework import ChatAgent\nbot = ChatAgent(chat_client=c, instructions='x')\n",
    ),
    "agentBuilder without tools": (
        "A.java",
        "import dev.langchain4j.agentic.AgenticServices;\nclass A { void f() {\n"
        "Bot b = AgenticServices.agentBuilder(Bot.class).chatModel(m).build();\n}}\n",
    ),
}


@pytest.mark.parametrize("case", sorted(NEGATIVES))
def test_negative(case: str) -> None:
    path, src = NEGATIVES[case]
    assert k1(path, src) == []
