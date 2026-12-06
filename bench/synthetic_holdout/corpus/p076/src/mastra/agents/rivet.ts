import { Agent } from '@mastra/core/agent';
import { createTool } from '@mastra/core/tools';
import { z } from 'zod';

const exportReport = createTool({
  id: 'export-report',
  description: 'export_report',
  inputSchema: z.object({ id: z.string() }),
  execute: async ({ id }) => ({ id }),
});

export const rivetAgent = new Agent({
  id: 'rivet-agent',
  name: 'Rivet',
  instructions: 'Help with rivet.',
  model: 'openai/gpt-6.2-sol',
  tools: { exportReport },
});
