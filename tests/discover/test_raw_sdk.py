"""K1 raw SDK tool-use loops: one matcher for every language and SDK (ADR-0002 K1, ADR-0015)."""

from __future__ import annotations

import pytest

from orthrus.discover.static.raw_sdk import fold, load_raw
from tests.discover.helpers import parse, policy, raw

PY_OPENAI = """from openai import OpenAI
client = OpenAI()

def run(messages):
    while True:
        reply = client.chat.completions.create(model="gpt-4o", messages=messages, tools=TOOLS)
        msg = reply.choices[0].message
        if not msg.tool_calls:
            return msg.content
        for call in msg.tool_calls:
            messages.append({"role": "tool", "tool_call_id": call.id, "content": go(call)})
"""

PY_ANTHROPIC = """import anthropic
client = anthropic.Anthropic()

def run(messages):
    for _ in range(5):
        r = client.messages.create(model="claude-x", messages=messages, tools=TOOLS)
        if r.stop_reason != "tool_use":
            break
        messages.append({"role": "user", "content": results(r)})
"""

PY_GENAI = """from google import genai
from google.genai import types
client = genai.Client()

def run(contents):
    config = types.GenerateContentConfig(tools=[lookup])
    while True:
        response = client.models.generate_content(model="gemini-x", contents=contents, config=config)
        if not response.function_calls:
            return response.text
        contents.append(answer(response.function_calls))
"""

TS_ANTHROPIC = """import Anthropic from "@anthropic-ai/sdk";
const client = new Anthropic();
export async function run(messages) {
  while (true) {
    const res = await client.messages.create({ model: "claude-x", messages, tools });
    const uses = res.content.filter((b) => b.type === "tool_use");
    if (uses.length === 0) return res;
    messages.push({ role: "user", content: uses.map(toResult) });
  }
}
"""

GO_OPENAI = """package agent
import "github.com/openai/openai-go"
func Run(client openai.Client, params openai.ChatCompletionNewParams) {
	params.Tools = tools
	for i := 0; i < 8; i++ {
		resp, _ := client.Chat.Completions.New(ctx, params)
		calls := resp.Choices[0].Message.ToolCalls
		if len(calls) == 0 {
			return
		}
		params.Messages = append(params.Messages, results(calls)...)
	}
}
"""

GO_STRUCT = """package agent
import "github.com/anthropics/anthropic-sdk-go"
func Run(client anthropic.Client) {
	params := anthropic.MessageNewParams{Model: m, Tools: tools}
	for {
		msg, _ := client.Messages.New(ctx, params)
		for _, block := range msg.Content {
			if block.Type == "tool_use" {
				params.Messages = append(params.Messages, reply(block))
			}
		}
	}
}
"""

JAVA_OPENAI = """import com.openai.client.OpenAIClient;
class Loop {
  void run(OpenAIClient client) {
    while (true) {
      ChatCompletionCreateParams.Builder b = ChatCompletionCreateParams.builder()
          .model(m)
          .messages(messages)
          .addTool(bashTool);
      ChatCompletion completion = client.chat().completions().create(b.build());
      if (!FinishReason.TOOL_CALLS.equals(completion.choices().get(0).finishReason())) {
        break;
      }
      messages.add(ofTool(completion));
    }
  }
}
"""

CS_OPENAI = """using OpenAI.Chat;
class Loop {
  void Run(ChatClient client) {
    var options = new ChatCompletionOptions { Tools = { weatherTool } };
    while (true) {
      ChatCompletion completion = client.CompleteChat(messages, options);
      if (completion.ToolCalls.Count == 0) break;
      foreach (ChatToolCall call in completion.ToolCalls) { messages.Add(Answer(call)); }
    }
  }
}
"""

# C# target-typed new(): no constructor call, so only the initializer's member keys show tools
CS_TARGET_TYPED = CS_OPENAI.replace(
    "var options = new ChatCompletionOptions", "ChatCompletionOptions options = new()"
)

POSITIVES = [
    ("a.py", PY_OPENAI, "openai-sdk", "openai", 6, ["TOOLS"]),
    ("a.py", PY_ANTHROPIC, "anthropic-sdk", "anthropic", 6, ["TOOLS"]),
    ("a.py", PY_GENAI, "custom", "google", 8, []),
    ("a.ts", TS_ANTHROPIC, "anthropic-sdk", "anthropic", 5, ["tools"]),
    ("a.go", GO_OPENAI, "openai-sdk", "openai", 6, []),
    ("a.go", GO_STRUCT, "anthropic-sdk", "anthropic", 6, []),
    ("Loop.java", JAVA_OPENAI, "openai-sdk", "openai", 9, []),
    ("Loop.cs", CS_OPENAI, "openai-sdk", "openai", 6, []),
    ("Loop.cs", CS_TARGET_TYPED, "openai-sdk", "openai", 6, []),
]


@pytest.mark.parametrize(("path", "src", "framework", "provider", "line", "tools"), POSITIVES)
def test_positive(
    path: str, src: str, framework: str, provider: str, line: int, tools: list[str]
) -> None:
    (f,) = raw(path, src)
    assert (f.kind, f.framework, f.provider, f.line_start) == (
        "framework_agent",
        framework,
        provider,
        line,
    )
    assert [t.name for t in f.tools] == tools


