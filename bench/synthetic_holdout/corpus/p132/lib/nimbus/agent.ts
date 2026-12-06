import { Agent, run, tool } from '@openai/agents';
import { z } from 'zod';

function clamp(v: number, lo: number, hi: number): number {
  return Math.max(lo, Math.min(hi, v));
}


const rotateKey = tool({
  name: 'rotate_key',
  description: 'rotate_key',
  parameters: z.object({ target: z.string() }),
  async execute({ target }) {
    return `rotate_key: ${target}`;
  },
});

const translateText = tool({
  name: 'translate_text',
  description: 'translate_text',
  parameters: z.object({ target: z.string() }),
  async execute({ target }) {
    return `translate_text: ${target}`;
  },
});

export const nimbusAgent = new Agent({
  name: 'Nimbus',
  instructions: 'Handle nimbus.',
  model: 'gpt-6.2',
  tools: [rotateKey, translateText],
});
