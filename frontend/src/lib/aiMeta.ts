// How a model call is shown to people (SPEC §17.14): "CAIMEX · deepseek-v4-flash · $0.0012".
// The cost comes from CAIMEx's x-caimex-cost-usd header, so it is left out when CAIMEx did not send one.

export interface CallMeta {
  provider: string;
  model: string;
  task?: string;
  cost_usd: number | null;
  prompt?: { id: string; version: string };
}

export interface SecondOpinion {
  ok: boolean;
  model?: string;
  provider?: string;
  flags?: string[];
  /** Red flags only the second model found. */
  added?: string[];
  cost_usd?: number | null;
  reason?: string;
}

const NAMES: Record<string, string> = { caimex: 'CAIMEX', gemini: 'Gemini' };

export const providerName = (p: string | null | undefined): string => (p ? (NAMES[p] ?? p) : '');

export const costText = (usd: number | null | undefined): string => (usd == null ? '' : `$${usd < 0.01 ? usd.toFixed(4) : usd.toFixed(3)}`);

/** "CAIMEX · deepseek-v4-flash · $0.0012" (parts that are not known are left out). */
export function metaLine(m: { provider?: string | null; model?: string | null; cost_usd?: number | null } | null | undefined): string {
  if (!m) return '';
  return [providerName(m.provider), m.model, costText(m.cost_usd)].filter(Boolean).join(' · ');
}
