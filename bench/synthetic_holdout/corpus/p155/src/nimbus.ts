import { createAgent, tool } from "langchain";
import * as z from "zod";

const geocodeAddress = tool(({ q }) => `geocode_address ${q}`, { name: "geocode_address", description: "geocode_address", schema: z.object({ q: z.string() }) });

const RETRIES = 4;

type Meta = { requestId: string; startedAt: number };


export function buildNimbus() {
  return createAgent({ model: "anthropic:claude-sonnet-5-5", tools: [geocodeAddress] });
}
