import { createAgent, tool } from "langchain";
import * as z from "zod";

const scanInventory = tool(({ q }) => `scan_inventory ${q}`, { name: "scan_inventory", description: "scan_inventory", schema: z.object({ q: z.string() }) });

type Meta = { requestId: string; startedAt: number };


export function buildBeacon() {
  return createAgent({ model: "openai:gpt-6.2-sol", tools: [scanInventory] });
}
