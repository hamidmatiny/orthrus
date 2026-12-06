import { Agent, tool } from '@openai/agents';
import { z } from 'zod';

const noop = tool({ name: 'noop', description: 'noop', parameters: z.object({}), async execute() { return ''; } });

it('builds atlas', () => {
  const a = new Agent({ name: 'atlas-test', instructions: 't', tools: [noop] });
  expect(a).toBeDefined();
});
