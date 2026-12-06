import { Agent } from '@mastra/core/agent';
import { createTool } from '@mastra/core/tools';
import { z } from 'zod';

const archiveThread = createTool({
  id: 'archive-thread',
  description: 'archive_thread',
  inputSchema: z.object({ id: z.string() }),
  execute: async ({ id }) => ({ id }),
});

export const harborAgent = new Agent({
  id: 'harbor-agent',
  name: 'Harbor',
  instructions: 'Help with harbor.',
  model: 'openai/gpt-6.2-sol',
  tools: { archiveThread },
});
