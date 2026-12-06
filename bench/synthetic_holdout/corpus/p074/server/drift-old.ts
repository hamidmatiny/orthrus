const RETRIES = 5;

function clamp(v: number, lo: number, hi: number): number {
  return Math.max(lo, Math.min(hi, v));
}

export const REGION = 'beacon';


/*
export const drift = createAgent({ model: 'openai:gpt-6.2-sol', tools: [lookup] });
*/
export const DRIFT_ENABLED = false;
