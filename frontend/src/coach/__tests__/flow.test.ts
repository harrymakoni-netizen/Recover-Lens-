import { describe, expect, it, vi } from 'vitest';
import { metaLine } from '../../lib/aiMeta';
import { libraryFor, mergeExtraction, runCheckIn, EMPTY_EXTRACTION, type CheckIn, type CoachDeps } from '..';

const library = libraryFor([
  { exercise_id: 'mini_squat', sets: 3, reps: 10 },
  { exercise_id: 'shoulder_abduction', sets: 3, reps: 10 },
]);
const checkIn = (over: Partial<CheckIn> = {}): CheckIn => ({ text: '', pain: 2, redFlags: [], minutes: null, energy: null, ...over });
const extraction = (over: object = {}) => ({ painLevel: null, bodyAreas: [], symptoms: [], energy: null, minutesAvailable: null, barriers: [], redFlags: [], ...over });

function deps(over: Partial<CoachDeps> = {}): CoachDeps & { extract: ReturnType<typeof vi.fn>; plan: ReturnType<typeof vi.fn> } {
  return {
    extract: vi.fn(async () => ({ extraction: extraction(), model: 'm1' })),
    plan: vi.fn(async () => ({ plan: { items: [{ exerciseId: 'shoulder_abduction', sets: 2, reps: 8 }], technique: 'graded_tasks', why: 'Gentle today.' }, model: 'm2' })),
    ...over,
  } as never;
}
const run = (c: CheckIn, d: CoachDeps, useAi = true) => runCheckIn(c, { library, language: 'en', useAi, deps: d });

describe('check-in flow', () => {
  it('stops at a red flag before any model call', async () => {
    const d = deps();
    expect(await run(checkIn({ text: 'I fell over' }), d)).toEqual({ kind: 'red_flag', flags: ['fall'] });
    expect(await run(checkIn({ pain: 9 }), d)).toEqual({ kind: 'red_flag', flags: ['severe_pain'] });
    expect(d.extract).not.toHaveBeenCalled();
    expect(d.plan).not.toHaveBeenCalled();
  });

  it('stops when the model reads a red flag the patterns missed', async () => {
    const d = deps({ extract: vi.fn(async () => ({ extraction: extraction({ redFlags: ['chest_pain'] }), model: 'm1' })) });
    expect(await run(checkIn({ text: 'Chipfuva chinorwadza' }), d)).toEqual({ kind: 'red_flag', flags: ['chest_pain'] });
    expect(d.plan).not.toHaveBeenCalled();
  });

  it('sends only redacted text and validates the model plan', async () => {
    const d = deps();
    const out = await run(checkIn({ text: 'tired, call 0771234567', minutes: 10 }), d);
    expect(d.extract).toHaveBeenCalledWith('tired, call [number]', 'en');
    expect(out).toMatchObject({ kind: 'plan', source: 'model', model: 'm2', fallback: false });
    if (out.kind !== 'plan') throw new Error();
    expect(out.result.plan.items).toEqual([{ exerciseId: 'shoulder_abduction', sets: 2, reps: 8 }]);
    expect(out.result.plan.why).toBe('Gentle today.');
    expect(d.plan.mock.calls[0][0].minutes_available).toBe(10);
  });

  it('plans without extraction when nothing is typed', async () => {
    const d = deps();
    const out = await run(checkIn({ energy: 'low' }), d);
    expect(d.extract).not.toHaveBeenCalled();
    expect(d.plan.mock.calls[0][0].extraction.energy).toBe('low');
    expect(out).toMatchObject({ kind: 'plan', source: 'model' });
  });

  it('uses the rules when the AI coach is off, without calling the model', async () => {
    const d = deps();
    const out = await run(checkIn({ text: 'tired' }), d, false);
    expect(out).toMatchObject({ kind: 'plan', source: 'rules', fallback: false });
    expect(d.extract).not.toHaveBeenCalled();
  });

  it('falls back to the rules when the model fails or answers nonsense', async () => {
    const failing = deps({ extract: vi.fn(async () => Promise.reject(new Error('503'))) });
    expect(await run(checkIn({ text: 'tired' }), failing)).toMatchObject({ kind: 'plan', source: 'rules', fallback: true });
    const nonsense = deps({ plan: vi.fn(async () => ({ plan: 'hello', model: 'm2' })) });
    expect(await run(checkIn(), nonsense)).toMatchObject({ kind: 'plan', source: 'rules', fallback: true });
    const outside = deps({ plan: vi.fn(async () => ({ plan: { items: [{ exerciseId: 'jump_landing', sets: 1, reps: 5 }], technique: 'goal_setting', why: '' }, model: 'm2' })) });
    const out = await run(checkIn(), outside);
    expect(out).toMatchObject({ kind: 'plan', source: 'rules', fallback: true });
  });

  it('keeps the safer values when merging the model reading with the taps', () => {
    const merged = mergeExtraction(
      { ...EMPTY_EXTRACTION, painLevel: 3, minutesAvailable: 10, energy: 'ok' },
      { ...EMPTY_EXTRACTION, painLevel: 6, minutesAvailable: 30, energy: 'low', bodyAreas: ['knee'], barriers: ['time'] },
    );
    expect(merged).toMatchObject({ painLevel: 6, minutesAvailable: 10, energy: 'ok', bodyAreas: ['knee'], barriers: ['time'] });
  });
});


