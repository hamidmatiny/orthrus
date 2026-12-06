import { Agent, tool } from '@openai/agents';
import { z } from 'zod';

const noop = tool({ name: 'noop', description: 'noop', parameters: z.object({}), async execute() { return ''; } });

it('builds lumen', () => {
  const a = new Agent({ name: 'lumen-test', instructions: 't', tools: [noop] });
  expect(a).toBeDefined();
});
