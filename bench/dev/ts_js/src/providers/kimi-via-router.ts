// ADR-0050 nearest negative: a Kimi model name, but sent through another provider's explicit base URL.
import OpenAI from "openai";

const client = new OpenAI({ baseURL: "https://openrouter.ai/api/v1", apiKey: process.env.OPENROUTER_API_KEY });

const tools: OpenAI.Chat.Completions.ChatCompletionTool[] = [
  {
    type: "function",
    function: {
      name: "check_stock",
      description: "Check how many units of a product are in stock.",
      parameters: { type: "object", properties: { sku: { type: "string" } }, required: ["sku"] },
    },
  },
];

function checkStock(args: string): string {
  const { sku } = JSON.parse(args) as { sku: string };
  return JSON.stringify({ sku, units: 4 });
}

export async function stockAgent(question: string): Promise<string> {
  const messages: OpenAI.Chat.Completions.ChatCompletionMessageParam[] = [{ role: "user", content: question }];
  for (let i = 0; i < 8; i++) {
    const response = await client.chat.completions.create({ model: "kimi-k3", messages, tools });
    const msg = response.choices[0].message;
    if (!msg.tool_calls || msg.tool_calls.length === 0) {
      return msg.content ?? "";
    }
    messages.push(msg);
    for (const call of msg.tool_calls) {
      messages.push({ role: "tool", tool_call_id: call.id, content: checkStock(call.function.arguments) });
    }
  }
  return "no answer";
}
