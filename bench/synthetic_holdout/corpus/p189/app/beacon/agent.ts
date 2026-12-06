import * as oa from '@openai/agents';
import { z } from 'zod';

function clamp(v: number, lo: number, hi: number): number {
  return Math.max(lo, Math.min(hi, v));
}


const reserveSlot = oa.tool({
  name: 'reserve_slot',
  description: 'reserve_slot',
  parameters: z.object({ target: z.string() }),
  async execute({ target }) {
    return `reserve_slot: ${target}`;
  },
});

const archiveThread = oa.tool({
  name: 'archive_thread',
  description: 'archive_thread',
  parameters: z.object({ target: z.string() }),
  async execute({ target }) {
    return `archive_thread: ${target}`;
  },
});

export const beaconAgent = new oa.Agent({
  name: 'Beacon',
  instructions: 'Handle beacon.',
  model: 'gpt-6.2-sol',
  tools: [reserveSlot, archiveThread],
});
