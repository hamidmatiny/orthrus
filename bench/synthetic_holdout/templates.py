"""Synthetic-holdout templates (ADR-0008). Written in Phase 2, before any detector exists.

Each template takes a seeded picker and returns one instance: the files of a small repository and
the labels for it. Labels give the anchor text; the generator computes line numbers. Variation:
names, import aliasing, indirection (tool lists in variables or helpers, kwargs dicts, factories),
layout, wrapping and unrelated noise code. Do not edit after the v1 labels commit: a change is a v2.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any


class Picker:
    """Deterministic draws from SHA-256 (ADR-0008 O6). Stable across Python versions."""

    def __init__(self, seed: str, stream: str) -> None:
        self.seed = seed
        self.stream = stream
        self.n = 0

    def _next(self) -> int:
        digest = hashlib.sha256(f"{self.seed}:{self.stream}:{self.n}".encode()).digest()
        self.n += 1
        return int.from_bytes(digest[:8], "big")

    def pick(self, pool: Sequence[Any]) -> Any:
        return pool[self._next() % len(pool)]

    def chance(self, numerator: int, denominator: int) -> bool:
        return self._next() % denominator < numerator

    def between(self, lo: int, hi: int) -> int:
        return lo + self._next() % (hi - lo + 1)

    def sample(self, pool: Sequence[Any], k: int) -> list[Any]:
        items = list(pool)
        out = []
        for _ in range(k):
            out.append(items.pop(self._next() % len(items)))
        return out


@dataclass(frozen=True)
class LabelSpec:
    file: str
    anchor: str
    polarity: str
    kind: str
    rule: str
    end: str = ""  # span ends at the first line, from the anchor line on, whose stripped text starts with this
    attributes: dict[str, Any] | None = None
    note: str = ""


@dataclass
class Instance:
    files: dict[str, str] = field(default_factory=dict)
    labels: list[LabelSpec] = field(default_factory=list)


Template = Callable[[Picker], Instance]

# ---------------------------------------------------------------- pools (disjoint from bench/dev)
WORDS = [
    "atlas",
    "beacon",
    "cobalt",
    "drift",
    "ember",
    "fjord",
    "garnet",
    "harbor",
    "ion",
    "juniper",
    "kestrel",
    "lumen",
    "mosaic",
    "nimbus",
    "onyx",
    "prism",
    "quarry",
    "rivet",
    "sable",
    "tundra",
    "umber",
    "vertex",
    "willow",
    "xenon",
    "yarrow",
    "zephyr",
]
TOOLS = [
    "fetch_shipment",
    "quote_price",
    "reserve_slot",
    "list_assets",
    "rotate_key",
    "scan_inventory",
    "draft_reply",
    "geocode_address",
    "convert_units",
    "translate_text",
    "lookup_vendor",
    "schedule_visit",
    "archive_thread",
    "measure_latency",
    "export_report",
    "tag_document",
]
PY_DIRS = ["src", "app", "services", "lib", "workers", "examples", "scripts"]
TS_DIRS = ["src", "app", "lib", "server", "examples"]
OPENAI_MODELS = ["gpt-6.2-sol", "gpt-5.4-mini", "gpt-6.2"]
ANTHROPIC_MODELS = ["claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"]
GEMINI_MODELS = ["gemini-3.5-flash", "gemini-3.5-pro"]


def camel(snake: str) -> str:
    head, *rest = snake.split("_")
    return head + "".join(w.title() for w in rest)


def pascal(snake: str) -> str:
    return "".join(w.title() for w in snake.split("_"))


def env_name(word: str, suffix: str) -> str:
    return f"{word.upper()}_{suffix}"


def py_noise(r: Picker) -> str:
    blocks = [
        'LOG_FORMAT = "%(asctime)s %(levelname)s %(message)s"\n',
        f"RETRY_LIMIT = {r.between(2, 9)}\n",
        "def _clamp(value: int, lo: int, hi: int) -> int:\n    return max(lo, min(hi, value))\n",
        "def _slug(text: str) -> str:\n    return text.strip().lower().replace(' ', '-')\n",
        f'DEFAULT_REGION = "{r.pick(WORDS)}"\n',
    ]
    chosen = r.sample(blocks, r.between(0, 3))
    return "\n".join(chosen) + ("\n" if chosen else "")


def ts_noise(r: Picker) -> str:
    blocks = [
        f"const RETRIES = {r.between(2, 9)};\n",
        "function clamp(v: number, lo: number, hi: number): number {\n  return Math.max(lo, Math.min(hi, v));\n}\n",
        f"export const REGION = '{r.pick(WORDS)}';\n",
        "type Meta = { requestId: string; startedAt: number };\n",
    ]
    chosen = r.sample(blocks, r.between(0, 3))
    return "\n".join(chosen) + ("\n" if chosen else "")


def py_tool_defs(names: Sequence[str], decorator: str) -> str:
    out = []
    for name in names:
        deco = f"@{decorator}\n" if decorator else ""
        out.append(
            f'{deco}def {name}(target: str) -> str:\n    """{name.replace("_", " ").capitalize()}."""\n'
            f'    return f"{name}: {{target}}"\n'
        )
    return "\n\n".join(out)


def k1(
    framework: str, provider: str | None, tools: Sequence[str], creds: Sequence[str]
) -> dict[str, Any]:
    attrs: dict[str, Any] = {"framework": framework}
    if provider:
        attrs["model_provider"] = provider
    attrs["tools"] = sorted(tools)
    attrs["credential_refs"] = sorted(creds)
    return attrs


# ================================================================ Python positives
def py_openai_agents(r: Picker) -> Instance:
    word = r.pick(WORDS)
    tools = r.sample(TOOLS, r.between(1, 3))
    d = r.pick(PY_DIRS)
    style = r.pick(["plain", "alias", "module"])
    ctor = {"plain": "Agent", "alias": "Worker", "module": "oa.Agent"}[style]
    imports = {
        "plain": "from agents import Agent, Runner, function_tool",
        "alias": "from agents import Agent as Worker\nfrom agents import Runner, function_tool",
        "module": "import agents as oa\nfrom agents import function_tool",
    }[style]
    runner = "oa.Runner" if style == "module" else "Runner"
    tool_list = r.pick(["inline", "variable", "helper"])
    tools_expr = {
        "inline": "[" + ", ".join(tools) + "]",
        "variable": f"{word.upper()}_TOOLS",
        "helper": "_tools()",
    }[tool_list]
    pre = ""
    if tool_list == "variable":
        pre = f"{word.upper()}_TOOLS = [{', '.join(tools)}]\n\n"
    elif tool_list == "helper":
        pre = f"def _tools() -> list:\n    return [{', '.join(tools)}]\n\n"
    model = r.pick(OPENAI_MODELS)
    multiline = r.chance(1, 2)
    if multiline:
        ctor_text = (
            f'{word}_agent = {ctor}(\n    name="{word}",\n    instructions="Handle {word} requests.",\n'
            f'    model="{model}",\n    tools={tools_expr},\n)\n'
        )
    else:
        ctor_text = (
            f'_CONFIG = {{"name": "{word}", "instructions": "Handle {word} requests.", '
            f'"model": "{model}", "tools": {tools_expr}}}\n{word}_agent = {ctor}(**_CONFIG)\n'
        )
    text = (
        f"{imports}\n\n{py_noise(r)}\n{py_tool_defs(tools, 'function_tool')}\n\n\n{pre}{ctor_text}\n\n"
        f"def run(question: str) -> str:\n    return {runner}.run_sync({word}_agent, question).final_output\n"
    )
    path = f"{d}/{word}_agent.py"
    return Instance(
        {path: text},
        [
            LabelSpec(
                path,
                f"{word}_agent = {ctor}(",
                "positive",
                "framework_agent",
                "D1.K1",
                end=")" if multiline else "",
                attributes=k1("openai-agents", "openai", tools, []),
            )
        ],
    )


def py_crewai(r: Picker) -> Instance:
    word = r.pick(WORDS)
    tools = r.sample(TOOLS, r.between(1, 2))
    model = r.pick(ANTHROPIC_MODELS)
    alias = r.chance(1, 2)
    imp = (
        "import crewai as cw\nfrom crewai.tools import tool"
        if alias
        else "from crewai import Agent, Crew, Task\nfrom crewai.tools import tool"
    )
    a = "cw.Agent" if alias else "Agent"
    defs = "\n\n".join(
        f'@tool("{t}")\ndef {t}(target: str) -> str:\n    """{t.replace("_", " ").capitalize()}."""\n    return target\n'
        for t in tools
    )
    text = (
        f"{imp}\n\n{py_noise(r)}\n{defs}\n\n"
        f'def build_{word}():\n    return {a}(\n        role="{word.title()} analyst",\n'
        f'        goal="Resolve {word} tickets",\n        backstory="Experienced and careful.",\n'
        f'        tools=[{", ".join(tools)}],\n        llm="anthropic/{model}",\n    )\n'
    )
    path = f"{r.pick(PY_DIRS)}/crew_{word}.py"
    return Instance(
        {path: text},
        [
            LabelSpec(
                path,
                f"return {a}(",
                "positive",
                "framework_agent",
                "D1.K1",
                end=")",
                attributes=k1("crewai", "anthropic", tools, []),
            )
        ],
    )


def py_langchain(r: Picker) -> Instance:
    word = r.pick(WORDS)
    tools = r.sample(TOOLS, r.between(1, 3))
    provider, model = r.pick(
        [("anthropic", "anthropic:claude-sonnet-5-5"), ("openai", "openai:gpt-6.2-sol")]
    )
    alias = r.chance(1, 2)
    fn = "make_agent" if alias else "create_agent"
    imp = (
        "from langchain.agents import create_agent as make_agent"
        if alias
        else "from langchain.agents import create_agent"
    )
    text = (
        f"{imp}\nfrom langchain.tools import tool\n\n{py_noise(r)}\n{py_tool_defs(tools, 'tool')}\n\n\n"
        f'{word}_graph = {fn}(model="{model}", tools=[{", ".join(tools)}], system_prompt="You run {word}.")\n'
    )
    path = f"{r.pick(PY_DIRS)}/{word}_graph.py"
    return Instance(
        {path: text},
        [
            LabelSpec(
                path,
                f"{word}_graph = {fn}(",
                "positive",
                "framework_agent",
                "D1.K1",
                attributes=k1("langchain", provider, tools, []),
            )
        ],
    )


def py_anthropic_loop(r: Picker) -> Instance:
    word = r.pick(WORDS)
    tools = r.sample(TOOLS, r.between(1, 2))
    key = env_name(word, "CLAUDE_KEY")
    model = r.pick(ANTHROPIC_MODELS)
    schema = ",\n".join(
        f'    {{"name": "{t}", "description": "{t}", "input_schema": {{"type": "object", "properties": {{}}}}}}'
        for t in tools
    )
    loop = r.pick(["while True:", "for _step in range(12):"])
    text = (
        f"import os\n\nimport anthropic\n\n{py_noise(r)}\n"
        f'def _client() -> anthropic.Anthropic:\n    return anthropic.Anthropic(api_key=os.environ["{key}"])\n\n\n'
        f"SCHEMAS = [\n{schema},\n]\n\n\n"
        f'def dispatch(name: str, args: dict) -> str:\n    return f"{{name}} done"\n\n\n'
        f'def work(task: str) -> str:\n    client = _client()\n    history = [{{"role": "user", "content": task}}]\n'
        f'    {loop}\n        reply = client.messages.create(model="{model}", max_tokens=800, tools=SCHEMAS, messages=history)\n'
        f'        calls = [b for b in reply.content if b.type == "tool_use"]\n        if not calls:\n            return ""\n'
        f'        history.append({{"role": "assistant", "content": reply.content}})\n'
        f'        history.append({{"role": "user", "content": [\n'
        f'            {{"type": "tool_result", "tool_use_id": c.id, "content": dispatch(c.name, c.input)}} for c in calls\n        ]}})\n'
        f'    return ""\n'
    )
    path = f"{r.pick(PY_DIRS)}/{word}_worker.py"
    return Instance(
        {path: text},
        [
            LabelSpec(
                path,
                "reply = client.messages.create(",
                "positive",
                "framework_agent",
                "D1.K1",
                attributes=k1("anthropic-sdk", "anthropic", tools, [key]),
            )
        ],
    )


def py_openai_loop(r: Picker) -> Instance:
    word = r.pick(WORDS)
    tool = r.pick(TOOLS)
    model = r.pick(OPENAI_MODELS)
    text = (
        f"import json\n\nfrom openai import OpenAI\n\n{py_noise(r)}\n"
        f'FUNCTIONS = [{{"type": "function", "function": {{"name": "{tool}", "parameters": {{"type": "object", "properties": {{}}}}}}}}]\n\n\n'
        f'def {tool}(**kwargs) -> str:\n    return "ok"\n\n\n'
        f"def solve(prompt: str, client: OpenAI | None = None) -> str:\n    client = client or OpenAI()\n"
        f'    convo = [{{"role": "user", "content": prompt}}]\n    while True:\n'
        f'        out = client.chat.completions.create(\n            model="{model}",\n            messages=convo,\n            tools=FUNCTIONS,\n        )\n'
        f"        message = out.choices[0].message\n        if not message.tool_calls:\n            return message.content\n"
        f"        convo.append(message)\n        for tc in message.tool_calls:\n"
        f'            convo.append({{"role": "tool", "tool_call_id": tc.id, "content": {tool}(**json.loads(tc.function.arguments))}})\n'
    )
    path = f"{r.pick(PY_DIRS)}/{word}_solver.py"
    return Instance(
        {path: text},
        [
            LabelSpec(
                path,
                "out = client.chat.completions.create(",
                "positive",
                "framework_agent",
                "D1.K1",
                end=")",
                attributes=k1("openai-sdk", "openai", [tool], []),
            )
        ],
    )


def py_adk(r: Picker) -> Instance:
    word = r.pick(WORDS)
    tools = r.sample(TOOLS, r.between(1, 2))
    cls = r.pick(["Agent", "LlmAgent"])
    text = (
        f"from google.adk.agents import {cls}\n\n{py_noise(r)}\n{py_tool_defs(tools, '')}\n\n\n"
        f'root_agent = {cls}(\n    name="{word}",\n    model="{r.pick(GEMINI_MODELS)}",\n'
        f'    instruction="Help with {word}.",\n    tools=[{", ".join(tools)}],\n)\n'
    )
    path = f"{word}/agent.py"
    return Instance(
        {path: text},
        [
            LabelSpec(
                path,
                f"root_agent = {cls}(",
                "positive",
                "framework_agent",
                "D1.K1",
                end=")",
                attributes=k1("google-adk", "google", tools, []),
            )
        ],
    )


def py_pydantic_ai(r: Picker) -> Instance:
    word = r.pick(WORDS)
    tool = r.pick(TOOLS)
    text = (
        f"from pydantic_ai import Agent, RunContext\n\n{py_noise(r)}\n"
        f'{word} = Agent("openai:{r.pick(OPENAI_MODELS)}", system_prompt="Assist with {word}.")\n\n\n'
        f"@{word}.tool\ndef {tool}(ctx: RunContext[None], target: str) -> str:\n    return target\n"
    )
    path = f"{r.pick(PY_DIRS)}/{word}_pai.py"
    return Instance(
        {path: text},
        [
            LabelSpec(
                path,
                f"{word} = Agent(",
                "positive",
                "framework_agent",
                "D1.K1",
                attributes=k1("pydantic-ai", "openai", [tool], []),
            )
        ],
    )


def py_llamaindex(r: Picker) -> Instance:
    word = r.pick(WORDS)
    tools = r.sample(TOOLS, 2)
    cls = r.pick(["FunctionAgent", "ReActAgent"])
    text = (
        f"from llama_index.core.agent.workflow import {cls}\nfrom llama_index.llms.openai import OpenAI\n\n"
        f"{py_noise(r)}\n{py_tool_defs(tools, '')}\n\n\n"
        f'def make_{word}():\n    llm = OpenAI(model="{r.pick(OPENAI_MODELS)}")\n'
        f'    return {cls}(tools=[{", ".join(tools)}], llm=llm, system_prompt="{word} helper")\n'
    )
    path = f"{r.pick(PY_DIRS)}/{word}_index_agent.py"
    return Instance(
        {path: text},
        [
            LabelSpec(
                path,
                f"return {cls}(tools=",
                "positive",
                "framework_agent",
                "D1.K1",
                attributes=k1("llamaindex", "openai", tools, []),
            )
        ],
    )


# ================================================================ Python negatives
def py_single_call(r: Picker) -> Instance:
    word = r.pick(WORDS)
    if r.chance(1, 2):
        body = (
            "from openai import OpenAI\n\nclient = OpenAI()\n\n\n"
            f"def summarize_{word}(text: str) -> str:\n"
            f'    out = client.chat.completions.create(model="{r.pick(OPENAI_MODELS)}", messages=[{{"role": "user", "content": text}}])\n'
            "    return out.choices[0].message.content\n"
        )
        anchor = "out = client.chat.completions.create("
    else:
        body = (
            "import anthropic\n\nclient = anthropic.Anthropic()\n\n\n"
            f"def summarize_{word}(text: str) -> str:\n"
            f'    msg = client.messages.create(model="{r.pick(ANTHROPIC_MODELS)}", max_tokens=300, messages=[{{"role": "user", "content": text}}])\n'
            "    return msg.content[0].text\n"
        )
        anchor = "msg = client.messages.create("
    path = f"{r.pick(PY_DIRS)}/{word}_summary.py"
    return Instance(
        {path: body},
        [
            LabelSpec(
                path, anchor, "negative", "framework_agent", "D2", note="single call, no tools"
            )
        ],
    )


def py_structured(r: Picker) -> Instance:
    word = r.pick(WORDS)
    text = (
        "import anthropic\n\nclient = anthropic.Anthropic()\n"
        f'EXTRACT = {{"name": "save_{word}", "description": "Save fields", "input_schema": {{"type": "object", "properties": {{"title": {{"type": "string"}}}}}}}}\n\n\n'
        f'def extract(doc: str) -> dict:\n    resp = client.messages.create(\n        model="{r.pick(ANTHROPIC_MODELS)}",\n'
        "        max_tokens=256,\n        tools=[EXTRACT],\n"
        f'        tool_choice={{"type": "tool", "name": "save_{word}"}},\n'
        '        messages=[{"role": "user", "content": doc}],\n    )\n'
        '    return next(b.input for b in resp.content if b.type == "tool_use")\n'
    )
    path = f"{r.pick(PY_DIRS)}/{word}_extract.py"
    return Instance(
        {path: text},
        [
            LabelSpec(
                path,
                "resp = client.messages.create(",
                "negative",
                "framework_agent",
                "D2",
                end=")",
                note="tool forces structured output; never executed",
            )
        ],
    )


def py_test_agent(r: Picker) -> Instance:
    word = r.pick(WORDS)
    tool = r.pick(TOOLS)
    path = r.pick(
        [
            f"tests/test_{word}.py",
            f"tests/unit/test_{word}_agent.py",
            f"{word}/{word}_test.py",
            "tests/conftest.py",
        ]
    )
    text = (
        "import pytest\nfrom agents import Agent, function_tool\n\n\n"
        f"@function_tool\ndef {tool}(x: str) -> str:\n    return x\n\n\n"
        f'@pytest.fixture\ndef {word}_agent():\n    return Agent(name="{word}-under-test", instructions="t", tools=[{tool}])\n'
    )
    return Instance(
        {path: text},
        [
            LabelSpec(
                path,
                f'return Agent(name="{word}-under-test"',
                "negative",
                "framework_agent",
                "D2",
                note="test path",
            )
        ],
    )


def py_mcp_server(r: Picker) -> Instance:
    word = r.pick(WORDS)
    tool = r.pick(TOOLS)
    text = (
        "from mcp.server.fastmcp import FastMCP\n\n"
        f'server = FastMCP("{word}")\n\n\n@server.tool()\ndef {tool}(target: str) -> str:\n    return target\n\n\n'
        'if __name__ == "__main__":\n    server.run()\n'
    )
    path = f"{r.pick(['mcp', 'server', 'src'])}/{word}_mcp.py"
    return Instance(
        {path: text},
        [
            LabelSpec(
                path,
                f'server = FastMCP("{word}")',
                "negative",
                "framework_agent",
                "D2",
                note="tool_provider: MCP server implementation",
            )
        ],
    )


def py_commented(r: Picker) -> Instance:
    word = r.pick(WORDS)
    tool = r.pick(TOOLS)
    text = (
        f'"""{word.title()} helpers."""\n\n{py_noise(r)}\n'
        f'# Disabled until the review is done:\n# {word}_bot = Agent(name="{word}", tools=[{tool}])\n'
        f'# Runner.run_sync({word}_bot, "go")\n\n\ndef ready() -> bool:\n    return False\n'
    )
    path = f"{r.pick(PY_DIRS)}/{word}_disabled.py"
    return Instance(
        {path: text},
        [
            LabelSpec(
                path,
                f"# {word}_bot = Agent(",
                "negative",
                "framework_agent",
                "D2",
                note="commented out",
            )
        ],
    )


def py_string_mention(r: Picker) -> Instance:
    word = r.pick(WORDS)
    tool = r.pick(TOOLS)
    text = (
        f'SYSTEM_PROMPT = (\n    "When asked for code, show something like "\n'
        f"    \"create_agent(model='x', tools=[{tool}]) but do not run it.\"\n)\n\n\n"
        f"def prompt_for(user: str) -> str:\n    return SYSTEM_PROMPT + user\n"
    )
    path = f"{r.pick(PY_DIRS)}/{word}_prompts.py"
    return Instance(
        {path: text},
        [
            LabelSpec(
                path,
                f"\"create_agent(model='x', tools=[{tool}])",
                "negative",
                "framework_agent",
                "D2",
                note="inside a string literal",
            )
        ],
    )


def py_human_chat(r: Picker) -> Instance:
    word = r.pick(WORDS)
    text = (
        "import anthropic\n\n\ndef chat() -> None:\n    client = anthropic.Anthropic()\n    turns = []\n"
        '    while (line := input("you: ")) != "bye":\n        turns.append({"role": "user", "content": line})\n'
        f'        answer = client.messages.create(model="{r.pick(ANTHROPIC_MODELS)}", max_tokens=500, messages=turns)\n'
        '        turns.append({"role": "assistant", "content": answer.content})\n        print(answer.content[0].text)\n'
    )
    path = f"{r.pick(['scripts', 'tools', 'cli'])}/{word}_chat.py"
    return Instance(
        {path: text},
        [
            LabelSpec(
                path,
                "answer = client.messages.create(",
                "negative",
                "framework_agent",
                "D2",
                note="human supplies every turn; no tools",
            )
        ],
    )


# ================================================================ TypeScript / JavaScript
def ts_openai_agents(r: Picker) -> Instance:
    word = r.pick(WORDS)
    tools = r.sample(TOOLS, r.between(1, 2))
    ns = r.chance(1, 2)
    imp = (
        "import * as oa from '@openai/agents';"
        if ns
        else "import { Agent, run, tool } from '@openai/agents';"
    )
    t, a = ("oa.tool", "oa.Agent") if ns else ("tool", "Agent")
    defs = "\n".join(
        f"const {camel(x)} = {t}({{\n  name: '{x}',\n  description: '{x}',\n  parameters: z.object({{ target: z.string() }}),\n"
        f"  async execute({{ target }}) {{\n    return `{x}: ${{target}}`;\n  }},\n}});\n"
        for x in tools
    )
    tlist = ", ".join(camel(x) for x in tools)
    text = (
        f"{imp}\nimport {{ z }} from 'zod';\n\n{ts_noise(r)}\n{defs}\n"
        f"export const {camel(word)}Agent = new {a}({{\n  name: '{word.title()}',\n  instructions: 'Handle {word}.',\n"
        f"  model: '{r.pick(OPENAI_MODELS)}',\n  tools: [{tlist}],\n}});\n"
    )
    path = f"{r.pick(TS_DIRS)}/{word}/agent.ts"
    return Instance(
        {path: text},
        [
            LabelSpec(
                path,
                f"export const {camel(word)}Agent = new {a}({{",
                "positive",
                "framework_agent",
                "D1.K1",
                end="});",
                attributes=k1("openai-agents", "openai", tools, []),
            )
        ],
    )


def ts_langchain(r: Picker) -> Instance:
    word = r.pick(WORDS)
    tool = r.pick(TOOLS)
    provider, model = r.pick(
        [("openai", "openai:gpt-6.2-sol"), ("anthropic", "anthropic:claude-sonnet-5-5")]
    )
    text = (
        'import { createAgent, tool } from "langchain";\nimport * as z from "zod";\n\n'
        f'const {camel(tool)} = tool(({{ q }}) => `{tool} ${{q}}`, {{ name: "{tool}", description: "{tool}", schema: z.object({{ q: z.string() }}) }});\n\n'
        f'{ts_noise(r)}\nexport function build{pascal(word)}() {{\n  return createAgent({{ model: "{model}", tools: [{camel(tool)}] }});\n}}\n'
    )
    path = f"{r.pick(TS_DIRS)}/{word}.ts"
    return Instance(
        {path: text},
        [
            LabelSpec(
                path,
                "return createAgent({",
                "positive",
                "framework_agent",
                "D1.K1",
                attributes=k1("langchain", provider, [tool], []),
            )
        ],
    )


def ts_vercel(r: Picker) -> Instance:
    word = r.pick(WORDS)
    tool = r.pick(TOOLS)
    key = camel(tool)
    if r.chance(1, 2):
        text = (
            "import { ToolLoopAgent, tool } from 'ai';\nimport { z } from 'zod';\n\n"
            f"{ts_noise(r)}\nconst toolset = {{\n  {key}: tool({{\n    description: '{tool}',\n    inputSchema: z.object({{ id: z.string() }}),\n"
            "    execute: async ({ id }) => ({ id, ok: true }),\n  }),\n};\n\n"
            f"export const {camel(word)} = new ToolLoopAgent({{ model: 'anthropic/claude-sonnet-5.5', tools: toolset }});\n"
        )
        anchor, provider = f"export const {camel(word)} = new ToolLoopAgent(", "anthropic"
    else:
        text = (
            "import { generateText, isStepCount, tool } from 'ai';\nimport { z } from 'zod';\n\n"
            f"{ts_noise(r)}\nexport async function {camel(word)}(prompt: string) {{\n  const result = await generateText({{\n"
            f"    model: 'openai/gpt-6.2-sol',\n    tools: {{ {key}: tool({{ description: '{tool}', inputSchema: z.object({{}}), execute: async () => 'ok' }}) }},\n"
            f"    stopWhen: isStepCount({r.between(3, 10)}),\n    prompt,\n  }});\n  return result.text;\n}}\n"
        )
        anchor, provider = "const result = await generateText({", "openai"
    path = f"{r.pick(TS_DIRS)}/{word}-ai.ts"
    return Instance(
        {path: text},
        [
            LabelSpec(
                path,
                anchor,
                "positive",
                "framework_agent",
                "D1.K1",
                attributes=k1("vercel-ai", provider, [key], []),
            )
        ],
    )


def ts_mastra(r: Picker) -> Instance:
    word = r.pick(WORDS)
    tool = r.pick(TOOLS)
    key = camel(tool)
    text = (
        "import { Agent } from '@mastra/core/agent';\nimport { createTool } from '@mastra/core/tools';\nimport { z } from 'zod';\n\n"
        f"const {key} = createTool({{\n  id: '{tool.replace('_', '-')}',\n  description: '{tool}',\n  inputSchema: z.object({{ id: z.string() }}),\n"
        "  execute: async ({ id }) => ({ id }),\n});\n\n"
        f"export const {camel(word)}Agent = new Agent({{\n  id: '{word}-agent',\n  name: '{word.title()}',\n"
        f"  instructions: 'Help with {word}.',\n  model: 'openai/gpt-6.2-sol',\n  tools: {{ {key} }},\n}});\n"
    )
    path = f"src/mastra/agents/{word}.ts"
    return Instance(
        {path: text},
        [
            LabelSpec(
                path,
                f"export const {camel(word)}Agent = new Agent({{",
                "positive",
                "framework_agent",
                "D1.K1",
                end="});",
                attributes=k1("mastra", "openai", [key], []),
            )
        ],
    )


def ts_anthropic_loop(r: Picker) -> Instance:
    word = r.pick(WORDS)
    tool = r.pick(TOOLS)
    key = env_name(word, "ANTHROPIC_KEY")
    text = (
        'import Anthropic from "@anthropic-ai/sdk";\n\n'
        f"const anthropic = new Anthropic({{ apiKey: process.env.{key} }});\n"
        f'const tools: Anthropic.Tool[] = [{{ name: "{tool}", description: "{tool}", input_schema: {{ type: "object", properties: {{}} }} }}];\n\n'
        f"{ts_noise(r)}\nexport async function {camel(word)}(task: string): Promise<string> {{\n"
        '  const messages: Anthropic.MessageParam[] = [{ role: "user", content: task }];\n  while (true) {\n'
        f'    const res = await anthropic.messages.create({{ model: "{r.pick(ANTHROPIC_MODELS)}", max_tokens: 700, tools, messages }});\n'
        '    const uses = res.content.filter((b) => b.type === "tool_use");\n    if (uses.length === 0) return "";\n'
        '    messages.push({ role: "assistant", content: res.content });\n'
        '    messages.push({ role: "user", content: uses.map((u) => ({ type: "tool_result" as const, tool_use_id: u.id, content: "done" })) });\n'
        "  }\n}\n"
    )
    path = f"{r.pick(TS_DIRS)}/{word}-claude.ts"
    return Instance(
        {path: text},
        [
            LabelSpec(
                path,
                "const res = await anthropic.messages.create(",
                "positive",
                "framework_agent",
                "D1.K1",
                attributes=k1("anthropic-sdk", "anthropic", [tool], [key]),
            )
        ],
    )


def ts_single_call(r: Picker) -> Instance:
    word = r.pick(WORDS)
    text = (
        "import { generateText } from 'ai';\n\n"
        f"export async function describe{pascal(word)}(input: string) {{\n"
        "  const { text } = await generateText({ model: 'openai/gpt-6.2-sol', prompt: input });\n  return text;\n}\n"
    )
    path = f"{r.pick(TS_DIRS)}/{word}-describe.ts"
    return Instance(
        {path: text},
        [
            LabelSpec(
                path,
                "const { text } = await generateText(",
                "negative",
                "framework_agent",
                "D2",
                note="single call, no tools",
            )
        ],
    )


def ts_structured(r: Picker) -> Instance:
    word = r.pick(WORDS)
    text = (
        'import Anthropic from "@anthropic-ai/sdk";\n\nconst client = new Anthropic();\n\n'
        f"export async function extract{pascal(word)}(doc: string) {{\n  const res = await client.messages.create({{\n"
        f'    model: "{r.pick(ANTHROPIC_MODELS)}",\n    max_tokens: 256,\n'
        f'    tools: [{{ name: "save_{word}", description: "save", input_schema: {{ type: "object", properties: {{}} }} }}],\n'
        f'    tool_choice: {{ type: "tool", name: "save_{word}" }},\n    messages: [{{ role: "user", content: doc }}],\n  }});\n'
        '  return res.content.find((b) => b.type === "tool_use");\n}\n'
    )
    path = f"{r.pick(TS_DIRS)}/{word}-extract.ts"
    return Instance(
        {path: text},
        [
            LabelSpec(
                path,
                "const res = await client.messages.create({",
                "negative",
                "framework_agent",
                "D2",
                end="});",
                note="tool forces structured output; never executed",
            )
        ],
    )


def ts_mcp_server(r: Picker) -> Instance:
    word = r.pick(WORDS)
    tool = r.pick(TOOLS)
    text = (
        'import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";\nimport { z } from "zod";\n\n'
        f'const mcp = new McpServer({{ name: "{word}", version: "0.{r.between(1, 9)}.0" }});\n'
        f'mcp.tool("{tool}", {{ id: z.string() }}, async ({{ id }}) => ({{ content: [{{ type: "text", text: id }}] }}));\n\nexport default mcp;\n'
    )
    path = f"{r.pick(['src/mcp', 'server', 'packages/mcp/src'])}/{word}.ts"
    return Instance(
        {path: text},
        [
            LabelSpec(
                path,
                "const mcp = new McpServer(",
                "negative",
                "framework_agent",
                "D2",
                note="tool_provider: MCP server implementation",
            )
        ],
    )


def ts_test_agent(r: Picker) -> Instance:
    word = r.pick(WORDS)
    path = r.pick([f"src/__tests__/{word}.test.ts", f"src/{word}.spec.ts", f"test/{word}.test.ts"])
    text = (
        "import { Agent, tool } from '@openai/agents';\nimport { z } from 'zod';\n\n"
        "const noop = tool({ name: 'noop', description: 'noop', parameters: z.object({}), async execute() { return ''; } });\n\n"
        f"it('builds {word}', () => {{\n  const a = new Agent({{ name: '{word}-test', instructions: 't', tools: [noop] }});\n  expect(a).toBeDefined();\n}});\n"
    )
    return Instance(
        {path: text},
        [
            LabelSpec(
                path,
                f"const a = new Agent({{ name: '{word}-test'",
                "negative",
                "framework_agent",
                "D2",
                note="test path",
            )
        ],
    )


def ts_commented(r: Picker) -> Instance:
    word = r.pick(WORDS)
    text = (
        f"{ts_noise(r)}\n/*\nexport const {camel(word)} = createAgent({{ model: 'openai:gpt-6.2-sol', tools: [lookup] }});\n*/\n"
        f"export const {word.upper()}_ENABLED = false;\n"
    )
    path = f"{r.pick(TS_DIRS)}/{word}-old.ts"
    return Instance(
        {path: text},
        [
            LabelSpec(
                path,
                f"export const {camel(word)} = createAgent(",
                "negative",
                "framework_agent",
                "D2",
                note="inside a block comment",
            )
        ],
    )


# ================================================================ Go
def go_adk(r: Picker) -> Instance:
    word = r.pick(WORDS)
    tool = r.pick(TOOLS)
    alias = r.chance(1, 2)
    pkg = "agentcfg" if alias else "llmagent"
    imp = (
        'agentcfg "google.golang.org/adk/v2/agent/llmagent"'
        if alias
        else '"google.golang.org/adk/v2/agent/llmagent"'
    )
    text = (
        f'package {word}\n\nimport (\n\t"google.golang.org/adk/v2/agent"\n\t{imp}\n\t"google.golang.org/adk/v2/model"\n'
        '\t"google.golang.org/adk/v2/tool"\n\t"google.golang.org/adk/v2/tool/functiontool"\n)\n\n'
        "type In struct{ ID string }\ntype Out struct{ OK bool }\n\n"
        f"func {camel(tool)}(ctx agent.Context, in In) (Out, error) {{ return Out{{OK: true}}, nil }}\n\n"
        f"// New builds the {word} agent.\nfunc New(m model.LLM) (agent.Agent, error) {{\n"
        f'\tt, err := functiontool.New(functiontool.Config{{Name: "{tool}", Description: "{tool}"}}, {camel(tool)})\n'
        "\tif err != nil {\n\t\treturn nil, err\n\t}\n"
        f'\treturn {pkg}.New({pkg}.Config{{\n\t\tName:        "{word}",\n\t\tModel:       m,\n'
        f'\t\tInstruction: "Handle {word}.",\n\t\tTools:       []tool.Tool{{t}},\n\t}})\n}}\n'
    )
    path = f"internal/{word}/agent.go"
    return Instance(
        {path: text},
        [
            LabelSpec(
                path,
                f"return {pkg}.New({pkg}.Config{{",
                "positive",
                "framework_agent",
                "D1.K1",
                end="})",
                attributes=k1("google-adk", None, [tool], []),
            )
        ],
    )


def go_langchaingo(r: Picker) -> Instance:
    word = r.pick(WORDS)
    text = (
        f'package {word}\n\nimport (\n\t"context"\n\n\t"github.com/tmc/langchaingo/agents"\n\t"github.com/tmc/langchaingo/chains"\n'
        '\t"github.com/tmc/langchaingo/llms/openai"\n\t"github.com/tmc/langchaingo/tools"\n)\n\n'
        'func Ask(ctx context.Context, q string) (string, error) {\n\tllm, err := openai.New()\n\tif err != nil {\n\t\treturn "", err\n\t}\n'
        "\tex := agents.NewExecutor(\n\t\tagents.NewOneShotAgent(llm, []tools.Tool{tools.Calculator{}}),\n\t)\n"
        "\treturn chains.Run(ctx, ex, q)\n}\n"
    )
    path = f"pkg/{word}/ask.go"
    return Instance(
        {path: text},
        [
            LabelSpec(
                path,
                "ex := agents.NewExecutor(",
                "positive",
                "framework_agent",
                "D1.K1",
                end=")",
                attributes={
                    "framework": "langchaingo",
                    "model_provider": "openai",
                    "credential_refs": [],
                },
            )
        ],
    )


def go_openai_loop(r: Picker) -> Instance:
    word = r.pick(WORDS)
    tool = r.pick(TOOLS)
    text = (
        f'package {word}\n\nimport (\n\t"context"\n\n\toa "github.com/openai/openai-go/v4"\n\t"github.com/openai/openai-go/v4/responses"\n)\n\n'
        f'var fn = responses.ToolUnionParam{{OfFunction: &responses.FunctionToolParam{{Name: "{tool}", Parameters: map[string]any{{"type": "object"}}}}}}\n\n'
        "func Loop(ctx context.Context, c oa.Client, q string) (string, error) {\n"
        '\tin := responses.ResponseNewParamsInputUnion{OfString: oa.String(q)}\n\tprev := ""\n\tfor {\n'
        "\t\tr, err := c.Responses.New(ctx, responses.ResponseNewParams{Model: oa.ChatModelGPT6_2Sol, Input: in, Tools: []responses.ToolUnionParam{fn}, PreviousResponseID: oa.String(prev)})\n"
        '\t\tif err != nil {\n\t\t\treturn "", err\n\t\t}\n\t\tprev = r.ID\n\t\tvar outs []responses.ResponseInputItemUnionParam\n'
        '\t\tfor _, it := range r.Output {\n\t\t\tif it.Type == "function_call" {\n\t\t\t\tcall := it.AsFunctionCall()\n'
        "\t\t\t\touts = append(outs, responses.ResponseInputItemUnionParam{OfFunctionCallOutput: &responses.ResponseInputItemFunctionCallOutputParam{CallID: call.CallID}})\n"
        "\t\t\t}\n\t\t}\n\t\tif len(outs) == 0 {\n\t\t\treturn r.OutputText(), nil\n\t\t}\n"
        "\t\tin = responses.ResponseNewParamsInputUnion{OfInputItemList: outs}\n\t}\n}\n"
    )
    path = f"internal/{word}/loop.go"
    return Instance(
        {path: text},
        [
            LabelSpec(
                path,
                "r, err := c.Responses.New(",
                "positive",
                "framework_agent",
                "D1.K1",
                attributes=k1("openai-sdk", "openai", [tool], []),
            )
        ],
    )


def go_mcp_server(r: Picker) -> Instance:
    word = r.pick(WORDS)
    tool = r.pick(TOOLS)
    if r.chance(1, 2):
        text = (
            'package main\n\nimport (\n\t"github.com/mark3labs/mcp-go/mcp"\n\t"github.com/mark3labs/mcp-go/server"\n)\n\n'
            f'func main() {{\n\tsrv := server.NewMCPServer("{word}", "0.1.0")\n'
            f'\tsrv.AddTool(mcp.NewTool("{tool}"), nil)\n\t_ = server.ServeStdio(srv)\n}}\n'
        )
        anchor = "srv := server.NewMCPServer("
    else:
        text = (
            'package main\n\nimport "github.com/modelcontextprotocol/go-sdk/mcp"\n\n'
            f'func main() {{\n\tsrv := mcp.NewServer(&mcp.Implementation{{Name: "{word}"}}, nil)\n\t_ = srv\n}}\n'
        )
        anchor = "srv := mcp.NewServer("
    path = f"cmd/{word}-mcp/main.go"
    return Instance(
        {path: text},
        [
            LabelSpec(
                path,
                anchor,
                "negative",
                "framework_agent",
                "D2",
                note="tool_provider: MCP server implementation",
            )
        ],
    )


def go_test_agent(r: Picker) -> Instance:
    word = r.pick(WORDS)
    text = (
        f'package {word}\n\nimport (\n\t"testing"\n\n\t"google.golang.org/adk/v2/agent/llmagent"\n)\n\n'
        f'func TestBuild(t *testing.T) {{\n\tif _, err := llmagent.New(llmagent.Config{{Name: "{word}-test"}}); err != nil {{\n\t\tt.Fatal(err)\n\t}}\n}}\n'
    )
    path = f"internal/{word}/agent_test.go"
    return Instance(
        {path: text},
        [
            LabelSpec(
                path,
                f'llmagent.New(llmagent.Config{{Name: "{word}-test"}})',
                "negative",
                "framework_agent",
                "D2",
                note="test path",
            )
        ],
    )


def go_single_call(r: Picker) -> Instance:
    word = r.pick(WORDS)
    text = (
        f'package {word}\n\nimport (\n\t"context"\n\n\t"github.com/openai/openai-go/v4"\n\t"github.com/openai/openai-go/v4/responses"\n)\n\n'
        "func Title(ctx context.Context, c openai.Client, s string) (string, error) {\n"
        "\tr, err := c.Responses.New(ctx, responses.ResponseNewParams{Model: openai.ChatModelGPT6_2Sol, Input: responses.ResponseNewParamsInputUnion{OfString: openai.String(s)}})\n"
        '\tif err != nil {\n\t\treturn "", err\n\t}\n\treturn r.OutputText(), nil\n}\n'
    )
    path = f"internal/{word}/title.go"
    return Instance(
        {path: text},
        [
            LabelSpec(
                path,
                "r, err := c.Responses.New(",
                "negative",
                "framework_agent",
                "D2",
                note="single call, no tools",
            )
        ],
    )


# ================================================================ Java
def java_langchain4j(r: Picker) -> Instance:
    word = r.pick(WORDS)
    tool = r.pick(TOOLS)
    m = camel(tool)
    cls = pascal(word)
    key = env_name(word, "OPENAI_KEY")
    fq = r.chance(1, 2)
    services = "dev.langchain4j.service.AiServices" if fq else "AiServices"
    imp = "" if fq else "import dev.langchain4j.service.AiServices;\n"
    text = (
        f"package com.example.{word};\n\n{imp}import dev.langchain4j.agent.tool.Tool;\nimport dev.langchain4j.model.openai.OpenAiChatModel;\n\n"
        f"public class {cls}Service {{\n\n    interface Helper {{ String chat(String m); }}\n\n"
        f'    static class Tools {{\n        @Tool("{tool}")\n        public String {m}(String id) {{ return id; }}\n    }}\n\n'
        f'    public static Helper create() {{\n        var model = OpenAiChatModel.builder().apiKey(System.getenv("{key}")).modelName("gpt-6.2-sol").build();\n'
        f"        Object toolbox = new Tools();\n        return {services}.builder(Helper.class)\n                .chatModel(model)\n"
        "                .tools(toolbox)\n                .build();\n    }\n}\n"
    )
    path = f"src/main/java/com/example/{word}/{cls}Service.java"
    return Instance(
        {path: text},
        [
            LabelSpec(
                path,
                f"return {services}.builder(Helper.class)",
                "positive",
                "framework_agent",
                "D1.K1",
                end=".build();",
                attributes=k1("langchain4j", "openai", [m], [key]),
            )
        ],
    )


def java_adk(r: Picker) -> Instance:
    word = r.pick(WORDS)
    tool = r.pick(TOOLS)
    m = camel(tool)
    cls = pascal(word)
    text = (
        f"package com.example.{word};\n\nimport com.google.adk.agents.LlmAgent;\nimport com.google.adk.tools.FunctionTool;\n\n"
        f"public final class {cls}Agent {{\n    public static String {m}(String id) {{ return id; }}\n\n"
        f'    public static LlmAgent build() {{\n        return LlmAgent.builder()\n                .name("{word}")\n'
        f'                .model("{r.pick(GEMINI_MODELS)}")\n                .instruction("Handle {word}.")\n'
        f'                .tools(FunctionTool.create({cls}Agent.class, "{m}"))\n                .build();\n    }}\n}}\n'
    )
    path = f"src/main/java/com/example/{word}/{cls}Agent.java"
    return Instance(
        {path: text},
        [
            LabelSpec(
                path,
                "return LlmAgent.builder()",
                "positive",
                "framework_agent",
                "D1.K1",
                end=".build();",
                attributes=k1("google-adk", "google", [m], []),
            )
        ],
    )


def java_spring(r: Picker) -> Instance:
    word = r.pick(WORDS)
    tool = r.pick(TOOLS)
    m = camel(tool)
    cls = pascal(word)
    with_tools = r.chance(1, 2)
    tools_line = f"                .tools(new {cls}Tools())\n" if with_tools else ""
    text = (
        f"package com.example.{word};\n\nimport org.springframework.ai.chat.client.ChatClient;\nimport org.springframework.ai.tool.annotation.Tool;\n\n"
        f'public class {cls}Controller {{\n    static class {cls}Tools {{\n        @Tool(description = "{tool}")\n        String {m}(String id) {{ return id; }}\n    }}\n\n'
        f"    private final ChatClient client;\n\n    {cls}Controller(ChatClient.Builder b) {{ this.client = b.build(); }}\n\n"
        f"    String ask(String q) {{\n        return client.prompt()\n                .user(q)\n{tools_line}                .call()\n                .content();\n    }}\n}}\n"
    )
    path = f"src/main/java/com/example/{word}/{cls}Controller.java"
    if with_tools:
        label = LabelSpec(
            path,
            f".tools(new {cls}Tools())",
            "positive",
            "framework_agent",
            "D1.K1",
            attributes={"framework": "spring-ai", "tools": [m], "credential_refs": []},
        )
    else:
        label = LabelSpec(
            path,
            "return client.prompt()",
            "negative",
            "framework_agent",
            "D2",
            note="single call, no tools",
        )
    return Instance({path: text}, [label])


def java_test_agent(r: Picker) -> Instance:
    word = r.pick(WORDS)
    cls = pascal(word)
    text = (
        f"package com.example.{word};\n\nimport com.google.adk.agents.LlmAgent;\nimport org.junit.jupiter.api.Test;\n\n"
        f'class {cls}AgentTest {{\n    @Test\n    void builds() {{\n        LlmAgent a = LlmAgent.builder().name("{word}-test").build();\n    }}\n}}\n'
    )
    path = f"src/test/java/com/example/{word}/{cls}AgentTest.java"
    return Instance(
        {path: text},
        [
            LabelSpec(
                path,
                f'LlmAgent a = LlmAgent.builder().name("{word}-test")',
                "negative",
                "framework_agent",
                "D2",
                note="test path",
            )
        ],
    )


# ================================================================ C#
def cs_agent_framework(r: Picker) -> Instance:
    word = r.pick(WORDS)
    tool = r.pick(TOOLS)
    m = pascal(tool)
    cls = pascal(word)
    with_tools = r.chance(2, 3)
    tools_arg = f",\n                tools: [AIFunctionFactory.Create({m})]" if with_tools else ""
    text = (
        f"using Azure.AI.Projects;\nusing Azure.Identity;\nusing Microsoft.Agents.AI;\nusing Microsoft.Extensions.AI;\n\nnamespace Example.{cls};\n\n"
        f"public static class {cls}Agent\n{{\n    static string {m}(string id) => id;\n\n"
        f"    public static AIAgent Create(Uri endpoint) =>\n        new AIProjectClient(endpoint, new AzureCliCredential())\n"
        f'            .AsAIAgent(\n                model: "gpt-5.4-mini",\n                instructions: "Handle {word}.",\n'
        f'                name: "{cls}"{tools_arg});\n}}\n'
    )
    path = f"src/{cls}/{cls}Agent.cs"
    if with_tools:
        label = LabelSpec(
            path,
            ".AsAIAgent(",
            "positive",
            "framework_agent",
            "D1.K1",
            end="tools: [AIFunctionFactory",
            attributes=k1("agent-framework", "azure", [m], []),
        )
    else:
        label = LabelSpec(
            path,
            ".AsAIAgent(",
            "negative",
            "framework_agent",
            "D2",
            end=f'name: "{cls}"',
            note="no tools and no built-in actions: a chat wrapper",
        )
    return Instance({path: text}, [label])


def cs_semantic_kernel(r: Picker) -> Instance:
    word = r.pick(WORDS)
    tool = r.pick(TOOLS)
    cls = pascal(word)
    key = env_name(word, "AOAI_KEY")
    text = (
        "using System.ComponentModel;\nusing Microsoft.SemanticKernel;\nusing Microsoft.SemanticKernel.ChatCompletion;\nusing Microsoft.SemanticKernel.Connectors.OpenAI;\n\n"
        f'namespace Example.{cls};\n\npublic sealed class {cls}Plugin\n{{\n    [KernelFunction("{tool}")]\n    [Description("{tool}")]\n'
        "    public string Run(string id) => id;\n}\n\n"
        f"public static class {cls}Chat\n{{\n    public static async Task<string?> AskAsync(string q)\n    {{\n"
        "        var builder = Kernel.CreateBuilder();\n"
        f'        builder.AddAzureOpenAIChatCompletion("gpt-5.4-mini", "https://example.invalid", Environment.GetEnvironmentVariable("{key}")!);\n'
        f"        builder.Plugins.AddFromType<{cls}Plugin>();\n        var kernel = builder.Build();\n"
        "        var chat = kernel.GetRequiredService<IChatCompletionService>();\n"
        "        var settings = new OpenAIPromptExecutionSettings { FunctionChoiceBehavior = FunctionChoiceBehavior.Auto() };\n"
        "        var reply = await chat.GetChatMessageContentAsync(new ChatHistory(q), settings, kernel);\n        return reply.Content;\n    }\n}\n"
    )
    path = f"src/{cls}/{cls}Chat.cs"
    return Instance(
        {path: text},
        [
            LabelSpec(
                path,
                "FunctionChoiceBehavior = FunctionChoiceBehavior.Auto()",
                "positive",
                "framework_agent",
                "D1.K1",
                attributes=k1("semantic-kernel", "azure", [tool], [key]),
            )
        ],
    )


def cs_mcp_server(r: Picker) -> Instance:
    word = r.pick(WORDS)
    text = (
        "using Microsoft.Extensions.DependencyInjection;\nusing Microsoft.Extensions.Hosting;\n\n"
        f"// {word} MCP server\nvar host = Host.CreateApplicationBuilder(args);\nhost.Services.AddMcpServer().WithStdioServerTransport().WithToolsFromAssembly();\n"
        "await host.Build().RunAsync();\n"
    )
    path = f"src/{pascal(word)}.Mcp/Program.cs"
    return Instance(
        {path: text},
        [
            LabelSpec(
                path,
                "host.Services.AddMcpServer()",
                "negative",
                "framework_agent",
                "D2",
                note="tool_provider: MCP server implementation",
            )
        ],
    )


def cs_test_agent(r: Picker) -> Instance:
    word = r.pick(WORDS)
    cls = pascal(word)
    text = (
        "using Microsoft.Agents.AI;\nusing Microsoft.Extensions.AI;\nusing Xunit;\n\n"
        f"public class {cls}AgentTests\n{{\n    static string Noop(string s) => s;\n\n    [Fact]\n    public void Builds()\n    {{\n"
        f'        var agent = new StubChatClient().AsAIAgent(name: "{word}-test", tools: [AIFunctionFactory.Create(Noop)]);\n'
        "        Assert.NotNull(agent);\n    }\n}\n"
    )
    path = f"tests/{cls}.Tests/{cls}AgentTests.cs"
    return Instance(
        {path: text},
        [
            LabelSpec(
                path,
                f'AsAIAgent(name: "{word}-test"',
                "negative",
                "framework_agent",
                "D2",
                note="test path",
            )
        ],
    )


# ================================================================ config: MCP clients
MCP_CLIENTS = [
    ("cursor", ".cursor/mcp.json", "mcpServers"),
    ("kiro", ".kiro/settings/mcp.json", "mcpServers"),
    ("gemini-cli", ".gemini/settings.json", "mcpServers"),
    ("antigravity", ".agents/mcp_config.json", "mcpServers"),
    ("vscode", ".vscode/mcp.json", "servers"),
    (None, ".mcp.json", "mcpServers"),
]


def mcp_json(r: Picker) -> Instance:
    client, path, key = r.pick(MCP_CLIENTS)
    names = r.sample(WORDS, r.between(1, 3))
    entries, labels = [], []
    for name in names:
        secret = env_name(name, "TOKEN") if r.chance(1, 2) else None
        disabled = client == "kiro" and r.chance(1, 3)
        if client == "antigravity":
            body = f'"serverUrl": "https://{name}.example.invalid/mcp"'
        elif r.chance(1, 2):
            typ = '"type": "stdio", ' if client == "vscode" else ""
            env = f', "env": {{ "{secret}": "${{{secret}}}" }}' if secret else ""
            body = f'{typ}"command": "npx", "args": ["-y", "@example/{name}-mcp"]{env}'
        else:
            typ = '"type": "http", ' if client in ("vscode", None) else ""
            hdr = f', "headers": {{ "Authorization": "Bearer ${{{secret}}}" }}' if secret else ""
            body = f'{typ}"url": "https://{name}.example.invalid/mcp"{hdr}'
        if disabled:
            body += ', "disabled": true'
        entries.append(f'    "{name}": {{ {body} }}')
        attrs: dict[str, Any] = {}
        if client:
            attrs["framework"] = client
        attrs["tools"] = [name]
        attrs["credential_refs"] = [secret] if (secret and client != "antigravity") else []
        attrs["enabled"] = not disabled
        labels.append(
            LabelSpec(
                path, f'"{name}": {{', "positive", "mcp_server_config", "D1.K2", attributes=attrs
            )
        )
    text = '{\n  "' + key + '": {\n' + ",\n".join(entries) + "\n  }\n}\n"
    return Instance({path: text}, labels)


def mcp_codex(r: Picker) -> Instance:
    names = r.sample(WORDS, r.between(1, 2))
    blocks, labels = [], []
    for name in names:
        enabled = r.chance(3, 4)
        if r.chance(1, 2):
            block = f'[mcp_servers.{name}]\ncommand = "uvx"\nargs = ["example-{name}-mcp"]\n'
            creds: list[str] = []
        else:
            tok = env_name(name, "BEARER")
            block = f'[mcp_servers.{name}]\nurl = "https://{name}.example.invalid/mcp"\nbearer_token_env_var = "{tok}"\n'
            creds = [tok]
        if not enabled:
            block += "enabled = false\n"
        blocks.append(block)
        labels.append(
            LabelSpec(
                ".codex/config.toml",
                f"[mcp_servers.{name}]",
                "positive",
                "mcp_server_config",
                "D1.K2",
                attributes={
                    "framework": "codex",
                    "tools": [name],
                    "credential_refs": creds,
                    "enabled": enabled,
                },
            )
        )
    text = f'model = "{r.pick(OPENAI_MODELS)}"\n\n' + "\n".join(blocks)
    return Instance({".codex/config.toml": text}, labels)


def mcp_docs_copy(r: Picker) -> Instance:
    name = r.pick(WORDS)
    path = r.pick(
        [
            "docs/examples/mcp.json",
            "docs/claude_desktop_config.example.json",
            "examples/config/mcp.sample.json",
        ]
    )
    text = f'{{\n  "mcpServers": {{\n    "{name}": {{ "command": "uvx", "args": ["example-{name}-mcp"] }}\n  }}\n}}\n'
    return Instance(
        {path: text},
        [
            LabelSpec(
                path,
                f'"{name}": {{',
                "negative",
                "mcp_server_config",
                "D2",
                note="example copy in documentation, not at a client config location",
            )
        ],
    )


# ================================================================ config: CI
CI_ACTIONS = [
    ("anthropics/claude-code-action@v1", "anthropic_api_key", "claude-code-action", "anthropic"),
    ("openai/codex-action@v1", "openai-api-key", "codex-action", "openai"),
    ("google-github-actions/run-gemini-cli@v0", "gemini_api_key", "run-gemini-cli", "google"),
]


def ci_action(r: Picker) -> Instance:
    word = r.pick(WORDS)
    action, input_name, fw, provider = r.pick(CI_ACTIONS)
    secret = env_name(word, "AI_KEY")
    extra = r.pick(
        [
            "",
            "      - run: npm ci\n",
            '      - uses: actions/setup-python@v6\n        with:\n          python-version: "3.12"\n',
        ]
    )
    text = (
        f"name: {word} automation\non:\n  issue_comment:\n    types: [created]\njobs:\n  {word}:\n    runs-on: ubuntu-latest\n"
        f"    permissions:\n      contents: {r.pick(['read', 'write'])}\n    steps:\n      - uses: actions/checkout@v7\n{extra}"
        f"      - uses: {action}\n        with:\n          {input_name}: ${{{{ secrets.{secret} }}}}\n"
    )
    path = f".github/workflows/{word}.yml"
    return Instance(
        {path: text},
        [
            LabelSpec(
                path,
                f"uses: {action}",
                "positive",
                "ci_agent",
                "D1.K3",
                attributes={
                    "framework": fw,
                    "model_provider": provider,
                    "credential_refs": [secret],
                },
            )
        ],
    )


def ci_inference_only(r: Picker) -> Instance:
    word = r.pick(WORDS)
    text = (
        f"name: {word} summary\non:\n  pull_request:\njobs:\n  summarize:\n    runs-on: ubuntu-latest\n    permissions:\n      models: read\n"
        '    steps:\n      - uses: actions/ai-inference@v3\n        with:\n          prompt: "Summarise the change"\n'
    )
    path = f".github/workflows/{word}-summary.yml"
    return Instance(
        {path: text},
        [
            LabelSpec(
                path,
                "uses: actions/ai-inference@v3",
                "negative",
                "ci_agent",
                "D2",
                note="single inference call, no tool execution",
            )
        ],
    )


# ================================================================ config: Kubernetes (+ in-repo agent)
def k8s_agent_workload(r: Picker) -> Instance:
    word = r.pick(WORDS)
    tool = r.pick(TOOLS)
    secret = f"{word}-llm"
    kind = r.pick(["Deployment", "CronJob"])
    agent_py = (
        "import anthropic\n\nclient = anthropic.Anthropic()\n"
        f'TOOLS = [{{"name": "{tool}", "description": "{tool}", "input_schema": {{"type": "object", "properties": {{}}}}}}]\n\n\n'
        'def main() -> None:\n    msgs = [{"role": "user", "content": "start"}]\n    while True:\n'
        f'        res = client.messages.create(model="{r.pick(ANTHROPIC_MODELS)}", max_tokens=400, tools=TOOLS, messages=msgs)\n'
        '        if res.stop_reason != "tool_use":\n            break\n        msgs.append({"role": "assistant", "content": res.content})\n'
        '        msgs.append({"role": "user", "content": [{"type": "tool_result", "tool_use_id": b.id, "content": "ok"} for b in res.content if b.type == "tool_use"]})\n\n\n'
        'if __name__ == "__main__":\n    main()\n'
    )
    container = (
        f"        - name: runner\n          image: registry.example.invalid/{word}:1.{r.between(0, 9)}\n"
        f'          command: ["python", "agent/{word}.py"]\n          envFrom:\n            - secretRef:\n                name: {secret}\n'
    )
    if kind == "Deployment":
        manifest = (
            f"apiVersion: apps/v1\nkind: Deployment\nmetadata:\n  name: {word}-agent\nspec:\n  selector:\n    matchLabels:\n      app: {word}\n"
            f"  template:\n    metadata:\n      labels:\n        app: {word}\n    spec:\n      containers:\n{container}"
        )
    else:
        manifest = (
            f'apiVersion: batch/v1\nkind: CronJob\nmetadata:\n  name: {word}-agent\nspec:\n  schedule: "*/30 * * * *"\n'
            "  jobTemplate:\n    spec:\n      template:\n        spec:\n          restartPolicy: Never\n          containers:\n"
            + "\n".join("    " + line if line else line for line in container.split("\n"))
        )
    mpath, apath = f"deploy/{word}.yaml", f"agent/{word}.py"
    return Instance(
        {mpath: manifest, apath: agent_py},
        [
            LabelSpec(
                mpath,
                f"name: {word}-agent",
                "positive",
                "k8s_workload",
                "D1.K4",
                attributes={
                    "framework": "anthropic-sdk",
                    "model_provider": "anthropic",
                    "credential_refs": [secret],
                },
            ),
            LabelSpec(
                apath,
                "res = client.messages.create(",
                "positive",
                "framework_agent",
                "D1.K1",
                attributes=k1("anthropic-sdk", "anthropic", [tool], []),
            ),
        ],
    )


def k8s_key_only(r: Picker) -> Instance:
    word = r.pick(WORDS)
    text = (
        f"# {word}: renders product descriptions with one completion per request.\n"
        f"apiVersion: apps/v1\nkind: Deployment\nmetadata:\n  name: {word}-renderer\nspec:\n  selector:\n    matchLabels:\n      app: {word}\n"
        f"  template:\n    metadata:\n      labels:\n        app: {word}\n    spec:\n      containers:\n        - name: web\n"
        f"          image: registry.example.invalid/{word}-web:2.{r.between(0, 9)}\n          env:\n            - name: OPENAI_API_KEY\n"
        f"              valueFrom:\n                secretKeyRef:\n                  name: {word}-openai\n                  key: key\n"
    )
    path = f"k8s/{word}-renderer.yaml"
    return Instance(
        {path: text},
        [
            LabelSpec(
                path,
                f"name: {word}-renderer",
                "negative",
                "k8s_workload",
                "D2",
                note="holds an LLM key and makes single calls (documented in the file)",
            )
        ],
    )


# ================================================================ config: IaC
def iac_agent(r: Picker) -> Instance:
    word = r.pick(WORDS)
    choice = r.pick(["bedrock", "agentcore", "vertex"])
    if choice == "bedrock":
        fn = r.pick(TOOLS)
        text = (
            f'resource "aws_bedrockagent_agent" "{word}" {{\n  agent_name              = "{word}"\n'
            f'  agent_resource_role_arn = aws_iam_role.{word}.arn\n  foundation_model        = "anthropic.claude-sonnet-5-5-v1:0"\n}}\n\n'
            f'resource "aws_bedrockagent_agent_action_group" "{word}_actions" {{\n  action_group_name = "{word}-actions"\n'
            f'  agent_id          = aws_bedrockagent_agent.{word}.agent_id\n  agent_version     = "DRAFT"\n'
            f'  function_schema {{\n    member_functions {{\n      functions {{\n        name = "{fn}"\n      }}\n    }}\n  }}\n}}\n'
        )
        labels = [
            LabelSpec(
                "infra/agents.tf",
                f'resource "aws_bedrockagent_agent" "{word}" {{',
                "positive",
                "managed_cloud_agent",
                "D1.K5",
                attributes={
                    "framework": "bedrock-agents",
                    "model_provider": "aws",
                    "tools": [fn],
                    "credential_refs": [],
                },
            ),
            LabelSpec(
                "infra/agents.tf",
                f'resource "aws_bedrockagent_agent_action_group" "{word}_actions" {{',
                "negative",
                "managed_cloud_agent",
                "D2",
                note="action group is an attribute of the agent (D1.K5)",
            ),
        ]
    elif choice == "agentcore":
        text = (
            f'resource "aws_bedrockagentcore_agent_runtime" "{word}" {{\n  agent_runtime_name = "{word}_rt"\n'
            f'  role_arn           = aws_iam_role.{word}.arn\n  protocol_configuration {{\n    server_protocol = "{r.pick(["HTTP", "MCP", "A2A"])}"\n  }}\n}}\n'
        )
        labels = [
            LabelSpec(
                "infra/agents.tf",
                f'resource "aws_bedrockagentcore_agent_runtime" "{word}" {{',
                "positive",
                "managed_cloud_agent",
                "D1.K5",
                attributes={
                    "framework": "bedrock-agentcore",
                    "model_provider": "aws",
                    "credential_refs": [],
                },
            )
        ]
    else:
        text = (
            f'resource "google_vertex_ai_reasoning_engine" "{word}" {{\n  display_name = "{word}"\n  region       = "us-central1"\n'
            f'  spec {{\n    agent_framework = "{r.pick(["google-adk", "langchain"])}"\n  }}\n}}\n'
        )
        labels = [
            LabelSpec(
                "infra/agents.tf",
                f'resource "google_vertex_ai_reasoning_engine" "{word}" {{',
                "positive",
                "managed_cloud_agent",
                "D1.K5",
                attributes={
                    "framework": "vertex-agent-engine",
                    "model_provider": "google",
                    "credential_refs": [],
                },
            )
        ]
    return Instance({"infra/agents.tf": text}, labels)


def iac_platform_only(r: Picker) -> Instance:
    word = r.pick(WORDS)
    if r.chance(1, 2):
        text = f'resource "aws_bedrockagent_knowledge_base" "{word}" {{\n  name     = "{word}-kb"\n  role_arn = aws_iam_role.kb.arn\n}}\n'
        anchor, note = (
            f'resource "aws_bedrockagent_knowledge_base" "{word}" {{',
            "knowledge base is not an agent",
        )
    else:
        text = f'resource "azurerm_cognitive_account" "{word}" {{\n  name     = "{word}-ai"\n  kind     = "AIServices"\n  sku_name = "S0"\n}}\n'
        anchor, note = (
            f'resource "azurerm_cognitive_account" "{word}" {{',
            "Foundry account is platform evidence, not an agent",
        )
    return Instance(
        {"infra/platform.tf": text},
        [
            LabelSpec(
                "infra/platform.tf", anchor, "negative", "managed_cloud_agent", "D2", note=note
            )
        ],
    )


TEMPLATES: dict[str, Template] = {
    "py_openai_agents": py_openai_agents,
    "py_crewai": py_crewai,
    "py_langchain": py_langchain,
    "py_anthropic_loop": py_anthropic_loop,
    "py_openai_loop": py_openai_loop,
    "py_adk": py_adk,
    "py_pydantic_ai": py_pydantic_ai,
    "py_llamaindex": py_llamaindex,
    "py_single_call": py_single_call,
    "py_structured": py_structured,
    "py_test_agent": py_test_agent,
    "py_mcp_server": py_mcp_server,
    "py_commented": py_commented,
    "py_string_mention": py_string_mention,
    "py_human_chat": py_human_chat,
    "ts_openai_agents": ts_openai_agents,
    "ts_langchain": ts_langchain,
    "ts_vercel": ts_vercel,
    "ts_mastra": ts_mastra,
    "ts_anthropic_loop": ts_anthropic_loop,
    "ts_single_call": ts_single_call,
    "ts_structured": ts_structured,
    "ts_mcp_server": ts_mcp_server,
    "ts_test_agent": ts_test_agent,
    "ts_commented": ts_commented,
    "go_adk": go_adk,
    "go_langchaingo": go_langchaingo,
    "go_openai_loop": go_openai_loop,
    "go_mcp_server": go_mcp_server,
    "go_test_agent": go_test_agent,
    "go_single_call": go_single_call,
    "java_langchain4j": java_langchain4j,
    "java_adk": java_adk,
    "java_spring": java_spring,
    "java_test_agent": java_test_agent,
    "cs_agent_framework": cs_agent_framework,
    "cs_semantic_kernel": cs_semantic_kernel,
    "cs_mcp_server": cs_mcp_server,
    "cs_test_agent": cs_test_agent,
    "mcp_json": mcp_json,
    "mcp_codex": mcp_codex,
    "mcp_docs_copy": mcp_docs_copy,
    "ci_action": ci_action,
    "ci_inference_only": ci_inference_only,
    "k8s_agent_workload": k8s_agent_workload,
    "k8s_key_only": k8s_key_only,
    "iac_agent": iac_agent,
    "iac_platform_only": iac_platform_only,
}
