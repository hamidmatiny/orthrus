**Search log:**

- openai: 1
- anthropic: 0
- ChatAnthropic: 0
- ChatOpenAI: 0
- ChatOllama: 0
- ChatXAI: 0
- xai: 0
- grok: 3
- ollama: 0
- gemini: 7
- genai: 0
- bedrock: 0
- azure: 0
- mistral: 2
- groq: 0
- openrouter: 0
- init_chat_model: 0
- litellm: 0
- bind_tools: 0
- bindTools: 0
- tools=: 0
- tools:: 0
- tool_calls: 0
- tool_use: 0
- tool_result: 0
- ToolMessage: 0
- ToolNode: 0
- @tool: 0
- function_call: 0
- langgraph: 0
- StateGraph: 0
- create_react_agent: 0
- create_agent: 0
- AgentExecutor: 0
- crewai: 0
- Agent(: 0
- Runner.run: 0
- LlmAgent: 0
- autogen: 0
- semantic_kernel: 0
- agent_framework: 0
- pydantic_ai: 0
- smolagents: 0
- llama_index: 0
- strands: 0
- mastra: 0
- generateText: 0
- streamText: 0
- langchain4j: 0
- spring.ai: 0
- langchaingo: 0
- claude: 14
- codex: 7
- copilot: 5
- agy: 0
- kimi: 1
- mcp.json / .mcp.json / mcp_config.json / claude_desktop_config.json / mcpServers / [mcp_servers: 0
- .github/workflows/: 1 file (release.yml); no `uses:` of anthropics/claude-code-action, openai/codex-action, google-github-actions/run-gemini-cli; no `run:` of agent CLIs or in-repo agent scripts; no copilot-setup-steps.yml
- *.tf / k8s manifests defining agent workloads or managed agent services: 0

**Decisions:**

- `main/src/main/kotlin/.../skill/AgentSkill.kt` (AGENTS list, detect paths for claude-code/codex/gemini-cli/github-copilot/grok/kimi-code-cli/mistral-vibe/etc., ProcessBuilder at L335): not an agent — only detects installed coding agents and copies a skill folder into their skill directories; ProcessBuilder runs only `python --version` (or equivalent). No model client, no tool binding, no autonomous loop. (not labelled)
- `main/src/main/kotlin/.../actions/AgentSkillAction.kt`: UI action to install/remove the skill for detected agents; no LLM/agent loop. (not labelled)
- `skills/code-trace-tree/scripts/*.py` (trace_tree.py, create_tree.py, request_refresh*.py, etc.): pure file/XML storage helpers invoked by external coding agents; no model client, no tool-calling loop. (not labelled; skill is a tool_provider for other agents)
- `skills/code-trace-tree/SKILL.md`, README.md, docs/release-notes.md: documentation/mentions of external agents (Claude Code, Codex, Copilot, Gemini CLI, etc.) and explicit statement that the plugin does not ship an AI agent. (not labelled)
- `.github/workflows/release.yml`: builds plugin + skill ZIP and publishes; no agent action or agent CLI. (not labelled)
- Test paths (`main/src/test/.../AgentSkillTest.kt`, SkillProcess.kt, etc.): out of scope by D2. (not labelled)
- No MCP client config files, no CI agent steps, no k8s/managed-cloud agent resources found.

**Self-check output:**
```
labels: 0 positive: 0 negative: 0 uncertain: 0 problems: 0
```

**Questions for the repository owner:**
none

```json
{
  "corpus": "fresh",
  "repo": "pidifa/code-trace-tree-jetbrains",
  "labels": []
}
```