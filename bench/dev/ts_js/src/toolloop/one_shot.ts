// One tool choice, run once, and its result returned to the caller (ADR-0044 F17 negative).
import OpenAI from "openai";
import { getWeather } from "./weather";

const client = new OpenAI();

export async function weatherFor(question: string): Promise<unknown> {
  const response = await client.chat.completions.create({
    model: "gpt-4o-mini",
    messages: [{ role: "user", content: question }],
    tools: [{ type: "function", function: { name: "get_weather", parameters: { type: "object" } } }],
    tool_choice: "required",
  });
  const call = response.choices[0].message.tool_calls?.[0];
  if (!call || call.function.name !== "get_weather") return null;
  return getWeather(JSON.parse(call.function.arguments));
}
