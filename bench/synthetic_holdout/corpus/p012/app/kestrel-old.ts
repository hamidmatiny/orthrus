function clamp(v: number, lo: number, hi: number): number {
  return Math.max(lo, Math.min(hi, v));
}

const RETRIES = 2;


/*
export const kestrel = createAgent({ model: 'openai:gpt-6.2-sol', tools: [lookup] });
*/
export const KESTREL_ENABLED = false;
