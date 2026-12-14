"""K1 tool loops over a tool-bound model handle (ADR-0027, fix F09a)."""

from __future__ import annotations

import re

import pytest

from orthrus.discover.static.bound_loop import handles, load_bound
from tests.conftest import REPO
from tests.discover.helpers import bound, parse, policy

HEAD = "from langchain_core.messages import HumanMessage, ToolMessage\n\n"

# The documented shape: bind, invoke in a loop, look the chosen tool up by name, run it, send
# the result back as a ToolMessage.
LOOP = (
    HEAD
    + """def answer(chat, tools, question):
    handle = chat.bind_tools(tools)
    registry = {t.name: t for t in tools}
    messages = [HumanMessage(content=question)]
    while True:
        reply = handle.invoke(messages)
        if not reply.tool_calls:
            return reply
        for call in reply.tool_calls:
            out = registry[call["name"]].invoke(call["args"])
            messages.append(ToolMessage(content=str(out), tool_call_id=call["id"]))
"""
)


def lines_of(findings):
    return [(f.line_start, f.signature, f.framework) for f in findings]


def test_the_documented_loop_is_found_at_the_model_call() -> None:
    found = bound("a.py", LOOP)
    assert lines_of(found) == [(8, "py-langchain-bind-tools", "langchain")]
    assert found[0].anchor == "reply = handle.invoke"
    assert found[0].declared_name == "reply"


@pytest.mark.parametrize(
    ("old", "new"),
    [
        # no loop around the model call
        (
            "    while True:\n        reply = handle.invoke(messages)\n",
            "    if True:\n        reply = handle.invoke(messages)\n",
        ),
        # nothing drawn from the bound collection is run
        (
            '            out = registry[call["name"]].invoke(call["args"])\n',
            '            out = call["args"]\n',
        ),
        # the map is looked up with a literal key
        ('registry[call["name"]]', 'registry["search"]'),
        # the map is of something else
        ("registry = {t.name: t for t in tools}", "registry = {t.name: t for t in personas}"),
        # the file imports no binder module
        ("from langchain_core.messages import", "from mylib.messages import"),
    ],
    ids=["no-loop", "no-execution", "literal-key", "other-map", "import"],
)
def test_each_requirement_is_needed(old: str, new: str) -> None:
    assert LOOP.count(old) == 1
    assert bound("a.py", LOOP.replace(old, new)) == []


@pytest.mark.parametrize(
    ("path", "src"),
    [
        ("a.py", "import langchain_core\nh = chat.bind_tools(ARG)\n"),
        ("a.ts", 'import { x } from "@langchain/core";\nconst h = chat.bindTools(ARG);\n'),
    ],
)
def test_only_a_binding_with_tools_makes_a_handle(path: str, src: str) -> None:
    """ADR-0027 O1: a binder call with a non-empty tool argument, assigned to a variable."""
    rules = load_bound(policy())
    assert [h.name for h in handles(parse(path, src.replace("ARG", "tools")), rules)] == ["h"]
    assert handles(parse(path, src.replace("ARG", "[]")), rules) == []


def test_feedback_is_needed() -> None:
    """Neither ``tool_calls`` nor ``ToolMessage``: the results never go back to the model."""
    src = LOOP.replace("tool_calls", "requests").replace(
        'ToolMessage(content=str(out), tool_call_id=call["id"])', "out"
    )
    assert "ToolMessage(" not in src
    assert bound("a.py", src) == []


