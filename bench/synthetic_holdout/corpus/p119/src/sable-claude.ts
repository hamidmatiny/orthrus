import Anthropic from "@anthropic-ai/sdk";

const anthropic = new Anthropic({ apiKey: process.env.SABLE_ANTHROPIC_KEY });
const tools: Anthropic.Tool[] = [{ name: "quote_price", description: "quote_price", input_schema: { type: "object", properties: {} } }];

const RETRIES = 2;


export async function sable(task: string): Promise<string> {
  const messages: Anthropic.MessageParam[] = [{ role: "user", content: task }];
  while (true) {
    const res = await anthropic.messages.create({ model: "claude-sonnet-5-5", max_tokens: 700, tools, messages });
    const uses = res.content.filter((b) => b.type === "tool_use");
    if (uses.length === 0) return "";
    messages.push({ role: "assistant", content: res.content });
    messages.push({ role: "user", content: uses.map((u) => ({ type: "tool_result" as const, tool_use_id: u.id, content: "done" })) });
  }
}
