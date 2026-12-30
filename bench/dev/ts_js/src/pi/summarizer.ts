import { Agent } from "@earendil-works/pi-agent-core";

// A pi-agent-core agent with no tools: it only answers in text.
export function makeSummarizer(model: unknown) {
  return new Agent({
    initialState: {
      systemPrompt: "Summarize the text you are given in three sentences.",
      model,
    },
  });
}