def test_execution_through_a_helper_given_the_map() -> None:
    """``tool = table.get(name)`` then ``run(tool, args)``: one local assignment, as argument."""
    src = (
        HEAD
        + """def _execute(name, args, table):
    tool = table.get(name)
    return run(tool, args)


def answer(chat, tools, messages):
    handle = chat.bind_tools(tools)
    table = {t.name: t for t in tools}
    for _ in range(5):
        reply = handle.invoke(messages)
        call = reply.tool_calls[0]
        messages.append(ToolMessage(content=_execute(call["name"], call["args"], table), tool_call_id="x"))
"""
    )
    assert [f.line_start for f in bound("a.py", src)] == [12]
    # The helper given something other than the map runs nothing drawn from the collection.
    assert bound("a.py", src.replace('call["args"], table)', 'call["args"], {})')) == []
    # Two helpers deep is a recorded miss (ADR-0027 O4).
    deeper = src.replace(
        "    tool = table.get(name)\n    return run(tool, args)",
        "    return _inner(name, args, table)",
    )
    deeper += "\n\ndef _inner(name, args, table):\n    tool = table.get(name)\n    return run(tool, args)\n"
    assert bound("a.py", deeper) == []


def test_the_handle_passed_to_a_helper_is_the_model_call() -> None:
    src = LOOP.replace("reply = handle.invoke(messages)", "reply = timed(handle, messages)")
    assert [f.anchor for f in bound("a.py", src)] == ["reply = timed"]


def test_iteration_comparing_name_and_indexing_count_as_drawn() -> None:
    by_name = LOOP.replace(
        '            out = registry[call["name"]].invoke(call["args"])\n',
        '            for t in tools:\n                if t.name == call["name"]:\n                    out = t.invoke(call["args"])\n',
    )
    assert len(bound("a.py", by_name)) == 1
    indexed = LOOP.replace('registry[call["name"]].invoke', "tools[0].invoke")
    assert len(bound("a.py", indexed)) == 1
    # Iterating without comparing .name is not a search for the chosen tool.
    unnamed = by_name.replace('if t.name == call["name"]:', "if t.ready:")
    assert bound("a.py", unnamed) == []


def test_one_assignment_hop_from_the_bound_collection() -> None:
    src = LOOP.replace(
        "handle = chat.bind_tools(tools)",
        "offered = [*tools, submit]\n    handle = chat.bind_tools(offered)",
    )
    assert len(bound("a.py", src)) == 1
    two_hops = src.replace(
        "offered = [*tools, submit]", "mid = [*tools]\n    offered = [*mid, submit]"
    )
    assert bound("a.py", two_hops) == []


def test_module_level_handle_is_visible_in_every_function() -> None:
    src = (
        HEAD
        + """handle = model.bind_tools(tools)
registry = {t.name: t for t in tools}


def run(messages):
    while True:
        reply = handle.invoke(messages)
        for call in reply.tool_calls:
            out = registry[call["name"]].invoke(call["args"])
            messages.append(ToolMessage(content=out, tool_call_id=call["id"]))
"""
    )
    assert [f.line_start for f in bound("a.py", src)] == [9]


def test_a_handle_bound_in_one_function_is_not_visible_in_another() -> None:
    src = (
        LOOP.replace("    handle = chat.bind_tools(tools)\n", "")
        + "\n\ndef make(chat, tools):\n    handle = chat.bind_tools(tools)\n    return handle\n"
    )
    assert bound("a.py", src) == []


def test_a_structured_output_retry_is_not_a_tool_loop() -> None:
    """ADR-0027 O3: feedback alone is not enough; the schema is never run."""
    src = (
        HEAD
        + """def parse(chat, text):
    handle = chat.bind_tools([Address], tool_choice="Address")
    messages = [HumanMessage(content=text)]
    for _ in range(3):
        reply = handle.invoke(messages)
        call = reply.tool_calls[0]
        try:
            return Address(**call["args"])
        except ValueError as exc:
            messages.append(ToolMessage(content=str(exc), tool_call_id=call["id"]))
"""
    )
    assert bound("a.py", src) == []


TS_LOOP = """import { HumanMessage, ToolMessage } from "@langchain/core/messages";

export async function answer(model, tools, question) {
  const handle = model.bindTools(tools);
  const byName = Object.fromEntries(tools.map((tool) => [tool.name, tool]));
  const messages = [new HumanMessage(question)];
  while (true) {
    const reply = await handle.invoke(messages);
    if (!reply.tool_calls?.length) return reply;
    for (const call of reply.tool_calls) {
      const tool = byName[call.name];
      const out = await tool.invoke(call.args);
      messages.push(new ToolMessage({ content: String(out), tool_call_id: call.id }));
    }
  }
}
"""


