"""F07 attribute extraction (ADR-0021): declared tool names, handoffs, model provider, CI tools."""

from __future__ import annotations

from pathlib import Path

from orthrus.discover.static.scan import scan
from tests.discover.helpers import k1, policy, raw, write_tree


def _one(path: str, source: str) -> tuple[tuple[str, ...], str | None]:
    (f,) = k1(path, source)
    return tuple(t.name for t in f.tools), f.provider


# ---------------------------------------------------------------- declared tool names
TS_TOOL = """import { Agent, tool } from '@openai/agents';
const lookupOrder = tool({ name: 'lookup_order', description: 'd', execute: async () => 'x' });
export const a = new Agent({ name: 'A', tools: [lookupOrder] });
"""


def test_ts_tool_variable_reports_its_declared_name() -> None:
    assert _one("a.ts", TS_TOOL)[0] == ("lookup_order",)


GO_TOOL = """package main

import (
\t"google.golang.org/adk/v2/agent/llmagent"
\t"google.golang.org/adk/v2/tool/functiontool"
)

func main() {
\tticketTool, _ := functiontool.New(functiontool.Config{Name: "open_ticket", Description: "d"}, openTicket)
\ta, _ := llmagent.New(llmagent.Config{Name: "helpdesk", Tools: []tool.Tool{ticketTool}})
\t_ = a
}
"""


def test_go_tool_variable_reports_its_config_name() -> None:
    assert _one("main.go", GO_TOOL)[0] == ("open_ticket",)


PY_ADK = """from google.adk.agents import Agent
from google.adk.tools import FunctionTool

def evaluator(x):
    return x

judge_tool = FunctionTool(func=evaluator)
positional = FunctionTool(mask_text)
root = Agent(name="r", model="gemini-3.5-flash", tools=[judge_tool, positional])
"""


def test_python_function_tool_reports_the_wrapped_function_name() -> None:
    assert _one("a.py", PY_ADK)[0] == ("evaluator", "mask_text")


CS_MEAI = """using Microsoft.Agents.AI;
using Microsoft.Extensions.AI;
AIAgent a = client.AsAIAgent(new ChatClientAgentOptions
{ Name = "n", ChatOptions = new ChatOptions { Tools = [AIFunctionFactory.Create(GetLocalTime, "get_local_time"), AIFunctionFactory.Create(AddNumbers)] } });
"""


def test_inline_factory_reports_its_name_argument_or_the_method() -> None:
    assert _one("a.cs", CS_MEAI)[0] == ("AddNumbers", "get_local_time")


def test_unlisted_factory_keeps_the_variable_name() -> None:
    src = TS_TOOL.replace("tool({", "makeTool({").replace(
        "import { Agent, tool }", "import { Agent }"
    )
    assert _one("a.ts", src)[0] == ("lookupOrder",)


def test_two_declared_names_for_one_variable_keep_the_variable_name() -> None:
    src = TS_TOOL.replace(
        "export const a",
        "function other() { const lookupOrder = tool({ name: 'other_name' }); return lookupOrder; }\n"
        "export const a",
    )
    assert _one("a.ts", src)[0] == ("lookupOrder",)


# ---------------------------------------------------------------- handoffs
TS_HANDOFF = """import { Agent } from '@openai/agents';
const billing = new Agent({ name: 'Billing', instructions: 'x' });
export const triage = new Agent({ name: 'Triage', handoffs: [billing] });
"""


def test_handoffs_bind_the_agent_but_are_not_tool_names() -> None:
    found = [f for f in k1("a.ts", TS_HANDOFF) if f.declared_name == "Triage"]
    assert [tuple(t.name for t in f.tools) for f in found] == [()]


# ---------------------------------------------------------------- model provider
def test_positional_model_string_sets_the_provider() -> None:
    src = 'from pydantic_ai import Agent\na = Agent("anthropic:claude-opus-5-5", tools=[lookup])\n'
    assert _one("a.py", src)[1] == "anthropic"


