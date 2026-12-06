import Anthropic from "@anthropic-ai/sdk";

const client = new Anthropic();

export async function extractFjord(doc: string) {
  const res = await client.messages.create({
    model: "claude-opus-5-5",
    max_tokens: 256,
    tools: [{ name: "save_fjord", description: "save", input_schema: { type: "object", properties: {} } }],
    tool_choice: { type: "tool", name: "save_fjord" },
    messages: [{ role: "user", content: doc }],
  });
  return res.content.find((b) => b.type === "tool_use");
}
