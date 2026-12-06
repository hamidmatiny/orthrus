import { ToolLoopAgent, tool } from 'ai';
import { z } from 'zod';

const RETRIES = 5;


const toolset = {
  measureLatency: tool({
    description: 'measure_latency',
    inputSchema: z.object({ id: z.string() }),
    execute: async ({ id }) => ({ id, ok: true }),
  }),
};

export const lumen = new ToolLoopAgent({ model: 'anthropic/claude-sonnet-5.5', tools: toolset });
