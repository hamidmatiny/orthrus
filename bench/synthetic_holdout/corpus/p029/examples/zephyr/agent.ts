import { Agent, run, tool } from '@openai/agents';
import { z } from 'zod';


const listAssets = tool({
  name: 'list_assets',
  description: 'list_assets',
  parameters: z.object({ target: z.string() }),
  async execute({ target }) {
    return `list_assets: ${target}`;
  },
});

export const zephyrAgent = new Agent({
  name: 'Zephyr',
  instructions: 'Handle zephyr.',
  model: 'gpt-6.2-sol',
  tools: [listAssets],
});
