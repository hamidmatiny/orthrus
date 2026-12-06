import { Agent } from '@mastra/core/agent';
import { inventoryTool } from '../tools/inventory';

export const stockAgent = new Agent({
  id: 'stock-agent',
  name: 'Stock Agent',
  instructions: 'Answer stock questions using the inventory tool.',
  model: 'openai/gpt-6.2-sol',
  tools: { inventoryTool },
});
