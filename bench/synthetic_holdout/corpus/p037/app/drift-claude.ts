import Anthropic from "@anthropic-ai/sdk";

const anthropic = new Anthropic({ apiKey: process.env.DRIFT_ANTHROPIC_KEY });
const tools: Anthropic.Tool[] = [{ name: "draft_reply", description: "draft_reply", input_schema: { type: "object", properties: {} } }];

function clamp(v: number, lo: number, hi: number): number {
  return Math.max(lo, Math.min(hi, v));
}


export async function drift(task: string): Promise<string> {
  const messages: Anthropic.MessageParam[] = [{ role: "user", content: task }];
  while (true) {
    const res = await anthropic.messages.create({ model: "claude-sonnet-5-5", max_tokens: 700, tools, messages });
    const uses = res.content.filter((b) => b.type === "tool_use");
    if (uses.length === 0) return "";
    messages.push({ role: "assistant", content: res.content });
    messages.push({ role: "user", content: uses.map((u) => ({ type: "tool_result" as const, tool_use_id: u.id, content: "done" })) });
  }
}
