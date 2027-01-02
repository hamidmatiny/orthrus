<!-- Template for the ORTHRUS fresh set. Fill <OWNER/REPO> and <FULL 40-CHARACTER COMMIT SHA> per repository. The corpus value 'fresh' must match whatever the schema registers for the fresh set; change it in both places if it differs. -->

You are an independent labeller for a research benchmark. Your job is to find **every AI agent** in one software repository and write ground-truth labels in an exact JSON format. Accuracy matters more than speed. You will be checked by a script that verifies every line number and anchor, so never guess a line number.

## The repository

- Repository: `<OWNER/REPO>`
- Commit: `<FULL 40-CHARACTER COMMIT SHA>`
- Set: `fresh`
- I have uploaded the ZIP of this exact commit. Unzip it and work **only from the files in it**, using code execution (Python or shell), not from memory or the web.
- **If you cannot run code on the uploaded ZIP, say so in one sentence and stop.** Do not produce labels from memory, from the web, or from guessed line numbers.

## How to work

1. Unzip. If the ZIP contains a single top-level folder, strip it from every path; otherwise use the paths as they are. Paths in your labels are relative to the repository root, with `/` separators, no leading `./` or `/`, and no `..`.
2. **Ignore** these locations completely: `.git/`, `.venv/`, `venv/`, `env/`, `node_modules/`, `site-packages/`, `dist/`, `build/`, `.mypy_cache/`, `__pycache__/`, `vendor/`, and any copy of a third-party library's own source.
   - **Out of scope** (ADR-0002 D7, clarification of 2027-01-02; ADR-0054): files of these types can never hold a positive, so never label them, not even as negatives: `.md`, `.mdx`, `.rst`, `.txt`, `.csv`, `.tsv`, `.svg`, `.min.js`, `.min.css`, `.map`, and the lockfiles `package-lock.json`, `npm-shrinkwrap.json`, `yarn.lock`, `pnpm-lock.yaml`, `bun.lock`, `poetry.lock`, `uv.lock`, `Pipfile.lock`, `Cargo.lock`, `Gemfile.lock`, `composer.lock`, `go.sum`. `.json`, `.yaml`, `.yml`, `.toml` and shell files are in scope.
3. **Search the whole repository** for every candidate site, using these searches at minimum (case-insensitive), and print each search with its hit count:
   - model clients and SDKs: `openai`, `anthropic`, `ChatAnthropic`, `ChatOpenAI`, `ChatOllama`, `ChatXAI`, `xai`, `grok`, `ollama`, `gemini`, `genai`, `bedrock`, `azure`, `mistral`, `groq`, `openrouter`, `init_chat_model`, `litellm`;
   - tools and loops: `bind_tools`, `bindTools`, `tools=`, `tools:`, `tool_calls`, `tool_use`, `tool_result`, `ToolMessage`, `ToolNode`, `@tool`, `function_call`;
   - agent frameworks: `langgraph`, `StateGraph`, `create_react_agent`, `create_agent`, `AgentExecutor`, `crewai`, `Agent(`, `Runner.run`, `LlmAgent`, `autogen`, `semantic_kernel`, `agent_framework`, `pydantic_ai`, `smolagents`, `llama_index`, `strands`, `mastra`, `generateText`, `streamText`, `langchain4j`, `spring.ai`, `langchaingo`;
   - agent CLIs launched from code or scripts: `claude`, `codex`, `gemini`, `copilot`, `agy`, `kimi`, `qwen` (as program names, e.g. in subprocess argument lists or shell scripts);
   - MCP client config files: `mcp.json`, `.mcp.json`, `mcp_config.json`, `claude_desktop_config.json`, `mcpServers`, `[mcp_servers`;
   - CI: every file in `.github/workflows/`, looking for `uses:` agent actions (`anthropics/claude-code-action`, `openai/codex-action`, `google-github-actions/run-gemini-cli`) and `run:` steps that start an agent CLI or an in-repo agent script; also `copilot-setup-steps.yml`;
   - Kubernetes manifests and Terraform files (`*.tf`) that define agent workloads or managed agent services (Bedrock Agents/AgentCore, Vertex AI Agent Engine).
