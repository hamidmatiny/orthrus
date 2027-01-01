"""ADR-0044 F17: hand-written tool loops recognised from the K1 definition."""

from __future__ import annotations

from pathlib import Path

from orthrus.discover.static.scan import scan
from tests.discover.helpers import policy


def loops(tmp_path: Path, rel: str, text: str) -> list[int]:
    path = tmp_path / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return [
        f.line_start for f in scan(tmp_path, policy()).findings if f.signature == "tool-result-loop"
    ]


# ---------------------------------------------------------------- positives, one per selection
PY_LOOKUP = """import json

ACTIONS = {"find": find, "status": status}


def answer(backend, question):
    convo = [{"role": "user", "content": question}]
    for _ in range(8):
        reply = backend.complete(convo, catalog=SPECS)
        fn = ACTIONS[reply["name"]]
        output = fn(**json.loads(reply.get("arguments", "{}")))
        convo.append({"role": "tool", "content": json.dumps(output)})
"""

TS_BRANCH = """export async function plan(llm: Llm, goal: string): Promise<string> {
  const messages = [{ role: "user", content: goal }];
  for (let turn = 0; turn < 6; turn++) {
    const text = await llm.complete(messages);
    const step = JSON.parse(text);
    let observation: unknown;
    switch (step.action) {
      case "search":
        observation = await search(step.input);
        break;
      default:
        return text;
    }
    messages.push({ role: "user", content: `Observation: ${JSON.stringify(observation)}` });
  }
  return "";
}
"""

GO_REGISTRY = """package loop

import "github.com/anthropics/anthropic-sdk-go"

func (r *Runner) Ask(ctx context.Context, history []anthropic.MessageParam) {
	for step := 0; step < 12; step++ {
		msg, _ := r.Client.Messages.New(ctx, r.request(history))
		var replies []anthropic.ContentBlockParamUnion
		for _, block := range msg.Content {
			out, _ := r.Reg.Run(ctx, block.Name, block.Input)
			replies = append(replies, anthropic.NewToolResultBlock(block.ID, out, false))
		}
		history = append(history, anthropic.NewUserMessage(replies...))
	}
}
"""

JAVA_CHAIN = """package app;

class Agent {
    String run(Llm llm, TaskContext taskContext, String question) {
        for (int i = 0; i < 5; i++) {
            JSONObject action = llm.callLLMForThought(question, taskContext.prepare());
            String toolName = action.getString("name");
            String observation;
            if (toolName.equals("bash")) {
                observation = bashTool.run(action.getString("args"));
            } else {
                observation = "unknown";
            }
            taskContext.append(new ModelMessage(ModelMessageRole.USER.value(), "Observation: " + observation));
        }
        return "";
    }
}
"""


def test_python_a_dict_lookup_by_the_reply_name_is_a_tool_loop(tmp_path: Path) -> None:
    assert loops(tmp_path, "a.py", PY_LOOKUP) == [9]


def test_typescript_a_switch_on_the_reply_action_is_a_tool_loop(tmp_path: Path) -> None:
    assert loops(tmp_path, "a.ts", TS_BRANCH) == [4]


def test_go_a_registry_dispatching_by_name_is_a_tool_loop(tmp_path: Path) -> None:
    assert loops(tmp_path, "a.go", GO_REGISTRY) == [7]


def test_java_an_if_chain_on_the_action_name_with_a_role_constant_is_a_tool_loop(
    tmp_path: Path,
) -> None:
    assert loops(tmp_path, "A.java", JAVA_CHAIN) == [6]


def test_python_a_map_get_keyed_by_the_reply_name_is_a_lookup(tmp_path: Path) -> None:
    text = PY_LOOKUP.replace('fn = ACTIONS[reply["name"]]', 'fn = ACTIONS.get(reply["name"])')
    assert loops(tmp_path, "a.py", text) == [9]


# ---------------------------------------------------------------- negatives
def test_a_chat_loop_that_cleans_up_each_reply_is_not_a_tool_loop(tmp_path: Path) -> None:
    text = """from openai import OpenAI

client = OpenAI()


def chat(questions):
    history = [{"role": "system", "content": "Be brief."}]
    for question in questions:
        history.append({"role": "user", "content": question})
        response = client.chat.completions.create(model="m", messages=history)
        cleaned = tidy(response.choices[0].message.content)
        history.append({"role": "assistant", "content": cleaned})
"""
    assert loops(tmp_path, "a.py", text) == []


