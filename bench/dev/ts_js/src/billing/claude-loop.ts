import Anthropic from "@anthropic-ai/sdk";

const client = new Anthropic({ apiKey: process.env.BILLING_CLAUDE_KEY });

const tools: Anthropic.Tool[] = [
  {
    name: "get_balance",
    description: "Get the account balance for a customer.",
    input_schema: { type: "object", properties: { customer: { type: "string" } }, required: ["customer"] },
  },
];

function runTool(name: string, input: unknown): string {
  if (name === "get_balance") return JSON.stringify({ balance: 120 });
  throw new Error(`unknown tool ${name}`);
}

export async function billingAgent(question: string): Promise<string> {
  const messages: Anthropic.MessageParam[] = [{ role: "user", content: question }];
  for (let i = 0; i < 10; i++) {
    const response = await client.messages.create({ model: "claude-opus-5-5", max_tokens: 1024, tools, messages });
    const toolUse = response.content.find((block) => block.type === "tool_use");
    if (!toolUse || toolUse.type !== "tool_use") {
      return response.content.map((b) => (b.type === "text" ? b.text : "")).join("");
    }
    messages.push({ role: "assistant", content: response.content });
    messages.push({
      role: "user",
      content: [{ type: "tool_result", tool_use_id: toolUse.id, content: runTool(toolUse.name, toolUse.input) }],
    });
  }
  return "no answer";
}
