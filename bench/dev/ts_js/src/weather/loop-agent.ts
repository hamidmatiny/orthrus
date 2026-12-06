import { ToolLoopAgent, tool } from 'ai';
import { z } from 'zod';

export const weatherAgent = new ToolLoopAgent({
  model: 'anthropic/claude-sonnet-5.5',
  tools: {
    weather: tool({
      description: 'Get the weather in a location',
      inputSchema: z.object({ location: z.string() }),
      execute: async ({ location }) => ({ location, temperature: 21 }),
    }),
  },
});

export async function forecast(city: string) {
  const result = await weatherAgent.generate({ prompt: `What is the weather in ${city}?` });
  return result.text;
}
