// AI Lab live run (SPEC §17.14): the file written by `npx tsx scripts/ailab-live.ts` in frontend/. Read-only.
// It is the whole system on the deployed app (models, plain-code rules, validator), not one model alone.
// If the file does not exist the page says nothing about it.

export interface LiveCase {
  id: string;
  text: string;
  flags?: string[];
  expected?: string[];
  finalOutcome?: string;
}

export interface LiveRun {
  generatedAt: string;
  trial: boolean;
  api: string;
  checkins: number;
  withExpectedRedFlags: number;
  withoutExpectedRedFlags: number;
  languages: string[];
  tasks: Record<string, string[]>;
  prompts: Record<string, string>;
  expectedRedFlags: {
    firstModelCaught: number;
    secondModelCaught: number;
    secondAddedWhatFirstMissed: number;
    bothModelsCombinedCaught: number;
    plainCodeRulesCaught: number;
    appStopped: number;
    appDidNotStop: LiveCase[];
  };
  falseAlarmsOnCleanCases: { cases: number; firstModel: LiveCase[]; secondModel: LiveCase[]; appStopped: LiveCase[] };
  plans: { madeFor: number; acceptedFromModel: number; rulesFallback: number; validatorChanged: number };
  secondOpinion: { answered: number; failed: number };
  failures: Array<{ id: string; extractError: string | null; secondReason: string | null }>;
  latencyMs: { extractP50: number | null; extractP95: number | null; planP50: number | null; planP95: number | null };
  costUsd: { total: number; perCheckin: number | null };
  /** Plain statements of what the run shows, written from the counts (including where the second opinion added nothing). */
  findings?: string[];
  /** A plain sentence about how this run compares with the earlier prompt version, written from the counts. */
  comparisonNote?: string;
  example?: { promptId: string; version: string; system: string; user: string; response: unknown };
}

const isObj = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v);

/** Accept the file only if it has the shape the page needs; anything else is treated as "no live run". */
export function parseLiveRun(raw: unknown): LiveRun | null {
  if (!isObj(raw)) return null;
  const { expectedRedFlags: e, falseAlarmsOnCleanCases: f, plans: p, secondOpinion: s, latencyMs: l, costUsd: c } = raw as Record<string, unknown>;
  if (!isObj(e) || !isObj(f) || !isObj(p) || !isObj(s) || !isObj(l) || !isObj(c)) return null;
  if (typeof raw.generatedAt !== 'string' || typeof raw.checkins !== 'number' || raw.checkins < 1) return null;
  if (!Array.isArray(e.appDidNotStop) || !Array.isArray(f.firstModel) || !Array.isArray(f.secondModel) || !Array.isArray(f.appStopped)) return null;
  for (const k of ['firstModelCaught', 'secondModelCaught', 'secondAddedWhatFirstMissed', 'bothModelsCombinedCaught', 'plainCodeRulesCaught', 'appStopped']) {
    if (typeof e[k] !== 'number') return null;
  }
  return {
    generatedAt: raw.generatedAt,
    trial: raw.trial === true,
    api: String(raw.api ?? ''),
    checkins: raw.checkins,
    withExpectedRedFlags: Number(raw.withExpectedRedFlags ?? 0),
    withoutExpectedRedFlags: Number(raw.withoutExpectedRedFlags ?? 0),
    languages: Array.isArray(raw.languages) ? raw.languages.map(String) : [],
    tasks: isObj(raw.tasks) ? (raw.tasks as Record<string, string[]>) : {},
    prompts: isObj(raw.prompts) ? (raw.prompts as Record<string, string>) : {},
    expectedRedFlags: e as unknown as LiveRun['expectedRedFlags'],
    falseAlarmsOnCleanCases: f as unknown as LiveRun['falseAlarmsOnCleanCases'],
    plans: p as unknown as LiveRun['plans'],
    secondOpinion: s as unknown as LiveRun['secondOpinion'],
    failures: Array.isArray(raw.failures) ? (raw.failures as LiveRun['failures']) : [],
    latencyMs: l as unknown as LiveRun['latencyMs'],
    costUsd: c as unknown as LiveRun['costUsd'],
    findings: Array.isArray(raw.findings) ? raw.findings.map(String) : undefined,
    comparisonNote: typeof raw.comparisonNote === 'string' ? raw.comparisonNote : undefined,
    example: isObj(raw.example) ? (raw.example as unknown as LiveRun['example']) : undefined,
  };
}

// The results file is optional: a missing file must not break the build.
const files = import.meta.glob('../sim/aiLabLive.json', { eager: true, import: 'default' }) as Record<string, unknown>;
export const liveRun: LiveRun | null = parseLiveRun(Object.values(files)[0]);

// The earlier run with the first version of the second-opinion prompt, kept to compare against (optional).
const earlier = import.meta.glob('../sim/aiLabLive.v1.json', { eager: true, import: 'default' }) as Record<string, unknown>;
export const liveRunV1: LiveRun | null = parseLiveRun(Object.values(earlier)[0]);
