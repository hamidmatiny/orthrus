"""K1 indirect tool loops: the model call goes through a wrapper (ADR-0042, fix F10)."""

from __future__ import annotations

from pathlib import Path

import pytest

from orthrus.discover.static.raw_sdk import INDIRECT, load_raw
from orthrus.discover.static.scan import scan
from tests.conftest import REPO
from tests.discover.helpers import indirect, parse, policy, write_tree

# A wrapper call that carries tools, in a loop; each tool call the model chose is run by name.
PY = """def run(llm, registry, messages, schemas):
    for turn in range(8):
        reply = llm.chat_with_tools(messages=messages, tools=schemas)
        if not reply.tool_calls:
            return reply
        for call in reply.tool_calls:
            out = registry[call.function.name](call.arguments)
            messages.append({"role": "tool", "tool_call_id": call.id, "content": out})
"""


def found(path: str, source: str) -> list[tuple[int, str, str, str]]:
    return [(f.line_start, f.signature, f.framework, f.anchor) for f in indirect(path, source)]


def test_the_python_wrapper_loop_is_found_at_the_wrapper_call() -> None:
    assert found("a.py", PY) == [(3, INDIRECT, "custom", "reply = llm.chat_with_tools")]
    assert indirect("a.py", PY)[0].declared_name == "reply"


@pytest.mark.parametrize(
    ("old", "new"),
    [
        # no loop around the call
        ("    for turn in range(8):\n        reply", "    if True:\n        reply"),
        # the call carries no tool list
        ("messages=messages, tools=schemas", "messages=messages"),
        # a structured-output retry: the first tool call is taken by index, nothing dispatched
        (
            "        for call in reply.tool_calls:\n"
            "            out = registry[call.function.name](call.arguments)\n",
            "        for call in [reply.tool_calls[0]]:\n            out = call.arguments\n",
        ),
        # the name is only shown in a message
        ("registry[call.function.name](call.arguments)", 'log(f"ran {call.function.name}")'),
        # the loop is over something other than the model's tool calls
        ("for call in reply.tool_calls:", "for call in reply.choices:"),
    ],
)
def test_each_condition_is_needed(old: str, new: str) -> None:
    assert PY.count(old) == 1
    assert found("a.py", PY.replace(old, new)) == []


def test_feedback_names_are_needed_beside_the_dispatch() -> None:
    # The tool calls are held in a bare local, so the dispatch alone names no feedback.
    source = """def run(llm, registry, messages, schemas):
    for turn in range(8):
        reply = llm.chat_with_tools(messages=messages, tools=schemas)
        tool_calls = parse(reply)
        for call in tool_calls:
            out = registry[call.function.name](call.arguments)
            messages.append({"role": "tool", "content": out})
"""
    assert [d.base for d in parse("a.py", source).dispatches] == ["tool_calls"]
    assert indirect("a.py", source) == []
    fed_back = source.replace('"role": "tool",', '"role": "tool", "tool_call_id": call.id,')
    assert [f.line_start for f in indirect("a.py", fed_back)] == [3]


@pytest.mark.parametrize(
    "use",
    [
        "out = run_tool(call.name, call.arguments)",
        "out = run_tool(name=call.name)",
        'match call.name:\n                case "x":\n                    pass',
        'fn = call["function"]["name"]\n            out = registry.get(fn)',
        "fn = call.name\n            out = registry[fn]",
    ],
)
def test_each_use_of_the_name_counts_in_python(use: str) -> None:
    source = PY.replace("out = registry[call.function.name](call.arguments)", use)
    assert [f.line_start for f in indirect("a.py", source)] == [3]


def test_an_unassigned_call_is_named_by_its_callee_and_numbered() -> None:
    source = PY.replace("        reply = llm.chat_with_tools(", "        llm.chat_with_tools(")
    assert [f.declared_name for f in indirect("a.py", source)] == ["chat_with_tools#1"]


def test_a_documented_tool_list_name_counts_as_a_positional_tool_list() -> None:
    plain = PY.replace("messages=messages, tools=schemas", "messages, tools")
    assert [f.line_start for f in indirect("a.py", plain)] == [3]
    undocumented = PY.replace("messages=messages, tools=schemas", "messages, toolSchemas")
    assert indirect("a.py", undocumented) == []


def test_one_finding_per_function_and_none_where_a_k1_finding_is_claimed() -> None:
    twice = PY.replace(
        "        if not reply.tool_calls:",
        "        again = llm.chat_with_tools(messages=messages, tools=schemas)\n"
        "        if not reply.tool_calls:",
    )
    assert [f.line_start for f in indirect("a.py", twice)] == [3]
    assert indirect("a.py", PY, claimed=((3, 3),)) == []
    # another call of the same function (line 8) already holds a K1 finding
    assert indirect("a.py", PY, claimed=((8, 8),)) == []


def test_the_policy_holds_only_the_documented_tool_list_names() -> None:
    assert load_raw(policy()).tool_lists == frozenset({"tools", "functiondeclarations"})