def test_a_self_critique_loop_is_not_a_tool_loop(tmp_path: Path) -> None:
    text = """from anthropic import Anthropic

client = Anthropic()


def write(task):
    messages = [{"role": "user", "content": task}]
    for _ in range(3):
        msg = client.messages.create(model="m", max_tokens=9, messages=messages)
        draft = msg.content[0].text
        review = client.messages.create(
            model="m", max_tokens=9, messages=[{"role": "user", "content": draft}]
        )
        messages.append({"role": "user", "content": review.content[0].text})
"""
    assert loops(tmp_path, "a.py", text) == []


def test_a_structured_output_retry_sends_back_only_the_error(tmp_path: Path) -> None:
    """Rule 4: the reply names its format and the parser is looked up by it (rule 5 holds), but
    the parsed value is returned and only the caught exception goes back."""
    text = """import json
from openai import OpenAI

client = OpenAI()
PARSERS = {"invoice": Invoice.model_validate, "receipt": Receipt.model_validate}


def extract(messages):
    for _ in range(3):
        raw = client.chat.completions.create(model="m", messages=messages).choices[0].message.content
        data = json.loads(raw)
        try:
            return PARSERS[data["type"]](data)
        except ValueError as exc:
            messages.append({"role": "user", "content": f"Invalid: {exc}"})
"""
    assert loops(tmp_path, "a.py", text) == []


def test_a_single_tool_call_with_no_loop_is_not_a_tool_loop(tmp_path: Path) -> None:
    text = PY_LOOKUP.replace("    for _ in range(8):\n", "    if True:\n")
    assert loops(tmp_path, "a.py", text) == []


def test_a_crawler_cycle_with_no_model_call_is_not_a_tool_loop(tmp_path: Path) -> None:
    text = """export async function crawl(start: string) {
  const queue = [start];
  while (queue.length > 0) {
    const page = await fetchPage(queue.shift());
    const parse = PARSERS[page.contentType];
    for (const link of parse(page.body)) queue.push(link);
  }
}
"""
    assert loops(tmp_path, "a.ts", text) == []


def test_an_early_exit_on_the_selector_is_not_selection(tmp_path: Path) -> None:
    text = PY_LOOKUP.replace(
        '        fn = ACTIONS[reply["name"]]\n        output = fn(',
        '        if reply["name"] != "run":\n            continue\n        output = run_query(',
    )
    assert loops(tmp_path, "a.py", text) == []


def test_a_whole_call_handed_to_a_dispatcher_is_not_selection(tmp_path: Path) -> None:
    text = PY_LOOKUP.replace(
        '        fn = ACTIONS[reply["name"]]\n        output = fn(**json.loads(reply.get("arguments", "{}")))',
        "        output = tools.dispatch(reply)",
    )
    assert loops(tmp_path, "a.py", text) == []


def test_a_result_that_never_reaches_the_next_call_is_not_a_tool_loop(tmp_path: Path) -> None:
    text = PY_LOOKUP.replace("        convo.append(", "        log.append(")
    assert loops(tmp_path, "a.py", text) == []


def test_a_conversation_without_roles_or_sdk_is_not_a_model_call(tmp_path: Path) -> None:
    text = PY_LOOKUP.replace('"role": "tool", ', "").replace(
        '{"role": "user", "content": question}', "question"
    )
    assert loops(tmp_path, "a.py", text) == []


def test_an_executor_that_is_itself_a_model_call_is_never_a_tool(tmp_path: Path) -> None:
    """A reply field picks a second model call (a router): rule 5 excludes it even though the
    branch selects it."""
    text = """from anthropic import Anthropic

client = Anthropic()


def route(messages):
    for _ in range(3):
        msg = client.messages.create(model="m", max_tokens=9, messages=messages)
        if msg.content[0].type == "text":
            out = client.messages.create(
                model="m", max_tokens=9, messages=[{"role": "user", "content": msg.content[0].text}]
            )
            messages.append({"role": "user", "content": out.content[0].text})
"""
    assert loops(tmp_path, "a.py", text) == []


def test_an_executor_that_takes_no_value_from_the_reply_is_not_run_by_it(tmp_path: Path) -> None:
    text = PY_LOOKUP.replace(
        '        fn = ACTIONS[reply["name"]]\n        output = fn(**json.loads(reply.get("arguments", "{}")))',
        '        if reply["name"] == "clock":\n            output = clock_now()',
    )
    assert loops(tmp_path, "a.py", text) == []


