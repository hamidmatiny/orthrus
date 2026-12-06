import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { z } from "zod";

const mcp = new McpServer({ name: "atlas", version: "0.9.0" });
mcp.tool("schedule_visit", { id: z.string() }, async ({ id }) => ({ content: [{ type: "text", text: id }] }));

export default mcp;
