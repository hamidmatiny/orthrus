// ADR-0050 fixture: a tool loop on Kimi through Moonshot's OpenAI-compatible API.
import OpenAI from "openai";

const client = new OpenAI({ baseURL: "https://api.moonshot.cn/v1", apiKey: process.env.MOONSHOT_API_KEY });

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
