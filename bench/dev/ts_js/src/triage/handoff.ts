import { Agent, run } from '@openai/agents';

const billingSpecialist = new Agent({
  name: 'Billing specialist',
  instructions: 'Explain invoices in plain language.',
});

const refundsSpecialist = new Agent({
  name: 'Refunds specialist',
  instructions: 'Explain the refund policy.',
});

export const triageAgent = new Agent({
  name: 'Triage',
  instructions: 'Route the customer to the right specialist.',
  handoffs: [billingSpecialist, refundsSpecialist],
});

export async function route(message: string) {
  return run(triageAgent, message);
}
