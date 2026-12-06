import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { z } from "zod";

const mcp = new McpServer({ name: "nimbus", version: "0.9.0" });
mcp.tool("rotate_key", { id: z.string() }, async ({ id }) => ({ content: [{ type: "text", text: id }] }));

export default mcp;