describe('CAIMEX call details and the second red-flag opinion (SPEC §17.14)', () => {
  const meta = (model: string, cost: number | null) => ({ provider: 'caimex', model, task: 'fast', cost_usd: cost, prompt: { id: 'x', version: 'v1' } });

  it('carries each call\'s provider, model and cost into the outcome for "Why am I seeing this?"', async () => {
    const d = deps({
      extract: vi.fn(async () => ({
        extraction: extraction(),
        model: 'deepseek-v4-flash',
        meta: meta('deepseek-v4-flash', 0.0004),
        second_opinion: { ok: true, model: 'qwen3.5-122b', provider: 'caimex', flags: [], added: [], cost_usd: 0.0009 },
      })),
      plan: vi.fn(async () => ({
        plan: { items: [{ exerciseId: 'shoulder_abduction', sets: 2, reps: 8 }], technique: 'graded_tasks', why: 'Gentle today.' },
        model: 'qwen3.5-122b',
        meta: meta('qwen3.5-122b', 0.0021),
      })),
    });
    const o = await run(checkIn({ text: 'tired today, 15 minutes' }), d);
    if (o.kind !== 'plan') throw new Error('expected a plan');
    expect(metaLine(o.ai?.read)).toBe('CAIMEX · deepseek-v4-flash · $0.0004');
    expect(metaLine(o.ai?.plan)).toBe('CAIMEX · qwen3.5-122b · $0.0021');
    expect(o.ai?.second?.model).toBe('qwen3.5-122b');
  });

  it('a red flag only the second model found stops the plan, and no plan is asked for', async () => {
    const d = deps({
      extract: vi.fn(async () => ({ extraction: extraction({ redFlags: ['fall'] }), model: 'm1', second_opinion: { ok: true, flags: ['fall'], added: ['fall'] } })),
    });
    expect(await run(checkIn({ text: 'Ndawira pasi mangwanani' }), d)).toEqual({ kind: 'red_flag', flags: ['fall'] });
    expect(d.plan).not.toHaveBeenCalled();
  });

  it('formats the call line, leaving out what is not known', () => {
    expect(metaLine({ provider: 'caimex', model: 'qwen3.5-122b', cost_usd: 0.0012 })).toBe('CAIMEX · qwen3.5-122b · $0.0012');
    expect(metaLine({ provider: 'caimex', model: 'qwen3.5-122b', cost_usd: null })).toBe('CAIMEX · qwen3.5-122b');
    expect(metaLine({ provider: 'gemini', model: 'g', cost_usd: 0.25 })).toBe('Gemini · g · $0.250');
    expect(metaLine(null)).toBe('');
  });
});
