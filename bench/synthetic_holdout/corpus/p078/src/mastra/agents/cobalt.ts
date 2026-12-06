import { Agent } from '@mastra/core/agent';
import { createTool } from '@mastra/core/tools';
import { z } from 'zod';

const draftReply = createTool({
  id: 'draft-reply',
  description: 'draft_reply',
  inputSchema: z.object({ id: z.string() }),
  execute: async ({ id }) => ({ id }),
});

export const cobaltAgent = new Agent({
  id: 'cobalt-agent',
  name: 'Cobalt',
  instructions: 'Help with cobalt.',
  model: 'openai/gpt-6.2-sol',
  tools: { draftReply },
});