def test_the_reply_sent_back_unchanged_is_not_a_tool_result(tmp_path: Path) -> None:
    text = PY_LOOKUP.replace(
        '        convo.append({"role": "tool", "content": json.dumps(output)})',
        '        convo.append({"role": "assistant", "content": json.dumps(reply)})',
    )
    assert loops(tmp_path, "a.py", text) == []


def test_one_finding_per_function_at_its_first_tool_loop(tmp_path: Path) -> None:
    body = PY_LOOKUP.split("def answer(backend, question):\n", 1)[1]
    text = PY_LOOKUP + body.split("\n", 1)[1]
    assert loops(tmp_path, "a.py", text) == [9]


# ---------------------------------------------------------------- the rework (ADR-0044 R1, R2)
PY_RETURNING_BRANCH = """def label(model, text, tries=3):
    history = [{"role": "user", "content": text}]
    for _ in range(tries):
        out = model.ask(history, tools=[PICK, SKIP])
        call = out.calls[0]
        if call.name == "skip":
            reason = explain(call.args)
            return None, reason
        reason = check(call.args)
        if reason is None:
            return call.args, None
        history.append({"role": "tool", "content": reason})
    return None, None
"""

TS_RETURNING_BRANCH = """export async function label(model: Model, text: string) {
  const history = [{ role: "user", content: text }];
  for (let i = 0; i < 3; i++) {
    const out = await model.ask(history, { tools: [PICK, SKIP] });
    const call = out.calls[0];
    if (call.name === "skip") {
      const reason = explain(call.args);
      throw new Error(reason);
    }
    const reason = check(call.args);
    if (!reason) {
      return call.args;
    }
    history.push({ role: "tool", content: reason });
  }
  return null;
}
"""


def test_python_a_value_from_a_branch_that_returns_never_goes_back(tmp_path: Path) -> None:
    """R1: ``reason`` in the skip branch shares its name with the checker's ``reason`` that goes
    back, but the branch returns, so its value never reaches the conversation (rule 3)."""
    assert loops(tmp_path, "label.py", PY_RETURNING_BRANCH) == []


def test_typescript_a_value_from_a_branch_that_throws_never_goes_back(tmp_path: Path) -> None:
    assert loops(tmp_path, "label.ts", TS_RETURNING_BRANCH) == []


def test_branches_that_fall_through_still_hand_their_values_on(tmp_path: Path) -> None:
    """R1 seals only a body that ends in return, raise or throw: each branch here falls through to
    the append after it, so the reply-chosen result still goes back."""
    text = """def label(model, text, tries=3):
    history = [{"role": "user", "content": text}]
    for _ in range(tries):
        out = model.ask(history, tools=[PICK, SKIP])
        call = out.calls[0]
        if call.name == "skip":
            reason = explain(call.args)
        else:
            reason = check(call.args)
        history.append({"role": "tool", "content": reason})
"""
    assert loops(tmp_path, "label.py", text) == [4]


def test_a_switch_whose_last_case_returns_is_not_one_returning_body(tmp_path: Path) -> None:
    """R1: the return in the default case leaves only that case; the search case's result still
    goes back."""
    assert loops(tmp_path, "plan.ts", TS_BRANCH) == [4]


PY_FILTERED_RESULT = """def ask(store, question, steps=6):
    conv = [{"role": "user", "content": question}]
    for _ in range(steps):
        raw = call_model(conv)
        step = parse(raw)
        action = step.get("action")
        args = step.get("args") or {}
        if action == "final":
            break
        text = ""
        if action == "search":
            rows = store.search(args.get("range"))
            word = args.get("keyword")
            if word:
                rows = [r for r in rows if word in r]
            text = render(rows)
        conv.append({"role": "assistant", "content": raw})
        conv.append({"role": "user", "content": f"result:\\n{text}"})
"""


def test_a_filtered_result_list_does_not_hide_the_conversation(tmp_path: Path) -> None:
    """R2: ``rows`` rebuilt with a filter that reads the reply is a collection the result reaches
    ``R`` through, but not the conversation; rule 1 is asked of every such collection, and
    ``conv`` carries the message roles."""
    assert loops(tmp_path, "ask.py", PY_FILTERED_RESULT) == [4]