def test_ts_loop_is_found() -> None:
    assert lines_of(bound("a.ts", TS_LOOP)) == [(8, "js-langchain-bind-tools", "langchain")]


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("const tool = byName[call.name];", "const tool = byName.get(call.name);"),
        (
            "Object.fromEntries(tools.map((tool) => [tool.name, tool]))",
            "new Map(tools.map((t) => [t.name, t]))",
        ),
        (
            "const tool = byName[call.name];",
            "const tool = tools.find((t) => t.name === call.name);",
        ),
        (
            "const tool = byName[call.name];\n      const out = await tool.invoke(call.args);",
            "let out;\n      for (const t of tools) { if (t.name === call.name) { out = await t.invoke(call.args); } }",
        ),
    ],
    ids=["map-get", "new-map", "find", "for-of"],
)
def test_ts_draw_shapes(old: str, new: str) -> None:
    assert TS_LOOP.count(old) == 1
    src = TS_LOOP.replace(old, new)
    if "Map(" in new:
        src = src.replace("byName[call.name]", "byName.get(call.name)")
    assert len(bound("a.ts", src)) == 1


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("const out = await tool.invoke(call.args);", "const out = call.args;"),
        ("while (true) {", "if (true) {"),
        ("byName[call.name]", 'byName["search"]'),
    ],
    ids=["no-execution", "no-loop", "literal-key"],
)
def test_ts_requirements(old: str, new: str) -> None:
    assert TS_LOOP.count(old) == 1
    assert bound("a.ts", TS_LOOP.replace(old, new)) == []


def test_front_ends_record_functions_and_parameters() -> None:
    ir = parse("a.py", "class A:\n    def run(self, chat, *, tools):\n        pass\n")
    fn = ir.functions["run"]
    assert (fn.params, fn.keywords, fn.scope) == (("chat",), ("chat", "tools"), 2)
    ts = parse("a.ts", "class A { async run(chat, tools) { return 1; } }\nconst f = (x) => x;\n")
    assert ts.functions["run"].params == ("chat", "tools")
    assert ts.functions["f"].params == ("x",)


# ---------------------------------------------------------------- ADR-0027 O6
BANNED = (
    "ToolChat", "FallbackChat", "FallbackBound", "call_model", "guarded_invoke", "invoke_tool",
    "run_tool_loop", "run_submit_only", "make_submit_tool", "_invoke_model", "_compile_loop",
    "_run_mcp", "LoopTurn", "submit_patch",
)  # fmt: skip


def test_no_author_dev_identifier_in_policy_or_src() -> None:
    """The fix is general: no identifier of the author-dev repository appears in its code or
    data (ADR-0027 O6)."""
    pattern = re.compile(r"\b(" + "|".join(map(re.escape, BANNED)) + r")\b")
    hits = []
    for top in ("policy", "src"):
        for path in sorted((REPO / top).rglob("*")):
            if path.is_file() and path.suffix in (".py", ".yaml", ".yml", ".json"):
                text = path.read_text(encoding="utf-8")
                if "meridian" in text.lower() or pattern.search(text):
                    hits.append(str(path.relative_to(REPO)))
    assert hits == []


def test_binder_and_feedback_entries_cite_langchain_documentation() -> None:
    entries = policy().get("surfaces/raw_sdks.yaml").entries
    new = [e for e in entries if e["type"] == "binder" or e["id"] == "fb-langchain"]
    assert sorted(e["id"] for e in new) == [
        "fb-langchain",
        "js-langchain-bind-tools",
        "py-langchain-bind-tools",
    ]
    for e in new:
        assert re.match(r"https://(docs|reference)\.langchain\.com/", e["source"]["url"]), e["id"]
    rules = load_bound(policy())
    assert {b.language: sorted(b.methods) for b in rules.binders} == {
        "python": ["bind_tools"],
        "ts_js": ["bindTools"],
    }
    assert "toolmessage" in rules.feedback
