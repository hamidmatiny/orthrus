import { ToolLoopAgent, tool } from 'ai';
import { z } from 'zod';


const toolset = {
  listAssets: tool({
    description: 'list_assets',
    inputSchema: z.object({ id: z.string() }),
    execute: async ({ id }) => ({ id, ok: true }),
  }),
};

export const rivet = new ToolLoopAgent({ model: 'anthropic/claude-sonnet-5.5', tools: toolset });