def test_azure_hosting_call_beats_the_model_prefix() -> None:
    src = (
        "from agents import Agent\nfrom openai import AzureOpenAI\n"
        "client = AzureOpenAI()\n"
        'a = Agent(name="a", model="gpt-6", tools=[lookup])\n'
    )
    assert _one("a.py", src)[1] == "azure"


def test_azure_hosting_module_beats_the_model_prefix() -> None:
    src = CS_MEAI.replace(
        "using Microsoft.Agents.AI;", "using Microsoft.Agents.AI;\nusing Azure.AI.Projects;"
    )
    assert _one("a.cs", src)[1] == "azure"


def test_azure_hosting_chain_method_beats_the_signature_default() -> None:
    src = (
        "using Microsoft.Agents.AI;\nusing Microsoft.Extensions.AI;\n"
        'var k = Kernel.CreateBuilder().AddAzureOpenAIChatCompletion("d", "e", "k").Build();\n'
        "AIAgent a = client.AsAIAgent(new ChatClientAgentOptions\n"
        '{ Name = "n", ChatOptions = new ChatOptions { Tools = [Tools.Search] } });\n'
    )
    assert _one("a.cs", src)[1] == "azure"


def test_provider_package_sets_the_provider() -> None:
    src = (
        "from llama_index.core.agent.workflow import FunctionAgent\n"
        "from llama_index.llms.anthropic import Anthropic\n"
        'a = FunctionAgent(tools=[lookup], llm=Anthropic(model="x"))\n'
    )
    assert _one("a.py", src)[1] == "anthropic"


def test_raw_sdk_loop_uses_the_hosting_provider() -> None:
    src = (
        "from openai import AzureOpenAI\nclient = AzureOpenAI()\n\ndef run(messages):\n"
        "    while True:\n"
        '        reply = client.chat.completions.create(model="gpt-4o", messages=messages, tools=T)\n'
        "        msg = reply.choices[0].message\n"
        "        if not msg.tool_calls:\n            return msg.content\n"
        "        for call in msg.tool_calls:\n"
        '            messages.append({"role": "tool", "tool_call_id": call.id, "content": go(call)})\n'
    )
    (f,) = raw("a.py", src)
    assert f.provider == "azure"


# ---------------------------------------------------------------- CI action tool inputs
def _ci_tools(tmp_path: Path, with_block: str) -> list[tuple[str, ...]]:
    wf = (
        "on: push\njobs:\n  j:\n    runs-on: ubuntu-latest\n    steps:\n"
        "      - uses: anthropics/claude-code-action@v1\n        with:\n" + with_block
    )
    root = write_tree(tmp_path / "repo", {".github/workflows/w.yml": wf})
    return [tuple(t.name for t in f.tools) for f in scan(root, policy()).findings]


def test_ci_allowed_tools_input(tmp_path: Path) -> None:
    assert _ci_tools(tmp_path, '          allowed_tools: "Bash(git:*),Read, Glob"\n') == [
        ("Bash", "Glob", "Read")
    ]


def test_ci_claude_args_allowed_tools_flag(tmp_path: Path) -> None:
    block = '          claude_args: "--model m --allowedTools Bash,Edit --max-turns 5"\n'
    assert _ci_tools(tmp_path, block) == [("Bash", "Edit")]


def test_ci_claude_args_flag_with_equals(tmp_path: Path) -> None:
    block = '          claude_args: "--allowed-tools=Read,Write"\n'
    assert _ci_tools(tmp_path, block) == [("Read", "Write")]


def test_ci_expression_gives_no_tool_names(tmp_path: Path) -> None:
    block = "          allowed_tools: ${{ inputs.tools }}\n          claude_args: --allowedTools ${{ inputs.t }}\n"
    assert _ci_tools(tmp_path, block) == [()]
