**Search log:**

- model clients/SDKs (`openai|anthropic|ChatAnthropic|ChatOpenAI|ChatOllama|ChatXAI|xai|grok|ollama|gemini|genai|bedrock|azure|mistral|groq|openrouter|init_chat_model|litellm`): 254 hits across ~45 files (mostly docs/skills, design/ OpenAI fetch calls, test helpers, workflows naming suites)
- tools/loops (`bind_tools|bindTools|tools=|tools:|tool_calls|tool_use|tool_result|ToolMessage|ToolNode|@tool|function_call`): 123 hits (SKILL.md templates, design/ Responses API `tools: [{type:"image_generation"}]`, browse sidebar/server, test helpers)
- agent frameworks (`langgraph|StateGraph|create_react_agent|create_agent|AgentExecutor|crewai|Agent(|Runner.run|LlmAgent|autogen|semantic_kernel|agent_framework|pydantic_ai|smolagents|llama_index|strands|mastra|generateText|streamText|langchain4j|spring.ai|langchaingo`): 12 hits (mostly incidental “Agent” method names / comments)
- agent CLIs (`claude|codex|gemini|copilot|agy|kimi` as program names): 1873 hits (heavy in SKILL.md / resolvers templates, AGENTS.md, CLAUDE.md, CI suite names, sidebar-agent spawn, test runners)
- MCP client config (`mcp.json|.mcp.json|mcp_config.json|claude_desktop_config.json|mcpServers|[mcp_servers`): 0 hits
- CI (`.github/workflows/` for agent actions `anthropics/claude-code-action|openai/codex-action|google-github-actions/run-gemini-cli`, `run:` agent CLIs, `copilot-setup-steps.yml`): 0 agent-action uses; workflows run `bun test` on e2e suites and docker builds
- K8s / Terraform (`*.tf`, deployment manifests for Bedrock/Vertex agents): 0

**Decisions:**

- `browse/src/sidebar-agent.ts:163` (`claude -p` + `--allowedTools Bash,Read,Glob,Grep` then `spawn('claude', ...)`): **positive** `framework_agent` D1.K1 — packaged agent CLI launched non-interactively with tools.
- `browse/src/server.ts:406` (builds identical `['-p', ...]` args, appends to queue JSONL): **negative** — does not spawn/launch; only enqueues for sidebar-agent.
- `design/src/generate.ts:52` (and identical patterns in `evolve.ts`, `iterate.ts`, `variants.ts`, `prototype.ts`): **negative** — single Responses API call; `image_generation` tool runs server-side inside OpenAI; no client-side execute-and-feed-back loop.
- Other design/ OpenAI `chat/completions` or `responses` calls (`check.ts`, `design-to-code.ts`, `diff.ts`, `memory.ts`, etc.): **negative** (single inference, no tools or no client loop); not labelled individually (detector hard-case covered by generate.ts).
- `test/helpers/session-runner.ts:157` (and `codex-session-runner.ts`, `gemini-session-runner.ts`): **negative** — real `claude -p` / codex / gemini launches but under `test/` (D2).
- `test/helpers/llm-judge.ts` Anthropic `messages.create`: **negative** (single call, no tools, test path).
- All `scripts/resolvers/*.ts` `codex exec "..."` strings: **negative** — prompt/template text emitted into SKILL.md for an outer agent to optionally run; this repo’s code never executes them.
- `agents/openai.yaml`, skill docs, AGENTS.md, CLAUDE.md, comments mentioning agents: **negative** (descriptions / config for skill packaging, not agents).
- CI `run: EVALS=1 bun test ...`: **negative** — runs tests; does not directly invoke an agent CLI or in-repo D1.K1 agent script outside test paths.
- No MCP server configs, no k8s/TF managed agents, no framework constructors with tools+loop.

**Self-check output:**
```
labels: 4 positive: 1 negative: 3 uncertain: 0 problems: 0
```

**Questions for the repository owner:**  
none

```json
{
  "corpus": "fresh",
  "repo": "no-session/pstack",
  "labels": [
    {
      "id": "L0001",
      "file": "browse/src/sidebar-agent.ts",
      "line_start": 161,
      "line_end": 174,
      "anchor_line": 163,
      "anchor": "let claudeArgs = ['-p', prompt, '--output-format', 'stream-json', '--verbose',",
      "polarity": "positive",
      "kind": "framework_agent",
      "rule": "D1.K1",
      "attributes": {
        "framework": "claude-code",
        "model_provider": "anthropic",
        "tools": ["Bash", "Glob", "Grep", "Read"]
      },
      "note": "spawns claude -p with allowed tools Bash,Read,Glob,Grep in non-interactive agent mode"
    },
    {
      "id": "L0002",
      "file": "design/src/generate.ts",
      "line_start": 43,
      "line_end": 59,
      "anchor_line": 52,
      "anchor": "tools: [{",
      "polarity": "negative",
      "kind": "framework_agent",
      "rule": "D2",
      "note": "single Responses API call with server-side image_generation tool; no client-side tool execution loop that feeds results back to the model"
    },
    {
      "id": "L0003",
      "file": "browse/src/server.ts",
      "line_start": 405,
      "line_end": 420,
      "anchor_line": 406,
      "anchor": "const args = ['-p', prompt, '--output-format', 'stream-json', '--verbose',",
      "polarity": "negative",
      "kind": "framework_agent",
      "rule": "D2",
      "note": "constructs claude -p args and writes them to a queue file; does not itself spawn or launch the agent CLI"
    },
    {
      "id": "L0004",
      "file": "test/helpers/session-runner.ts",
      "line_start": 154,
      "line_end": 175,
      "anchor_line": 157,
      "anchor": "'-p',",
      "polarity": "negative",
      "kind": "framework_agent",
      "rule": "D2",
      "note": "agent CLI launch under test/ path; tests are negative per D2 even when they run real agents"
    }
  ]
}
```