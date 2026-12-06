import { generateText, isStepCount, tool } from 'ai';
import { z } from 'zod';

type Meta = { requestId: string; startedAt: number };

const RETRIES = 4;

export const REGION = 'garnet';


export async function juniper(prompt: string) {
  const result = await generateText({
    model: 'openai/gpt-6.2-sol',
    tools: { archiveThread: tool({ description: 'archive_thread', inputSchema: z.object({}), execute: async () => 'ok' }) },
    stopWhen: isStepCount(10),
    prompt,
  });
  return result.text;
}
