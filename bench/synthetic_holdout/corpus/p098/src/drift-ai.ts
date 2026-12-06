import { generateText, isStepCount, tool } from 'ai';
import { z } from 'zod';

function clamp(v: number, lo: number, hi: number): number {
  return Math.max(lo, Math.min(hi, v));
}

export const REGION = 'garnet';


export async function drift(prompt: string) {
  const result = await generateText({
    model: 'openai/gpt-6.2-sol',
    tools: { quotePrice: tool({ description: 'quote_price', inputSchema: z.object({}), execute: async () => 'ok' }) },
    stopWhen: isStepCount(10),
    prompt,
  });
  return result.text;
}
