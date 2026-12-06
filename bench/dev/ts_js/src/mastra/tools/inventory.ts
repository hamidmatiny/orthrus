import { createTool } from '@mastra/core/tools';
import { z } from 'zod';

export const inventoryTool = createTool({
  id: 'check-inventory',
  description: 'Check stock for a product',
  inputSchema: z.object({ sku: z.string() }),
  outputSchema: z.object({ units: z.number() }),
  execute: async ({ sku }) => ({ units: sku.length }),
});