NEGATIVES = {
    # one call, no loop around it (ADR-0002 D2 single call)
    "no loop": PY_OPENAI.replace("    while True:\n", "    if True:\n"),
    # a chat loop with no tools bound anywhere in the function
    "no tools": PY_OPENAI.replace(", tools=TOOLS", ""),
    # tools and a loop, but nothing reads the tools chosen: a retry loop for structured output
    "no feedback": (
        "from openai import OpenAI\nclient = OpenAI()\n\ndef run(m):\n    for _ in range(3):\n"
        "        r = client.chat.completions.create(model='x', messages=m, tools=[SCHEMA])\n"
        "        if valid(r):\n            return r\n"
    ),
    # the SDK is never imported: a same-shaped method is not the SDK
    "not imported": PY_OPENAI.replace("from openai import OpenAI\n", ""),
    # the feedback name appears only in a comment and a docstring
    "feedback in comments": (
        "from openai import OpenAI\nclient = OpenAI()\n\ndef run(m):\n"
        '    """tool_calls"""\n    while True:  # tool_calls\n'
        "        r = client.chat.completions.create(model='x', messages=m, tools=T)\n"
        "        print(r)\n"
    ),
    # feedback is read in another function, not the one holding the call
    "feedback elsewhere": (
        "from openai import OpenAI\nclient = OpenAI()\n\ndef run(m):\n    while True:\n"
        "        r = client.chat.completions.create(model='x', messages=m, tools=T)\n"
        "        log(r)\n\ndef other(r):\n    return r.tool_calls\n"
    ),
    # another API of the same SDK in a loop
    "other method": PY_OPENAI.replace("chat.completions.create", "files.create"),
    # a tool key with an empty literal binds no tools
    "empty tools": PY_OPENAI.replace("tools=TOOLS", "tools=[]"),
}


@pytest.mark.parametrize("name", sorted(NEGATIVES))
def test_negative(name: str) -> None:
    assert raw("a.py", NEGATIVES[name]) == []


def test_java_builder_without_add_tool_is_negative() -> None:
    assert raw("Loop.java", JAVA_OPENAI.replace("\n          .addTool(bashTool)", "")) == []


def test_tools_bound_in_another_function_do_not_count() -> None:
    src = GO_STRUCT.replace("Tools: tools", "System: s") + (
        "func Other() { _ = anthropic.MessageNewParams{Tools: tools} }\n"
    )
    assert raw("a.go", src) == []


def test_a_tool_key_on_a_call_in_another_function_does_not_count() -> None:
    src = (
        PY_GENAI.replace(
            "    config = types.GenerateContentConfig(tools=[lookup])\n",
            "    config = load()\n",
        )
        + "\ndef load():\n    return types.GenerateContentConfig(tools=[lookup])\n"
    )
    assert raw("a.py", src) == []


def test_a_span_already_claimed_by_a_framework_finding_is_skipped() -> None:
    from orthrus.discover.static.raw_sdk import detect_raw_loops
    from orthrus.discover.static.scope import Scope

    ir = parse("a.py", PY_OPENAI)
    rules, scope = load_raw(policy()), Scope.from_policy(policy())
    assert detect_raw_loops(ir, PY_OPENAI.split("\n"), rules, scope, [(6, 6)]) == []


def test_feedback_names_fold_case_and_underscores() -> None:
    assert fold("TOOL_CALLS") == fold("toolCalls") == fold("ToolCalls") == "toolcalls"
    assert "toolcalls" in load_raw(policy()).feedback


def test_model_string_sets_model_and_provider() -> None:
    (f,) = raw("a.py", PY_OPENAI.replace('model="gpt-4o"', 'model="claude-sonnet-x"'))
    assert (f.model_id, f.provider) == ("claude-sonnet-x", "anthropic")


def test_anchor_stops_at_the_call_token() -> None:
    (f,) = raw("Loop.java", JAVA_OPENAI)
    assert f.anchor == "ChatCompletion completion = client.chat"


def test_unassigned_calls_are_numbered() -> None:
    src = PY_ANTHROPIC.replace(
        "        r = client.messages.create(", "        client.messages.create("
    )
    (f,) = raw("a.py", src.replace("r.stop_reason", "last.stop_reason"))
    assert f.declared_name == "create#1"


# ---------------------------------------------------------------- IR support (ADR-0015 O2)
def test_call_path_spells_out_a_fluent_chain() -> None:
    ir = parse("Loop.java", JAVA_OPENAI)
    create = next(c for c in ir.calls if c.last == "create" and c.outermost)
    assert create.path() == ("client", "chat", "completions", "create")


def test_scope_is_the_outermost_function_and_skips_docstrings() -> None:
    src = (
        'def outer():\n    """tool_calls in a docstring"""\n    def inner():\n'
        "        return x.tool_calls\n    return inner\n\ny = z.function_call\n"
    )
    ir = parse("a.py", src)
    assert ir.scope_names[1] >= {"tool_calls"}
    assert "tool_calls" not in ir.scope_names.get(0, set())
    assert "function_call" in ir.scope_names[0]


def test_tree_sitter_scopes_names_and_keys() -> None:
    ir = parse("a.go", GO_STRUCT)
    news = [c for c in ir.calls if c.last == "New"]
    assert [c.scope for c in news] == [3]
    assert {"Tools", "Model"} <= ir.scope_keys[3]
    assert {"Type", "tool_use", "Content"} <= ir.scope_names[3]
