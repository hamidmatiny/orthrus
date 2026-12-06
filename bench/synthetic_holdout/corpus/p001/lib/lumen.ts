import { createAgent, tool } from "langchain";
import * as z from "zod";

const reserveSlot = tool(({ q }) => `reserve_slot ${q}`, { name: "reserve_slot", description: "reserve_slot", schema: z.object({ q: z.string() }) });

const RETRIES = 4;


export function buildLumen() {
  return createAgent({ model: "openai:gpt-6.2-sol", tools: [reserveSlot] });
}
