# MCP setup

Copy `docs/examples/claude_desktop_config.json` into
`~/Library/Application Support/Claude/claude_desktop_config.json` on macOS. It defines one server:

```json
{ "mcpServers": { "weather": { "command": "uvx", "args": ["example-weather-mcp"] } } }
```
