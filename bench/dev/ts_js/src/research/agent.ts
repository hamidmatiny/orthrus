import { createAgent, tool } from "langchain";
import * as z from "zod";

const searchPapers = tool(({ query }) => `papers about ${query}`, {
  name: "search_papers",
  description: "Search the paper index",
  schema: z.object({ query: z.string() }),
});

export const researchAgent = createAgent({
  model: "openai:gpt-6.2-sol",
  tools: [searchPapers],
  systemPrompt: "You find and summarise papers.",
});

export async function ask(question: string) {
  return researchAgent.invoke({ messages: [{ role: "user", content: question }] });
}