TS = """export async function run(llm, registry, messages, schemas) {
  for (let turn = 0; turn < 8; turn++) {
    const reply = await llm.chatWithTools({ messages, tools: schemas });
    if (!reply.tool_calls) return reply;
    for (const call of reply.tool_calls) {
      const out = await registry[call.function.name](call.arguments);
      messages.push({ role: "tool", tool_call_id: call.id, content: out });
    }
  }
}
"""

GO = """package agent

func (a *Agent) Explore(ctx context.Context, messages []Message) {
	for round := 0; round < 8; round++ {
		choice := a.chat(ctx, chatReq{Messages: messages, Tools: a.tools})
		for _, call := range choice.Message.ToolCalls {
			out := a.Exec(ctx, call.Function.Name, call.Function.Arguments)
			messages = append(messages, Message{Role: "tool", ToolCallID: call.ID, Content: out})
		}
	}
}
"""

JAVA = """class Agent {
  void loop(Client client, List<Message> conv, List<Tool> tools) {
    while (true) {
      Reply reply = client.stream(conv, tools);
      for (ToolCall call : reply.toolCalls()) {
        String out = registry.get(call.getName()).apply(call.arguments());
        conv.add(Message.toolResult(call.id(), out));
      }
    }
  }
}
"""


@pytest.mark.parametrize(
    ("path", "source", "line", "by_index"),
    [
        (
            "a.ts",
            TS,
            3,
            ("for (const call of reply.tool_calls) {", "{ const call = reply.tool_calls[0];"),
        ),
        (
            "a.go",
            GO,
            5,
            (
                "for _, call := range choice.Message.ToolCalls {",
                "{ call := choice.Message.ToolCalls[0]",
            ),
        ),
        (
            "A.java",
            JAVA,
            4,
            (
                "for (ToolCall call : reply.toolCalls()) {",
                "{ ToolCall call = reply.toolCalls().get(0);",
            ),
        ),
    ],
)
def test_ts_go_and_java_loops_are_found_and_by_index_is_not(
    path: str, source: str, line: int, by_index: tuple[str, str]
) -> None:
    assert [f.line_start for f in indirect(path, source)] == [line]
    old, new = by_index
    assert source.count(old) == 1
    assert indirect(path, source.replace(old, new)) == []


@pytest.mark.parametrize(
    ("path", "source", "old", "new"),
    [
        (
            "a.ts",
            TS,
            "registry[call.function.name](call.arguments)",
            "log(`ran ${call.function.name}`)",
        ),
        (
            "a.ts",
            TS,
            "for (const call of reply.tool_calls)",
            "for (const call in reply.tool_calls)",
        ),
        (
            "a.go",
            GO,
            "a.Exec(ctx, call.Function.Name, call.Function.Arguments)",
            'ctx.Value("run " + call.Function.Name)',
        ),
        ("a.go", GO, "for _, call := range", "for call := range"),
        ("A.java", JAVA, "registry.get(call.getName())", 'registry.get("x" + call.getName())'),
        ("A.java", JAVA, "client.stream(conv, tools)", "client.stream(conv, toolSchemas)"),
    ],
)
def test_ts_go_and_java_negatives(path: str, source: str, old: str, new: str) -> None:
    assert source.count(old) == 1
    assert indirect(path, source.replace(old, new)) == []


@pytest.mark.parametrize(
    ("path", "source", "old", "new"),
    [
        ("a.ts", TS, "await registry[call.function.name](call.arguments)", 'call.name === "x"'),
        ("a.ts", TS, "registry[call.function.name](call.arguments)", "run(call.name)"),
        (
            "a.go",
            GO,
            "out := a.Exec(ctx, call.Function.Name, call.Function.Arguments)",
            "out := a.byName[call.Name]",
        ),
        (
            "a.go",
            GO,
            "out := a.Exec(ctx, call.Function.Name, call.Function.Arguments)",
            "n := call.Name\n\t\t\tout := a.run(n)",
        ),
        (
            "A.java",
            JAVA,
            "registry.get(call.getName())",
            'registry.get(call.name().equals("x") ? "a" : "b")',
        ),
        ("A.java", JAVA, "registry.get(call.getName())", "registry.get(call.function.name)"),
    ],
)
def test_ts_go_and_java_name_uses(path: str, source: str, old: str, new: str) -> None:
    assert source.count(old) == 1
    assert len(indirect(path, source.replace(old, new))) == 1


def test_the_ir_records_the_dispatching_loop_per_language() -> None:
    assert [(d.func, d.base) for d in parse("a.py", PY).dispatches] == [("run", "reply.tool_calls")]
    assert [(d.func, d.base) for d in parse("a.ts", TS).dispatches] == [("run", "reply.tool_calls")]
    assert [(d.func, d.base) for d in parse("a.go", GO).dispatches] == [
        ("Explore", "choice.Message.ToolCalls")
    ]
    assert [(d.func, d.base) for d in parse("A.java", JAVA).dispatches] == [
        ("loop", "reply.toolCalls")
    ]


