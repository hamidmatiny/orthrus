import { generateText, isStepCount, tool } from 'ai';
import { z } from 'zod';

const getRate = tool({
  description: 'Get an exchange rate',
  inputSchema: z.object({ from: z.string(), to: z.string() }),
  execute: async ({ from, to }) => ({ from, to, rate: 1.1 }),
});

const { text } = await generateText({
  model: 'openai/gpt-6.2-sol',
  tools: { getRate },
  stopWhen: isStepCount(5),
  prompt: 'Convert 100 EUR to USD and then to JPY.',
});

console.log(text);
