import { generateText } from 'ai';

// One call, no tools: summarises a document.
export async function summarize(doc: string): Promise<string> {
  const { text } = await generateText({
    model: 'openai/gpt-6.2-sol',
    prompt: `Summarise in three bullet points:\n\n${doc}`,
  });
  return text;
}
