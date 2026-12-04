import { describe, expect, it } from 'vitest';
import { parseAiLab } from '../aiLab';

const model = (over: object = {}) => ({
  model: 'm',
  reading: { expected: 4, caught: 3, answered: 10, missed: [], false_alarms: [] },
  second_opinion: { expected: 4, caught: 4, answered: 10, missed: [], false_alarms: [] },
  union_missed: [],
  plan: { runs: 5, clean: 4, empty: 0, problems: [] },
  failures: [],
  cost_usd_total: 0.01,
  cost_usd_per_checkin: 0.001,
  calls_without_cost: 0,
  latency_ms_avg: 900,
  latency_ms_p95: 1800,
  ...over,
});
const file = (over: object = {}) => ({ generated_at: '2026-12-05T10:00:00+00:00', checkins: 38, provider: 'caimex', models: [model()], ...over });

describe('AI Lab results file', () => {
  it('reads a well-formed file', () => {
    const r = parseAiLab(file({ trial: true, notes: ['a'], languages: ['en'], prompts: { session_plan: 'v1' } }));
    expect(r?.models[0].model).toBe('m');
    expect(r?.trial).toBe(true);
    expect(r?.checkins).toBe(38);
    expect(r?.notes).toEqual(['a']);
  });

  it('treats a missing or malformed file as "no results", so the page shows an honest empty state', () => {
    expect(parseAiLab(undefined)).toBeNull();
    expect(parseAiLab(null)).toBeNull();
    expect(parseAiLab([])).toBeNull();
    expect(parseAiLab(file({ models: [] }))).toBeNull();
    expect(parseAiLab(file({ models: [{ model: 'x' }] }))).toBeNull();
    expect(parseAiLab(file({ checkins: 'many' }))).toBeNull();
    expect(parseAiLab({ models: [model()] })).toBeNull();
  });
});
