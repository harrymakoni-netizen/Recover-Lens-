// AI Lab results (SPEC §17.14): the file written by `python -m scripts.ai_lab` in backend/. Read-only.
// If the file does not exist (the evaluation was never run), the page shows an honest empty state.

export interface LabMiss {
  id: string;
  text: string;
  missed?: string[];
  extra?: string[];
  problems?: string[];
}

interface LabCounts {
  expected: number;
  caught: number;
  answered: number;
  missed: LabMiss[];
  false_alarms: LabMiss[];
}

export interface LabModel {
  model: string;
  reading: LabCounts;
  second_opinion: LabCounts;
  union_missed: LabMiss[];
  plan: { runs: number; clean: number; empty: number; problems: LabMiss[] };
  failures: Array<{ id: string; step: string; error: string }>;
  cost_usd_total: number | null;
  cost_usd_per_checkin: number | null;
  calls_without_cost: number;
  latency_ms_avg: number | null;
  latency_ms_p95: number | null;
}

export interface LabResult {
  generated_at: string;
  trial: boolean;
  provider: string;
  about: string;
  checkins: number;
  with_expected_red_flags: number;
  languages: string[];
  prompts: Record<string, string>;
  models: LabModel[];
  notes: string[];
}

const isObj = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v);

/** Accept the file only if it has the shape the page needs; anything else is treated as "no results". */
export function parseAiLab(raw: unknown): LabResult | null {
  if (!isObj(raw) || !Array.isArray(raw.models) || raw.models.length === 0) return null;
  const okModel = (m: unknown) =>
    isObj(m) && typeof m.model === 'string' && isObj(m.reading) && isObj(m.second_opinion) && isObj(m.plan) && Array.isArray(m.failures);
  if (!raw.models.every(okModel)) return null;
  if (typeof raw.generated_at !== 'string' || typeof raw.checkins !== 'number') return null;
  return {
    generated_at: raw.generated_at,
    trial: raw.trial === true,
    provider: String(raw.provider ?? ''),
    about: String(raw.about ?? ''),
    checkins: raw.checkins,
    with_expected_red_flags: Number(raw.with_expected_red_flags ?? 0),
    languages: Array.isArray(raw.languages) ? raw.languages.map(String) : [],
    prompts: isObj(raw.prompts) ? (raw.prompts as Record<string, string>) : {},
    models: raw.models as LabModel[],
    notes: Array.isArray(raw.notes) ? raw.notes.map(String) : [],
  };
}

// The results file is optional: a missing file must not break the build.
const files = import.meta.glob('../sim/aiLab.json', { eager: true, import: 'default' }) as Record<string, unknown>;
export const aiLabResult: LabResult | null = parseAiLab(Object.values(files)[0]);
