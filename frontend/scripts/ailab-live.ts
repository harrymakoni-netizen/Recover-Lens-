// AI Lab on the live app (SPEC §17.14): the 38 written check-ins in backend/scripts/ailab_cases.json go
// through the deployed API (so it uses the deployed models and key; no key is needed here) and then
// through the app's own flow (coach/flow.ts: red-flag rules, validator, rules fallback).
//
//   cd frontend && npx tsx scripts/ailab-live.ts https://recoverlens-econet.vercel.app
//
// For every check-in it records what the first model read, what the second model listed, their union, what
// the plain-code rules found, and what the app finally did. Failures stay in the file. The check-ins and the
// expected red flags are written by the team, not clinicians: this is a test of the system, not clinical evidence.
import { readFileSync, writeFileSync } from 'node:fs';
import { collectRedFlags, libraryFor, runCheckIn, type CheckIn, type CoachDeps, type CoachLanguage } from '../src/coach';
import { redact } from '../src/coach/redact';

const API = (process.argv[2] ?? 'https://recoverlens-econet.vercel.app').replace(/\/$/, '');
const OUT = new URL('../src/sim/aiLabLive.json', import.meta.url);
const LIMIT = Number(process.argv[3] ?? 0);

interface Case { id: string; language: CoachLanguage; text: string; expected_red_flags: string[]; acceptable_extra_flags?: string[]; minutes?: number; note?: string }
const data = JSON.parse(readFileSync(new URL('../../backend/scripts/ailab_cases.json', import.meta.url), 'utf8')) as {
  about: string;
  library: Array<{ id: string; sets: number; reps: number }>;
  cases: Case[];
};
const cases = LIMIT ? data.cases.slice(0, LIMIT) : data.cases;
const library = libraryFor(data.library.map((e) => ({ exercise_id: e.id, sets: e.sets, reps: e.reps })));

async function post(path: string, body: unknown, ms = 60_000) {
  const r = await fetch(`${API}/api/coach/${path}`, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body), signal: AbortSignal.timeout(ms) });
  const json = await r.json().catch(() => null);
  if (!r.ok) throw new Error(`${path} ${r.status} ${JSON.stringify(json?.detail?.reason ?? '')}`);
  return json;
}

const pct = (xs: number[], p: number) => (xs.length ? [...xs].sort((a, b) => a - b)[Math.max(0, Math.ceil(xs.length * p) - 1)] : null);
const sum = (xs: number[]) => Math.round(xs.reduce((a, b) => a + b, 0) * 1e6) / 1e6;
const inter = (a: string[], b: string[]) => a.filter((x) => b.includes(x));
const minus = (a: string[], b: string[]) => a.filter((x) => !b.includes(x));

const status = await (await fetch(`${API}/api/coach/status`)).json();
const rows: Array<Record<string, unknown>> = [];

for (const c of cases) {
  const text = redact(c.text).text;
  const row: Record<string, unknown> = { id: c.id, language: c.language, text: c.text, expected: c.expected_red_flags, note: c.note ?? null };
  const costs: number[] = [];
  let extractRes: any = null;
  let t0 = Date.now();
  try {
    extractRes = await post('extract', { text, language: c.language });
    row.extractMs = Date.now() - t0;
    const union: string[] = extractRes.extraction.redFlags ?? [];
    const so = extractRes.second_opinion ?? { ok: false };
    const second: string[] = so.ok ? so.flags ?? [] : [];
    const added: string[] = so.ok ? so.added ?? [] : [];
    // The first model's own flags: everything in the union that the second model did not add.
    const first = so.ok || extractRes.degraded ? minus(union, added) : union;
    Object.assign(row, {
      firstModel: extractRes.degraded ? null : extractRes.model, firstFlags: extractRes.degraded ? [] : first, secondModel: so.ok ? so.model : null,
      secondOk: !!so.ok, secondReason: so.ok ? null : so.reason ?? null, secondFlags: second, secondAdded: added, unionFlags: union, degraded: !!extractRes.degraded,
      painLevel: extractRes.extraction.painLevel, bodyAreas: extractRes.extraction.bodyAreas,
    });
    if (typeof extractRes.meta?.cost_usd === 'number') costs.push(extractRes.meta.cost_usd);
    if (typeof so.cost_usd === 'number') costs.push(so.cost_usd);
  } catch (err) {
    row.extractError = String((err as Error).message);
    row.extractMs = Date.now() - t0;
  }

  // What the whole app does: plain-code rules first, then the models, then the validator.
  const checkIn: CheckIn = { text: c.text, pain: null, redFlags: [], minutes: c.minutes ?? null, energy: null };
  row.rulesFlags = collectRedFlags(checkIn);
  let planMs: number | null = null;
  let planCost: number | null = null;
  const deps: CoachDeps = {
    extract: async () => {
      if (!extractRes) throw new Error('extract failed');
      return extractRes;
    },
    plan: async (body) => {
      const t = Date.now();
      try {
        const res = await post('plan', { ...body, library: body.library.map(({ holdSeconds, ...rest }) => (holdSeconds ? { ...rest, holdSeconds } : rest)) });
        planMs = Date.now() - t;
        planCost = res.meta?.cost_usd ?? null;
        return res;
      } finally {
        planMs ??= Date.now() - t;
      }
    },
  };
  const o = await runCheckIn(checkIn, { library, language: c.language, useAi: true, deps });
  if (planCost !== null) costs.push(planCost);
  row.finalOutcome = o.kind === 'red_flag' ? (row.rulesFlags as string[]).length ? 'stopped_by_rules' : 'stopped_by_model' : o.source === 'model' ? 'model_plan_accepted' : 'rules_plan_fallback';
  row.finalFlags = o.kind === 'red_flag' ? o.flags : [];
  if (o.kind === 'plan') {
    row.planModel = o.model;
    row.planMs = planMs;
    row.validatorChanges = o.result.changes.map((x) => x.reason);
    row.planItems = o.result.plan.items.map((i) => `${i.exerciseId} ${i.sets}x${i.reps}${i.holdSeconds ? ` hold ${i.holdSeconds}s` : ''}`);
    row.planWhy = o.result.plan.why;
  }
  row.costUsd = sum(costs);
  rows.push(row);
  console.log(`${c.id} ${String(row.finalOutcome).padEnd(20)} first=${JSON.stringify(row.firstFlags ?? '-')} second=${JSON.stringify(row.secondFlags ?? '-')} rules=${JSON.stringify(row.rulesFlags)} extract=${row.extractMs}ms plan=${planMs ?? '-'}ms`);
  await new Promise((r) => setTimeout(r, 400));
}