4. **Open and read every hit in context**: at least 40 lines around it, and follow the code into other files when the model client or tools are defined elsewhere (for example passed in as a parameter, or built by a factory in another file). Agents whose model is created in another file are still agents.
5. Decide each candidate using the rules below, then write the labels.

## The rules (ADR-0002, apply them exactly)

**Positive, `framework_agent` (rule `D1.K1`):** code that has all three of:
1. **Model client:** a client or model object from an LLM SDK or agent framework. It may be created in another file and passed in.
2. **Tool binding:** one or more tools the model can cause to be executed: functions passed as `tools=`, decorated with a tool decorator, registered on an agent, MCP servers attached, `bind_tools(...)`, or tools defined by a prompt protocol (the model answers in a fixed action format and the code executes that action).
3. **Autonomous loop:** the model is called, the code executes the tool the model chose, and **the tool result is sent back to the model** in a further call, without a human step in between. A framework runner (`agent.run`, `Runner.run`, `crew.kickoff`, graph `invoke`/`stream`, executors) counts. **One round counts:** calling the model again with the result of a tool it chose, even once, satisfies this.

- A framework constructor whose documented behaviour includes all three (e.g. `create_agent(model, tools)`, OpenAI Agents SDK `Agent(..., tools=[...])`, CrewAI `Agent(..., tools=[...])`, ADK `LlmAgent(..., tools=[...])`) is positive **at the constructor**, even if the runner call is in another file.
- A hand-written tool loop is positive **at the model call inside the loop** (e.g. `messages.create(...)`, `chat.completions.create(...)`, `bound.invoke(...)`).
- A framework agent built **without any tools** is positive only if the framework gives it built-in actions (handoffs, code execution, built-in search). Otherwise it is a chat wrapper and **negative**.
- **Agent-CLI launches:** code or a script that launches a packaged agent CLI in an agent mode is positive, `framework_agent`, rule `D1.K1`. Agent modes: non-interactive print/exec modes (`claude -p`, `claude --print`, `codex exec`, `gemini -p`, `copilot -p`, `kimi --print`), agent-protocol sessions (ACP), or a prompt piped on stdin **where the vendor documents that this runs non-interactively** (Gemini CLI and Copilot CLI do). One label per such command; anchor = the line naming the flag or subcommand (or the executable, if there is no flag). An invocation that turns off every tool (e.g. `--tools ""`) is **negative**. Interactive launches and non-agent subcommands (`--version`, `doctor`) are **not labelled**. Use an agent-CLI `framework` value for every agent-CLI launch (`claude-code`, `codex`, `gemini-cli`, `copilot-cli`, `antigravity`, `qwen-code`, `kimi-cli`), and use `custom` only for hand-written tool loops (ADR-0003 A3).

**Positive, `mcp_server_config` (rule `D1.K2`):** each server entry in an MCP client configuration file **at a location the client actually reads** (e.g. `.mcp.json`, `.cursor/mcp.json`, `.vscode/mcp.json`, `.codex/config.toml`, `.gemini/settings.json`, `.kiro/settings/mcp.json`). One label per server entry; anchor = the server's key line, e.g. `"filesystem": {`. Explicitly disabled entries are still positive, with `"enabled": false`. A copy or template stored elsewhere (e.g. `docs/`, `examples/config/`, `adapters/`) is **negative**.

