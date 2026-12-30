**Search log**

- openai: 293  
- anthropic: 25  
- ChatAnthropic: 0  
- ChatOpenAI: 0  
- ChatOllama: 0  
- ChatXAI: 0  
- xai: 0  
- grok: 1  
- ollama: 18  
- gemini: 329  
- genai: 0  
- bedrock: 0  
- azure: 0  
- mistral: 0  
- groq: 83  
- openrouter: 32  
- init_chat_model: 0  
- litellm: 0  
- bind_tools: 0  
- bindTools: 0  
- tools=: 0  
- tools:: 11  
- tool_calls: 56  
- tool_use: 16  
- tool_result: 4  
- ToolMessage: 0  
- ToolNode: 0  
- @tool: 0  
- function_call: 20  
- langgraph / StateGraph / create_react_agent / create_agent / AgentExecutor / crewai / Runner.run / LlmAgent / autogen / semantic_kernel / agent_framework / pydantic_ai / smolagents / llama_index / strands / mastra / generateText / streamText / langchain4j / spring.ai / langchaingo: 0  
- Agent(: 45  
- claude: 134  
- codex: 0  
- copilot: 1  
- agy / kimi: 0  
- mcp.json / .mcp.json / mcp_config.json / claude_desktop_config.json: 0  
- mcpServers: 18  
- [mcp_servers: 0  
- .github/workflows: none  
- *.tf: none  

**Decisions**

- `src/LarAgent.php` `processResponse` tool loop (`processTools` → recursive `run()`): positive `framework_agent` (custom hand-written loop with model + tools + feedback).  
- `src/Agent.php` `setupAgent` / `LarAgent::setup` + `prepareAgent` `setTools`: positive `framework_agent` (framework constructor wiring driver + tools; loop in LarAgent).  
- `config/laragent.php` `'github'` and `'mcp_server_memory'` under `mcp_servers`: positive `mcp_server_config` (read by `MCPClient` via `config('laragent.mcp_servers')`).  
- `src/BuiltIn/Agents/ChatSummarizerAgent.php`: negative (no tools, no built-in actions; single-shot summarizer chat wrapper).  
- `src/BuiltIn/Agents/ChatSymbolizerAgent.php`: negative (no tools; structured-output-only chat wrapper).  
- `src/Drivers/OpenAi/BaseOpenAiDriver.php` `chat()->create`: negative (single LLM call; execution/loop live in LarAgent).  
- Other driver `sendMessage` sites (Claude, Groq, Gemini, Responses): same pattern, not separately labelled.  
- `src/API/Completions.php` PhantomTool registration: negative (tools never executed; `processToolCall` skips PhantomTool).  
- `src/Commands/AgentChatCommand.php`: interactive human-in-the-loop CLI over user agents; not an agent definition.  
- Controllers / stubs / `AGENTS.md` / truncation strategies that *use* the built-in agents: no additional agent sites.  
- No CI workflows, no K8s/Terraform agent workloads, no agent-CLI launches.

**Self-check output**

```
labels: 7 positive: 4 negative: 3 uncertain: 0 problems: 0
```

**Questions for the repository owner**

none

**JSON**

```json
{
  "corpus": "fresh",
  "repo": "MaestroError/LarAgent",
  "labels": [
    {
      "id": "L0001",
      "file": "src/LarAgent.php",
      "line_start": 630,
      "line_end": 662,
      "anchor_line": 661,
      "anchor": "return $this->run();",
      "polarity": "positive",
      "kind": "framework_agent",
      "rule": "D1.K1",
      "attributes": {
        "framework": "custom",
        "model_provider": "unknown"
      },
      "note": "hand-written tool loop: processTools then recursive run() with tool results"
    },
    {
      "id": "L0002",
      "file": "src/Agent.php",
      "line_start": 2374,
      "line_end": 2378,
      "anchor_line": 2377,
      "anchor": "$this->agent = LarAgent::setup($this->llmDriver, $this->chatHistory(), $config);",
      "polarity": "positive",
      "kind": "framework_agent",
      "rule": "D1.K1",
      "attributes": {
        "framework": "custom",
        "model_provider": "unknown"
      },
      "note": "framework constructor wiring LLM driver into LarAgent; tools bound in prepareAgent and loop in LarAgent"
    },
    {
      "id": "L0003",
      "file": "config/laragent.php",
      "line_start": 183,
      "line_end": 193,
      "anchor_line": 183,
      "anchor": "'github' => [",
      "polarity": "positive",
      "kind": "mcp_server_config",
      "rule": "D1.K2",
      "attributes": {
        "framework": "custom"
      },
      "note": "MCP server entry read by MCPClient via config('laragent.mcp_servers')"
    },
    {
      "id": "L0004",
      "file": "config/laragent.php",
      "line_start": 194,
      "line_end": 207,
      "anchor_line": 194,
      "anchor": "'mcp_server_memory' => [",
      "polarity": "positive",
      "kind": "mcp_server_config",
      "rule": "D1.K2",
      "attributes": {
        "framework": "custom"
      },
      "note": "MCP server entry read by MCPClient via config('laragent.mcp_servers')"
    },
    {
      "id": "L0005",
      "file": "src/BuiltIn/Agents/ChatSummarizerAgent.php",
      "line_start": 8,
      "line_end": 16,
      "anchor_line": 8,
      "anchor": "class ChatSummarizerAgent extends Agent",
      "polarity": "negative",
      "kind": "framework_agent",
      "rule": "D2",
      "note": "framework agent with no tools and no built-in actions; used as single-shot summarizer chat wrapper"
    },
    {
      "id": "L0006",
      "file": "src/BuiltIn/Agents/ChatSymbolizerAgent.php",
      "line_start": 9,
      "line_end": 19,
      "anchor_line": 9,
      "anchor": "class ChatSymbolizerAgent extends Agent",
      "polarity": "negative",
      "kind": "framework_agent",
      "rule": "D2",
      "note": "framework agent with no tools; structured-output only chat wrapper for message symbolization"
    },
    {
      "id": "L0007",
      "file": "src/Drivers/OpenAi/BaseOpenAiDriver.php",
      "line_start": 59,
      "line_end": 75,
      "anchor_line": 69,
      "anchor": "$this->lastResponse = $this->client->chat()->create($payload);",
      "polarity": "negative",
      "kind": "framework_agent",
      "rule": "D2",
      "note": "single LLM API call; tool execution and autonomous loop live in LarAgent, not in the driver"
    }
  ]
}
```