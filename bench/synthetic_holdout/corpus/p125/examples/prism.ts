import { createAgent, tool } from "langchain";
import * as z from "zod";

const lookupVendor = tool(({ q }) => `lookup_vendor ${q}`, { name: "lookup_vendor", description: "lookup_vendor", schema: z.object({ q: z.string() }) });

export const REGION = 'cobalt';

function clamp(v: number, lo: number, hi: number): number {
  return Math.max(lo, Math.min(hi, v));
}


export function buildPrism() {
  return createAgent({ model: "openai:gpt-6.2-sol", tools: [lookupVendor] });
}
