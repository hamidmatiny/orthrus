import { Agent, run, tool } from '@openai/agents';
import { z } from 'zod';

const lookupOrder = tool({
  name: 'lookup_order',
  description: 'Look up the status of an order',
  parameters: z.object({ orderId: z.string() }),
  async execute({ orderId }) {
    return `order ${orderId}: in transit`;
  },
});

const cancelOrder = tool({
  name: 'cancel_order',
  description: 'Cancel an order that has not shipped',
  parameters: z.object({ orderId: z.string() }),
  async execute({ orderId }) {
    return `cancelled ${orderId}`;
  },
});

export const supportAgent = new Agent({
  name: 'Support',
  instructions: 'Help customers with their orders.',
  model: 'gpt-6.2-sol',
  tools: [lookupOrder, cancelOrder],
});

export async function answer(question: string): Promise<string | undefined> {
  const result = await run(supportAgent, question);
  return result.finalOutput;
}