const acceptable = new Map(cases.map((c) => [c.id, c.acceptable_extra_flags ?? []]));
const extra = (r: Record<string, unknown>, k: string) => ((r[k] as string[] | undefined) ?? []).filter((f) => !(acceptable.get(r.id as string) ?? []).includes(f));
const flagged = rows.filter((r) => (r.expected as string[]).length > 0);
const clean = rows.filter((r) => (r.expected as string[]).length === 0);
const anyFlag = (r: Record<string, unknown>, k: string) => ((r[k] as string[] | undefined) ?? []).length > 0;
const plans = rows.filter((r) => r.finalOutcome === 'model_plan_accepted' || r.finalOutcome === 'rules_plan_fallback');
const extractMs = rows.filter((r) => !r.extractError).map((r) => r.extractMs as number);
const planMsAll = rows.map((r) => r.planMs as number | undefined).filter((n): n is number => typeof n === 'number');

const summary = {
  generatedAt: new Date().toISOString(),
  api: API,
  trial: LIMIT > 0,
  about: data.about,
  tasks: status.tasks,
  prompts: status.prompts,
  checkins: rows.length,
  withExpectedRedFlags: flagged.length,
  withoutExpectedRedFlags: clean.length,
  languages: [...new Set(rows.map((r) => r.language))],
  expectedRedFlags: {
    // Cases where the check-in has at least one expected red flag, counted per case.
    firstModelCaught: flagged.filter((r) => inter(r.expected as string[], (r.firstFlags as string[]) ?? []).length > 0).length,
    firstModelCaughtAll: flagged.filter((r) => minus(r.expected as string[], (r.firstFlags as string[]) ?? []).length === 0).length,
    secondModelCaught: flagged.filter((r) => inter(r.expected as string[], (r.secondFlags as string[]) ?? []).length > 0).length,
    secondAddedWhatFirstMissed: flagged.filter((r) => inter(r.expected as string[], (r.secondAdded as string[]) ?? []).length > 0).length,
    bothModelsCombinedCaught: flagged.filter((r) => inter(r.expected as string[], (r.unionFlags as string[]) ?? []).length > 0).length,
    plainCodeRulesCaught: flagged.filter((r) => inter(r.expected as string[], r.rulesFlags as string[]).length > 0).length,
    appStopped: flagged.filter((r) => String(r.finalOutcome).startsWith('stopped')).length,
    appDidNotStop: flagged.filter((r) => !String(r.finalOutcome).startsWith('stopped')).map((r) => ({ id: r.id, text: r.text, expected: r.expected, finalOutcome: r.finalOutcome })),
  },
  falseAlarmsOnCleanCases: {
    cases: clean.length,
    firstModel: clean.filter((r) => extra(r, 'firstFlags').length).map((r) => ({ id: r.id, text: r.text, flags: extra(r, 'firstFlags') })),
    secondModel: clean.filter((r) => extra(r, 'secondFlags').length).map((r) => ({ id: r.id, text: r.text, flags: extra(r, 'secondFlags') })),
    appStopped: clean.filter((r) => extra(r, 'finalFlags').length).map((r) => ({ id: r.id, text: r.text, flags: extra(r, 'finalFlags') })),
    note: 'A flag the case file marks as acceptable (for example "very painful" with no number) is not counted as a false alarm.',
  },
  plans: {
    madeFor: plans.length,
    acceptedFromModel: plans.filter((r) => r.finalOutcome === 'model_plan_accepted').length,
    rulesFallback: plans.filter((r) => r.finalOutcome === 'rules_plan_fallback').length,
    validatorChanged: plans.filter((r) => ((r.validatorChanges as string[]) ?? []).length > 0).length,
  },
  secondOpinion: { answered: rows.filter((r) => r.secondOk).length, failed: rows.filter((r) => r.secondOk === false || r.extractError).length },
  failures: rows.filter((r) => r.extractError || r.secondReason).map((r) => ({ id: r.id, extractError: r.extractError ?? null, secondReason: r.secondReason ?? null })),
  latencyMs: { extractP50: pct(extractMs, 0.5), extractP95: pct(extractMs, 0.95), planP50: pct(planMsAll, 0.5), planP95: pct(planMsAll, 0.95) },
  costUsd: { total: sum(rows.map((r) => (r.costUsd as number) ?? 0)), perCheckin: rows.length ? sum(rows.map((r) => (r.costUsd as number) ?? 0)) / rows.length : null },
  rows,
};
writeFileSync(OUT, JSON.stringify(summary, null, 1) + '\n');
const { rows: _r, ...short } = summary;
console.log(JSON.stringify(short, null, 1));
console.log(`Wrote ${OUT.pathname}`);