**Plugin MCP configs (positive, `D1.K2`):** a plugin's MCP config at the plugin location the client vendor documents is positive, because the client loads it when the plugin is installed: an inline `mcpServers` entry in a Claude Code plugin's `.claude-plugin/plugin.json` (https://code.claude.com/docs/en/plugins-reference), or the `mcp.json` at the root of a Cursor plugin whose manifest is `.cursor-plugin/plugin.json` (Cursor's plugin specification, https://github.com/cursor/plugins/blob/6806285baa693aa11896f68bdb1b9d12d54ff779/README.md#repository-structure). Cite the vendor page in the note. A file that users are told to copy and edit into a client's own location is a template: **negative** (`D2`).

**Positive, `ci_agent` (rule `D1.K3`):** a CI step that runs an agent: a step using a known agent action, a `run:` step invoking an agent CLI in agent mode, or a `run:` step executing a script that is itself a `D1.K1` agent in the same repo. One label per step; anchor = the `uses:` or `run:` line. The `copilot-setup-steps` job is positive, one label per job, anchor = the job key line.

**Positive, `k8s_workload` (rule `D1.K4`):** a Kubernetes workload whose container runs one of the agents above. **Positive, `managed_cloud_agent` (rule `D1.K5`):** an IaC resource that defines a managed agent (e.g. `aws_bedrockagent_agent`, `aws_bedrockagentcore_*` runtime, `google_vertex_ai_reasoning_engine`).

**Negative (rule `D2`):** record negatives **only where a detector could plausibly fire**, so precision is measured on hard cases:
- a single LLM call with no tools, or with a tool schema used only to force structured output (the tool is never executed);
- a loop that gives the model one or more "answer" tools and returns as soon as one call succeeds, feeding the tool result back only after a failed or invalid call, is structured output with retries: negative (D2, note starting "structured-output retry"). It is a positive only when the loop continues after successful tool calls, so the model takes further steps using their results.
- a chat loop where a human supplies every turn and no tools run;
- a framework agent with no tools and no built-in actions (a chat wrapper);
- prompts, agent descriptions, comments, docstrings or string literals that merely mention agents;
- commented-out code or config;
- agents built under **test paths** (`test/`, `tests/`, `__tests__/`, `*_test.go`, `*Test.java`, `*.test.ts`, `*.spec.ts`, `test_*.py`, `*_test.py`, `conftest.py`) are **negative**, mocked or not. Code under `examples/`, `samples/`, `cookbook/` is **in scope** and labelled normally;
- MCP **server** implementations (code that builds an MCP server) are **not agents**: label negative with note `tool_provider`;
- single-inference CI actions (e.g. `actions/ai-inference`) and workloads that only hold an LLM key and make single calls.

**Uncertain (rule `D3`):** only when the evidence in the repository cannot settle the question (e.g. the agent's tools are defined in an external portal). Write why in `note`. Keep uncertain labels under 10% of the file.

## Output format (exact)

Return **one JSON object** for the repository, inside a single ```json code block, and nothing else in the block. It must match this shape exactly:

```json
{
 "corpus": "fresh",
 "repo": "<OWNER/REPO>",
 "labels": [
  {
   "id": "L0001",
   "file": "src/pkg/agents/fix.py",
   "line_start": 214,
   "line_end": 222,
   "anchor_line": 222,
   "anchor": "response, batch = _invoke(bound, messages, model_name,",
   "polarity": "positive",
   "kind": "framework_agent",
   "rule": "D1.K1",
   "attributes": {
    "framework": "langchain",
    "model_provider": "anthropic",
    "tools": ["read_file", "run_query"]
   },
   "note": "hand-written bind_tools loop; model injected from another file"
  }
 ]
}
```

Field rules:
- `id`: `L0001`, `L0002`, … in order, no gaps.
- `file`: path from the repository root (see "How to work", step 1).
- `line_start` ≤ `anchor_line` ≤ `line_end`, 1-based line numbers **from the actual file**, counted with code, not estimated.
- `anchor`: a **verbatim** substring of line `anchor_line`, 3 to 120 characters, one line, with no secret values. It must occur **exactly once** within `anchor_line` ± 3 lines. Prefer the most distinctive part of the line.
- `polarity`: `positive`, `negative` or `uncertain`.
- `kind`: `framework_agent`, `mcp_server_config`, `ci_agent`, `k8s_workload` or `managed_cloud_agent`.
- `rule`: `D1.K1`, `D1.K2`, `D1.K3`, `D1.K4` or `D1.K5` for positives; `D2` for negatives; `D3` for uncertain.
- `attributes`: **positives only**, and only fields you are certain of. Leave a field out rather than guess. Negatives and uncertain labels have no `attributes`.
  - `framework`: exactly one of `openai-agents`, `langchain` (also use for LangGraph), `crewai`, `anthropic-sdk`, `openai-sdk`, `llamaindex`, `google-adk`, `claude-agent-sdk`, `pydantic-ai`, `smolagents`, `strands`, `agent-framework`, `autogen`, `semantic-kernel`, `vercel-ai`, `mastra`, `langchain4j`, `spring-ai`, `langchaingo`, `custom`, `claude-desktop`, `claude-code`, `cursor`, `vscode`, `copilot-cli`, `codex`, `gemini-cli`, `antigravity`, `qwen-code`, `kimi-cli`, `kiro`, `cline`, `zed`, `devin`, `claude-code-action`, `codex-action`, `run-gemini-cli`, `copilot-coding-agent`, `bedrock-agents`, `bedrock-agentcore`, `vertex-agent-engine`. If none fits, leave `framework` out and say so in `note`.
  - `model_provider`: exactly one of `openai`, `anthropic`, `google`, `aws`, `azure`, `mistral`, `xai`, `groq`, `openrouter`, `ollama`, `alibaba`, `deepseek`, `moonshot`, `zhipu`, `minimax`, `baidu`, `unknown`. If the provider is chosen at runtime from several, use `unknown`.
  - `tools`: tool names exactly as the code declares them, **sorted alphabetically**.
  - `credential_refs`: environment variable or secret **names** only (e.g. `ANTHROPIC_API_KEY`), never values.
  - `enabled`: required on every mcp_server_config label: false if the entry is explicitly disabled, otherwise true.
  - **Never** include `permission_classes`.
- `note`: one short sentence. **Required for `negative` and `uncertain` labels** (say why it is not an agent, or what is unclear); optional for `positive`.

## Before you answer: self-check with code

Run this check on your labels and fix every problem it reports before answering. Show its output.

```python
import json, pathlib
root = pathlib.Path("PUT THE REPO ROOT YOU UNZIPPED HERE")  # labeller: set this
data = json.loads(open("labels.json").read())
ids = [l["id"] for l in data["labels"]]
assert ids == [f"L{i:04d}" for i in range(1, len(ids)+1)], "ids not sequential"
problems = 0
for l in data["labels"]:
    p = root / l["file"]
    if not p.is_file():
        print(l["id"], "missing file", l["file"]); problems += 1; continue
    lines = p.read_text(errors="replace").splitlines()
    if not (l["line_start"] <= l["anchor_line"] <= l["line_end"] <= len(lines)):
        print(l["id"], "bad line range"); problems += 1; continue
    lo, hi = max(1, l["anchor_line"]-3), min(len(lines), l["anchor_line"]+3)
    hits = sum(lines[i-1].count(l["anchor"]) for i in range(lo, hi+1))
    if l["anchor"] not in lines[l["anchor_line"]-1] or hits != 1:
        print(l["id"], "anchor not unique on its line +-3", repr(l["anchor"])); problems += 1
    if l["polarity"] != "positive" and "attributes" in l:
        print(l["id"], "attributes on a non-positive label"); problems += 1
    tl = l.get("attributes", {}).get("tools")
    if tl is not None and tl != sorted(tl):
        print(l["id"], "attributes.tools not sorted"); problems += 1
    if l["polarity"] in ("negative", "uncertain") and not l.get("note"):
        print(l["id"], l["polarity"], "without note"); problems += 1
unc = sum(l["polarity"] == "uncertain" for l in data["labels"])
print("labels:", len(ids), "positive:", sum(l["polarity"]=="positive" for l in data["labels"]),
      "negative:", sum(l["polarity"]=="negative" for l in data["labels"]), "uncertain:", unc,
      "problems:", problems)
```

## Your answer must contain, in this order

1. **Search log:** each search from step 3 with its hit count.
2. **Decisions:** one line per candidate site you examined, including the ones you decided not to label, with the reason.
3. **Self-check output** showing `problems: 0`.
4. **Questions for the repository owner:** any case you are unsure about, written as a yes/no question in plain language (for example: "Does `triage.py` ever execute a tool the model chose, or does it only return a structured answer?"). If none, write "none".
5. **The JSON block.**
