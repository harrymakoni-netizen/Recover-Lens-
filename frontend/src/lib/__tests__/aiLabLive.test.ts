import { describe, expect, it } from 'vitest';
import { parseLiveRun } from '../aiLabLive';

const good = {
  generatedAt: '2026-12-04T21:00:00Z',
  trial: false,
  api: 'https://example.test',
  checkins: 38,
  withExpectedRedFlags: 14,
  withoutExpectedRedFlags: 24,
  languages: ['en', 'sn', 'nd'],
  tasks: { fast: ['a'] },
  prompts: { checkin_extraction: 'v1' },
  expectedRedFlags: { firstModelCaught: 10, secondModelCaught: 11, secondAddedWhatFirstMissed: 2, bothModelsCombinedCaught: 12, plainCodeRulesCaught: 9, appStopped: 13, appDidNotStop: [] },
  falseAlarmsOnCleanCases: { cases: 24, firstModel: [], secondModel: [], appStopped: [] },
  plans: { madeFor: 24, acceptedFromModel: 24, rulesFallback: 0, validatorChanged: 1 },
  secondOpinion: { answered: 38, failed: 0 },
  failures: [],
  latencyMs: { extractP50: 5000, extractP95: 9000, planP50: 3000, planP95: 6000 },
  costUsd: { total: 0.4, perCheckin: 0.0105 },
};

describe('parseLiveRun', () => {
  it('accepts a complete file and keeps the numbers as they are', () => {
    const r = parseLiveRun(good);
    expect(r?.checkins).toBe(38);
    expect(r?.expectedRedFlags.secondAddedWhatFirstMissed).toBe(2);
    expect(r?.example).toBeUndefined();
  });
  it('keeps the example prompt and response when present', () => {
    const r = parseLiveRun({ ...good, example: { promptId: 'checkin_extraction', version: 'v1', system: 's', user: 'u', response: { a: 1 } } });
    expect(r?.example?.promptId).toBe('checkin_extraction');
  });
  it('treats a missing, empty or malformed file as no live run', () => {
    expect(parseLiveRun(undefined)).toBeNull();
    expect(parseLiveRun({})).toBeNull();
    expect(parseLiveRun({ ...good, checkins: 0 })).toBeNull();
    expect(parseLiveRun({ ...good, expectedRedFlags: { ...good.expectedRedFlags, appStopped: 'many' } })).toBeNull();
    expect(parseLiveRun({ ...good, falseAlarmsOnCleanCases: undefined })).toBeNull();
  });
  it('marks a trial run as a trial', () => {
    expect(parseLiveRun({ ...good, trial: true })?.trial).toBe(true);
  });
});
