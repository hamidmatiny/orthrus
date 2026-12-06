import { Agent, tool } from '@openai/agents';
import { z } from 'zod';

const fakeTool = tool({
  name: 'fake',
  description: 'fake',
  parameters: z.object({}),
  async execute() {
    return 'ok';
  },
});

test('agent registers tools', () => {
  const agent = new Agent({ name: 'TestAgent', instructions: 'test', tools: [fakeTool] });
  expect(agent.tools.length).toBe(1);
});
