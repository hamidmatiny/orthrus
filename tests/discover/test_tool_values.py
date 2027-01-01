"""ADR-0048 F15: tool values written as a call, a chain, a spread, a local's member, or an option
the vendor documents as adding tools; empty collections stay empty."""

from __future__ import annotations

from pathlib import Path

from orthrus.discover.static.scan import scan
from tests.discover.helpers import policy

CS_HEAD = "using Microsoft.Agents.AI;\nusing Microsoft.Extensions.AI;\n\nstatic class A\n{\n"
OFF = (
    "DisableFileMemory = true, DisableTodoProvider = true, DisableAgentSkillsProvider = true, "
    "DisableAgentModeProvider = true, DisableWebSearch = true, "
)


def agents(root: Path, files: dict[str, str]) -> list[tuple[str, int, list[str]]]:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return [
        (f.file, f.line_start, sorted(t.name for t in f.tools))
        for f in scan(root, policy()).findings
        if f.kind == "framework_agent"
    ]


def harness(tools_member: str) -> str:
    """A harness agent with every built-in off; its only tools are ``tools_member``."""
    return (
        CS_HEAD
        + "    static AIAgent M(IChatClient c, W w) =>\n"
        + f"        c.AsHarnessAgent(new HarnessAgentOptions {{ {OFF}{tools_member} }});\n}}\n"
    )


# ---------------------------------------------------------------- C#: values now read as tools
def test_cs_tools_as_a_call_chain_are_bound(tmp_path: Path) -> None:
    text = harness("ChatOptions = new ChatOptions { Tools = w.CreateTools().ToList() }")
    assert agents(tmp_path, {"a.cs": text}) == [("a.cs", 7, ["CreateTools"])]


def test_cs_tools_as_a_spread_are_bound(tmp_path: Path) -> None:
    text = harness("ChatOptions = new ChatOptions { Tools = [.. mcpTools] }")
    assert agents(tmp_path, {"a.cs": text}) == [("a.cs", 7, ["mcpTools"])]


def test_cs_a_collection_constructor_with_elements_names_them(tmp_path: Path) -> None:
    text = harness("ChatOptions = new ChatOptions { Tools = new List<AITool> { a, b } }")
    assert agents(tmp_path, {"a.cs": text}) == [("a.cs", 7, ["a", "b"])]


LOCAL = (
    CS_HEAD
    + "    static AIAgent M(IChatClient client, IList<AITool> tools)\n"
    + "    {\n"
    + "        var options = new HarnessAgentOptions { ChatOptions = new ChatOptions { Tools = tools } };\n"
    + "        return client.AsAIAgent(new ChatClientAgentOptions { ChatOptions = options.ChatOptions });\n"
    + "    }\n}\n"
)


def test_cs_a_member_of_a_local_in_the_same_function_is_read(tmp_path: Path) -> None:
    assert agents(tmp_path, {"a.cs": LOCAL}) == [("a.cs", 9, ["tools"])]


def test_cs_a_local_assigned_after_the_call_is_not_read(tmp_path: Path) -> None:
    text = (
        CS_HEAD
        + "    static AIAgent M(IChatClient client, IList<AITool> tools, HarnessAgentOptions options)\n"
        + "    {\n"
        + "        var agent = client.AsAIAgent(new ChatClientAgentOptions { ChatOptions = options.ChatOptions });\n"
        + "        options = new HarnessAgentOptions { ChatOptions = new ChatOptions { Tools = tools } };\n"
        + "        return agent;\n"
        + "    }\n}\n"
    )
    assert agents(tmp_path, {"a.cs": text}) == []


def test_cs_a_local_in_another_function_is_not_followed(tmp_path: Path) -> None:
    text = (
        CS_HEAD
        + "    static HarnessAgentOptions ToolOptions(AITool lookup)\n"
        + "    {\n"
        + "        var opts = new HarnessAgentOptions { ChatOptions = new ChatOptions { Tools = [lookup] } };\n"
        + "        return opts;\n"
        + "    }\n\n"
        + "    static AIAgent Chat(IChatClient client, HarnessAgentOptions opts) =>\n"
        + "        client.AsAIAgent(new ChatClientAgentOptions { ChatOptions = opts.ChatOptions });\n}\n"
    )
    assert agents(tmp_path, {"a.cs": text}) == []


