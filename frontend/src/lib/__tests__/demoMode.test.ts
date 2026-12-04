import { describe, expect, it } from 'vitest';
import { DEMO_DEFAULT_PATIENT, readDemo } from '../demoMode';

const none = { demo: null, patient: null };

describe('demo mode', () => {
  it('is on with ?demo=1, using the default sample patient or the one asked for', () => {
    expect(readDemo('?demo=1', none)).toEqual({ on: true, patientId: DEMO_DEFAULT_PATIENT });
    expect(readDemo('?demo=1&patient=liam', none)).toEqual({ on: true, patientId: 'liam' });
  });

  it('is off by default and with ?demo=0, even if it was on before', () => {
    expect(readDemo('', none).on).toBe(false);
    expect(readDemo('?demo=0', { demo: '1', patient: 'liam' }).on).toBe(false);
  });

  it('stays on while the tab remembers it, so moving between pages keeps it', () => {
    expect(readDemo('', { demo: '1', patient: 'liam' })).toEqual({ on: true, patientId: 'liam' });
  });

  it('ignores a patient id that is not a plain id', () => {
    expect(readDemo('?demo=1&patient=../../x', none).patientId).toBe(DEMO_DEFAULT_PATIENT);
    expect(readDemo('?demo=1&patient=<script>', none).patientId).toBe(DEMO_DEFAULT_PATIENT);
  });
});
