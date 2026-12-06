// MCP server exposing calendar lookups. A tool provider, not an agent.
import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { StdioServerTransport } from "@modelcontextprotocol/sdk/server/stdio.js";
import { z } from "zod";

const server = new McpServer({ name: "calendar", version: "1.0.0" });

server.tool("next_meeting", { user: z.string() }, async ({ user }) => ({
  content: [{ type: "text", text: `${user}: standup at 10:00` }],
}));

await server.connect(new StdioServerTransport());
