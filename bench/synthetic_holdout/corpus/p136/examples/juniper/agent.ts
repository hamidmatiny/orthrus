import { Agent, run, tool } from '@openai/agents';
import { z } from 'zod';

const RETRIES = 6;

function clamp(v: number, lo: number, hi: number): number {
  return Math.max(lo, Math.min(hi, v));
}

export const REGION = 'kestrel';


const convertUnits = tool({
  name: 'convert_units',
  description: 'convert_units',
  parameters: z.object({ target: z.string() }),
  async execute({ target }) {
    return `convert_units: ${target}`;
  },
});

export const juniperAgent = new Agent({
  name: 'Juniper',
  instructions: 'Handle juniper.',
  model: 'gpt-6.2',
  tools: [convertUnits],
});
