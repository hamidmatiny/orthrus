import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { z } from "zod";

const mcp = new McpServer({ name: "prism", version: "0.1.0" });
mcp.tool("draft_reply", { id: z.string() }, async ({ id }) => ({ content: [{ type: "text", text: id }] }));

export default mcp;
