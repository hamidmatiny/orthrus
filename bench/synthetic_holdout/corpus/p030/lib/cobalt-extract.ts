import Anthropic from "@anthropic-ai/sdk";

const client = new Anthropic();

export async function extractCobalt(doc: string) {
  const res = await client.messages.create({
    model: "claude-haiku-5-5",
    max_tokens: 256,
    tools: [{ name: "save_cobalt", description: "save", input_schema: { type: "object", properties: {} } }],
    tool_choice: { type: "tool", name: "save_cobalt" },
    messages: [{ role: "user", content: doc }],
  });
  return res.content.find((b) => b.type === "tool_use");
}
