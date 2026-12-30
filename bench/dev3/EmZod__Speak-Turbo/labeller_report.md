**Search log:**
- model clients (`openai|anthropic|ChatAnthropic|ChatOpenAI|ChatOllama|ChatXAI|xai|grok|ollama|gemini|genai|bedrock|azure|mistral|groq|openrouter|init_chat_model|litellm`): 0 hits
- tools/loops (`bind_tools|bindTools|tools=|tools:|tool_calls|tool_use|tool_result|ToolMessage|ToolNode|@tool|function_call`): 0 hits
- agent frameworks (`langgraph|StateGraph|create_react_agent|create_agent|AgentExecutor|crewai|Agent(|Runner.run|LlmAgent|autogen|semantic_kernel|agent_framework|pydantic_ai|smolagents|llama_index|strands|mastra|generateText|streamText|langchain4j|spring.ai|langchaingo`): 0 hits
- agent CLI keywords (`claude|codex|gemini|copilot|agy|kimi`): 5 hits (all in `SKILL.md`, `README.md`, `package.json` documentation/keywords only)
- MCP client config patterns (`mcp.json|.mcp.json|mcp_config.json|claude_desktop_config.json|mcpServers|[mcp_servers`): 0 hits
- CI (`.github/workflows/`): 2 files; no `anthropics/claude-code-action`, `openai/codex-action`, `google-github-actions/run-gemini-cli`, or `copilot-setup-steps`; no `run:` that launches an agent CLI in agent mode
- Kubernetes manifests / Terraform `*.tf`: 0 files

**Decisions:**
- `package.json` keywords / `SKILL.md` / `README.md` mentions of “Claude”, “Claude Code”, “AI agents”: documentation and package metadata describing a TTS skill for external agents; not code that constructs or launches an agent → not labelled (D2; no plausible detector site for agent construction).
- `speakturbo/cli.py`, `speakturbo/daemon_streaming.py`, `speakturbo-cli/src/main.rs`: TTS CLI + local HTTP daemon using `pocket_tts.TTSModel` (speech model only); no LLM client, no tool binding, no autonomous loop → not labelled.
- `.github/workflows/ci.yml` and `install-test.yml`: ordinary build/test and `npx skills add` steps; no agent actions or agent-mode CLI invocations → not labelled.
- `AGENTS.md`: guidance for external AI agents editing this repo; not an agent implementation → not labelled.
- No MCP server config files present at client-read locations.
- No K8s workloads or managed-cloud agent IaC.
- Tests under `speakturbo/tests/` ignored per D2.

**Self-check output:**
```
labels: 0 positive: 0 negative: 0 uncertain: 0 problems: 0
```

**Questions for the repository owner:**
none

```json
{
  "corpus": "fresh",
  "repo": "EmZod/Speak-Turbo",
  "labels": []
}
```