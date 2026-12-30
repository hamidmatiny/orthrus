"""ADR-0043 F11a: a same-file subclass of a listed agent class, constructed, is that framework's
agent. Tools count on the call or in the class's base-constructor call."""

from __future__ import annotations

from tests.discover.helpers import k1, parse

STRANDS_BASE_TOOLS = """\
from strands import Agent, tool


@tool
def lookup_order(order_id: str) -> str:
    return order_id


@tool
def refund(order_id: str) -> str:
    return order_id


class SupportAgent(Agent):
    def __init__(self, **kwargs):
        super().__init__(tools=[lookup_order, refund], **kwargs)


def build():
    return SupportAgent(callback_handler=None)
"""


def test_a_python_subclass_with_tools_in_its_base_call_is_an_agent() -> None:
    [f] = k1("app/support.py", STRANDS_BASE_TOOLS)
    assert (f.framework, f.line_start, f.signature) == ("strands", 20, "py-strands")
    assert [t.name for t in f.tools] == ["lookup_order", "refund"]


def test_a_python_subclass_with_tools_on_its_call_is_an_agent() -> None:
    src = (
        "from strands import Agent\n\n\nclass Mine(Agent):\n    def __init__(self, **kw):\n"
        '        super().__init__(system_prompt="Be brief.", **kw)\n\n\n'
        "agent = Mine(tools=[search])\n"
    )
    [f] = k1("app/mine.py", src)
    assert (f.framework, f.line_start, [t.name for t in f.tools]) == ("strands", 9, ["search"])


def test_a_subclass_without_tools_is_not_an_agent_unless_the_framework_has_built_ins() -> None:
    src = "from strands import Agent\n\n\nclass Mine(Agent):\n    pass\n\n\nagent = Mine()\n"
    assert k1("app/mine.py", src) == []
    smol = src.replace("strands import Agent", "smolagents import CodeAgent").replace(
        "Mine(Agent)", "Mine(CodeAgent)"
    )
    [f] = k1("app/mine.py", smol)  # CodeAgent runs code: built-in actions (ADR-0002 D1)
    assert (f.framework, f.signature) == ("smolagents", "py-smolagents")


def test_a_subclass_of_a_non_agent_class_is_not_an_agent() -> None:
    src = (
        "from smolagents import ToolCollection\n\n\nclass DocTools(ToolCollection):\n"
        "    def __init__(self, index):\n        super().__init__(tools=[search])\n\n\n"
        "tools = DocTools(index)\n"
    )
    assert k1("app/tools.py", src) == []


def test_a_base_that_does_not_resolve_to_the_framework_is_not_an_agent() -> None:
    src = (
        "from strands import tool\n\n\nclass Agent:\n    pass\n\n\nclass Mine(Agent):\n"
        "    pass\n\n\nagent = Mine(tools=[search])\n"
    )
    assert k1("app/local.py", src) == []


def test_a_subclass_that_is_never_constructed_is_not_reported() -> None:
    src = STRANDS_BASE_TOOLS.rsplit("def build", 1)[0] + 'print("ready")\n'
    assert k1("app/support.py", src) == []


def test_a_nested_class_base_call_is_not_the_outer_class_base_call() -> None:
    src = (
        "from strands import Agent\n\n\nclass Mine(Agent):\n    class Inner(Agent):\n"
        "        def __init__(self):\n            super().__init__(tools=[search])\n\n\n"
        "agent = Mine()\n"
    )
    assert parse("app/n.py", src).classes["Mine"].base_call is None
    assert k1("app/n.py", src) == []


def test_a_typescript_subclass_with_tools_in_super_is_an_agent() -> None:
    src = (
        'import { Agent } from "@openai/agents";\n\n'
        "class Triage extends Agent {\n"
        "  constructor() {\n"
        '    super({ name: "triage", model: "gpt-4o", tools: [lookupOrder] });\n'
        "  }\n"
        "}\n\n"
        "export const triage = new Triage();\n"
    )
    [f] = k1("src/triage.ts", src)
    assert (f.framework, f.line_start, [t.name for t in f.tools]) == (
        "openai-agents",
        9,
        ["lookupOrder"],
    )
    assert f.model_id == "gpt-4o"  # read from the base-constructor call


def test_a_csharp_subclass_with_tools_in_base_is_an_agent() -> None:
    src = (
        "using Microsoft.Agents.AI;\n\n"
        "class Support : ChatClientAgent\n"
        "{\n"
        "    public Support(IChatClient c) : base(c, tools: [lookup]) { }\n"
        "}\n\n"
        "class App\n"
        "{\n"
        "    void Run(IChatClient c) { var a = new Support(c); }\n"
        "}\n"
    )
    [f] = k1("src/Support.cs", src)
    assert (f.framework, f.line_start, [t.name for t in f.tools]) == (
        "agent-framework",
        10,
        ["lookup"],
    )


def test_java_classes_record_their_base_and_super_call() -> None:
    """No Java signature is a constructor today, so F11a cannot fire on Java; the IR is there."""
    src = (
        "import dev.example.Agent;\n\n"
        "class Mine extends Agent<String> {\n"
        "    Mine() { super(model, tools); }\n"
        "}\n"
    )
    cls = parse("src/Mine.java", src).classes["Mine"]
    assert cls.bases == (("Agent", "dev.example.Agent"),)
    assert cls.base_call is not None
    assert [v.identifiers for v in cls.base_call.args] == [("model",), ("tools",)]
