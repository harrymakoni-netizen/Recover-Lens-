import { describe, expect, it } from 'vitest';
import { getLiveExercise } from '../../exercises';
import { cuesForEvents, type CueContext } from '../cues';

const ctx = (id: string, extra: Partial<CueContext> = {}): CueContext => ({
  config: getLiveExercise(id),
  mode: 'self',
  lang: 'en',
  targetReps: 10,
  sets: 3,
  ...extra,
});

const rep = (n: number) => ({
  type: 'rep' as const, repNumber: n, totalReps: n, set: 1, correct: true, quality: 90, faults: [],
  topAngle: 92, maxProgress: 1, durationS: 2, holdS: 0, raiseS: 0,
});

describe('cue mapping (SPEC §6.2)', () => {
  it('announces every rep', () => {
    expect(cuesForEvents([rep(3)], ctx('shoulder_abduction'))[0]).toMatchObject({ text: 'Rep 3 of 10.', priority: 1 });
  });

  it('says "Set complete" on the last rep and merges it with the rest cue', () => {
    const cues = cuesForEvents([rep(10), { type: 'setComplete', set: 1, sets: 3 }], ctx('shoulder_abduction'));
    expect(cues).toHaveLength(1);
    expect(cues[0].text).toBe('Rep 10. Set complete. Set 1 of 3 complete. Take a short rest, then continue.');
  });

  it('ends with session complete after the last set', () => {
    const cues = cuesForEvents(
      [rep(10), { type: 'setComplete', set: 3, sets: 3 }, { type: 'sessionComplete' }],
      ctx('shoulder_abduction'),
    );
    expect(cues[0].text).toBe('Rep 10. Set complete. Session complete. Well done.');
  });

  it('merges the pacing cue into the rep announcement so it is never cut off', () => {
    const cues = cuesForEvents([rep(7), { type: 'tiring' }], ctx('shoulder_abduction'));
    expect(cues).toHaveLength(1);
    expect(cues[0].text).toBe("Rep 7 of 10. You're slowing down. Take your time, and rest if you need to.");
    expect(cues[0].pill).toBe('Slowing down: take your time');
    const cg = cuesForEvents([rep(7), { type: 'tiring' }], ctx('shoulder_abduction', { mode: 'caregiver' }));
    expect(cg[0].text).toContain("They're slowing down.");
  });

  it('speaks the exercise-specific fault cue at priority 2', () => {
    expect(cuesForEvents([{ type: 'fault', id: 'torso_lean' }], ctx('shoulder_abduction'))[0]).toMatchObject({
      text: 'Keep your torso upright.',
      priority: 2,
    });
    expect(cuesForEvents([{ type: 'fault', id: 'torso_lean' }], ctx('mini_squat'))[0].text).toBe('Keep your chest up.');
    expect(cuesForEvents([{ type: 'turnedBackEarly' }], ctx('shoulder_abduction'))[0].text).toBe('Try to reach shoulder height.');
  });

  it('addresses the helper in caregiver mode', () => {
    const c = ctx('shoulder_abduction', { mode: 'caregiver' });
    expect(cuesForEvents([rep(3)], c)[0].text).toBe("That's a rep. 3 of 10.");
    expect(cuesForEvents([{ type: 'fault', id: 'torso_lean' }], c)[0].text).toBe('Ask them to keep their back straight.');
  });

  it('gives a short pill text for long intros', () => {
    const [cue] = cuesForEvents([{ type: 'start' }], ctx('shoulder_abduction'));
    expect(cue.text.length).toBeGreaterThan(40);
    expect(cue.pill.length).toBeLessThanOrEqual(40);
  });

  it('calibration asks to step back', () => {
    expect(cuesForEvents([{ type: 'calibration', issue: 'step_back' }], ctx('shoulder_abduction'))[0].text).toBe(
      'Step back until your whole body is visible.',
    );
  });
});

describe('single-arm abduction', () => {
  it('uses single-arm wording when one side is chosen', () => {
    const c = ctx('shoulder_abduction', { side: 'left' });
    expect(cuesForEvents([{ type: 'start' }], c)[0].text).toBe(
      'Stand tall, arms by your sides. Raise your left arm out to the side, up to shoulder height.',
    );
    expect(cuesForEvents([{ type: 'fault', id: 'elbow_bend' }], c)[0].text).toBe('Keep your elbow straight.');
  });
});

describe('cue ids follow the wording shown (SPEC §6.3)', () => {
  const calibration = [{ type: 'calibration', issue: 'move_closer' }] as never;

  it('uses the caregiver id when the caregiver wording exists in the language', () => {
    const [self] = cuesForEvents(calibration, ctx('shoulder_abduction', { lang: 'sn', mode: 'self' }));
    const [carer] = cuesForEvents(calibration, ctx('shoulder_abduction', { lang: 'sn', mode: 'caregiver' }));
    expect(self.key).toBe('cal_move_closer');
    expect(carer.key).toBe('cg.cal_move_closer');
    expect(carer.text).not.toBe(self.text);
  });

  it('a self-mode cue keeps the plain id in every language', () => {
    for (const lang of ['en', 'sn', 'nd'] as const) {
      const [c] = cuesForEvents(calibration, ctx('shoulder_abduction', { lang, mode: 'self' }));
      expect(c.key).toBe('cal_move_closer');
    }
  });
});
