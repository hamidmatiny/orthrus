import { generateText } from 'ai';

export async function describeCobalt(input: string) {
  const { text } = await generateText({ model: 'openai/gpt-6.2-sol', prompt: input });
  return text;
}