def test_cs_file_access_store_adds_file_access_tools(tmp_path: Path) -> None:
    text = harness("FileAccessStore = new FileSystemAgentFileStore(root)")
    assert agents(tmp_path, {"a.cs": text}) == [("a.cs", 7, ["file_access"])]


def test_cs_file_access_store_set_to_null_adds_nothing(tmp_path: Path) -> None:
    assert agents(tmp_path, {"a.cs": harness("FileAccessStore = null")}) == []


def test_cs_context_providers_alone_add_no_tools(tmp_path: Path) -> None:
    assert agents(tmp_path, {"a.cs": harness("AIContextProviders = [codeAct]")}) == []


# ---------------------------------------------------------------- C#: empty stays empty
def test_cs_an_empty_list_constructor_gives_no_tools(tmp_path: Path) -> None:
    text = harness("ChatOptions = new ChatOptions { Tools = new List<AITool>() }")
    assert agents(tmp_path, {"a.cs": text}) == []


def test_cs_an_empty_collection_literal_gives_no_tools(tmp_path: Path) -> None:
    text = harness("ChatOptions = new ChatOptions { Tools = [] }")
    assert agents(tmp_path, {"a.cs": text}) == []


# ---------------------------------------------------------------- Python
PY_HEAD = "from agents import Agent\n\n"


def test_py_tools_as_a_call_chain_are_named_by_the_first_call(tmp_path: Path) -> None:
    text = PY_HEAD + 'a = Agent(name="a", tools=registry.load().enabled())\n'
    assert agents(tmp_path, {"a.py": text}) == [("a.py", 3, ["load"])]


def test_py_tools_as_a_spread_are_named_by_what_is_spread(tmp_path: Path) -> None:
    text = PY_HEAD + 'a = Agent(name="a", tools=[*kit.get_tools()])\n'
    assert agents(tmp_path, {"a.py": text}) == [("a.py", 3, ["get_tools"])]


def test_py_a_collection_constructor_with_elements_names_them(tmp_path: Path) -> None:
    text = PY_HEAD + 'a = Agent(name="a", tools=list([lookup, search]))\n'
    assert agents(tmp_path, {"a.py": text}) == [("a.py", 3, ["lookup", "search"])]


def test_py_an_empty_list_constructor_gives_no_tools(tmp_path: Path) -> None:
    text = PY_HEAD + 'a = Agent(name="a", tools=list())\n'
    assert agents(tmp_path, {"a.py": text}) == []


def test_py_an_empty_list_literal_gives_no_tools(tmp_path: Path) -> None:
    text = PY_HEAD + 'a = Agent(name="a", tools=[])\n'
    assert agents(tmp_path, {"a.py": text}) == []


def test_py_a_call_with_no_arguments_that_is_not_a_collection_still_counts(tmp_path: Path) -> None:
    text = PY_HEAD + 'a = Agent(name="a", tools=get_tools())\n'
    assert agents(tmp_path, {"a.py": text}) == [("a.py", 3, ["get_tools"])]


# ---------------------------------------------------------------- TypeScript
TS_HEAD = 'import { Agent } from "@openai/agents";\n\n'


def test_ts_tools_as_a_call_chain_are_named_by_the_first_call(tmp_path: Path) -> None:
    text = TS_HEAD + 'const a = new Agent({ name: "a", tools: registry.load().enabled() });\n'
    assert agents(tmp_path, {"a.ts": text}) == [("a.ts", 3, ["load"])]


def test_ts_tools_as_a_spread_are_named_by_what_is_spread(tmp_path: Path) -> None:
    text = TS_HEAD + 'const a = new Agent({ name: "a", tools: [...kit.getTools()] });\n'
    assert agents(tmp_path, {"a.ts": text}) == [("a.ts", 3, ["getTools"])]