@pytest.mark.parametrize(
    ("path", "source", "old", "new"),
    [
        ("a.py", PY, "for call in reply.tool_calls:", "for call in reply.tool_calls():"),
        (
            "a.ts",
            TS,
            "for (const call of reply.tool_calls)",
            "for (const call of reply.toolCalls())",
        ),
        ("a.go", GO, "range choice.Message.ToolCalls {", "range choice.ToolCalls() {"),
    ],
)
def test_a_collection_read_by_a_call_without_arguments_counts(
    path: str, source: str, old: str, new: str
) -> None:
    assert source.count(old) == 1
    assert len(indirect(path, source.replace(old, new))) == 1


@pytest.mark.parametrize(
    ("path", "source", "old", "new"),
    [
        (
            "a.ts",
            TS,
            "const out = await registry[call.function.name](call.arguments);",
            "switch (call.function.name) { default: break; }",
        ),
        (
            "a.go",
            GO,
            "out := a.Exec(ctx, call.Function.Name, call.Function.Arguments)",
            'switch call.Function.Name {\n\t\t\t}\n\t\t\tout := ""',
        ),
        (
            "A.java",
            JAVA,
            "String out = registry.get(call.getName()).apply(call.arguments());",
            'String out = switch (call.getName()) { default -> "x"; };',
        ),
    ],
)
def test_a_switch_on_the_name_counts(path: str, source: str, old: str, new: str) -> None:
    assert source.count(old) == 1
    assert len(indirect(path, source.replace(old, new))) == 1


def test_a_literal_argument_with_a_tool_key_carries_tools() -> None:
    source = PY.replace(
        "messages=messages, tools=schemas", '{"messages": messages, "tools": schemas}'
    )
    assert [f.line_start for f in indirect("a.py", source)] == [3]


def test_the_scan_reports_an_indirect_loop(tmp_path: Path) -> None:
    root = write_tree(tmp_path / "repo", {"agent/run.py": PY})
    got = [(f.file, f.line_start, f.signature) for f in scan(root, policy()).findings]
    assert got == [("agent/run.py", 3, INDIRECT)]


STOP = PY.replace("            out = registry[call.function.name](call.arguments)\n", "USE\n")


@pytest.mark.parametrize(
    "use",
    [
        '            if call.name == "finish":\n                break',
        '            if call.name == "finish" and call.ok:\n                done = True',
        '            if call.name != "answer":\n                continue',
        '            if (call.name == "answer"):\n                return call.arguments',
        '            fn = call.name\n            if fn == "answer":\n                return None',
    ],
)
def test_a_literal_stop_check_is_not_dispatch(use: str) -> None:
    assert indirect("a.py", STOP.replace("USE", use)) == []


@pytest.mark.parametrize(
    "use",
    [
        # the branch does work
        '            if call.name == "finish":\n                run(call)',
        # an else branch
        '            if call.name == "finish":\n                break\n            else:\n                pass',
        # compared with a value, not a literal
        "            if call.name == wanted:\n                break",
        # an or, not an and
        '            if call.name == "finish" or call.ok:\n                break',
        # a comparison that is not the if's condition
        '            done = call.name == "finish"',
    ],
)
def test_other_comparisons_still_count(use: str) -> None:
    assert [f.line_start for f in indirect("a.py", STOP.replace("USE", use))] == [3]


@pytest.mark.parametrize(
    ("path", "source", "old", "stop", "work"),
    [
        (
            "a.ts",
            TS,
            "const out = await registry[call.function.name](call.arguments);",
            'if (call.name === "answer" && call.ok) { return JSON.parse(call.arguments); }',
            'if (call.name === "answer") { run(call); }',
        ),
        (
            "a.go",
            GO,
            "out := a.Exec(ctx, call.Function.Name, call.Function.Arguments)",
            'if call.Function.Name == "answer" {\n\t\t\t\tdone = true\n\t\t\t}\n\t\t\tout := ""',
            'if call.Function.Name == "answer" {\n\t\t\t\ta.run(call)\n\t\t\t}\n\t\t\tout := ""',
        ),
        (
            "A.java",
            JAVA,
            "String out = registry.get(call.getName()).apply(call.arguments());",
            'if ("answer".equals(call.getName())) { return; }\n        String out = "";',
            'if ("answer".equals(call.getName())) { run(call); }\n        String out = "";',
        ),
        (
            "A.java",
            JAVA,
            "String out = registry.get(call.getName()).apply(call.arguments());",
            'if (call.getName().equals("answer")) break;\n        String out = "";',
            'if (call.getName().equals("answer")) run(call);\n        String out = "";',
        ),
    ],
)
def test_ts_go_and_java_stop_checks(path: str, source: str, old: str, stop: str, work: str) -> None:
    assert source.count(old) == 1
    assert indirect(path, source.replace(old, stop)) == []
    assert len(indirect(path, source.replace(old, work))) == 1


def test_the_two_stop_check_dev_fixtures() -> None:
    base = REPO / "bench/dev/python/indirect"
    retry = (base / "answer_retry.py").read_text(encoding="utf-8")
    registry = (base / "registry_loop.py").read_text(encoding="utf-8")
    assert indirect("answer_retry.py", retry) == []
    assert [f.line_start for f in indirect("registry_loop.py", registry)] == [45]
