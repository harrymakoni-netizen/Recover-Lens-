// Demo mode (SPEC §17.14): ?demo=1 opens a sample patient so the whole flow (check-in, plan, session,
// physio view) can be shown in about three minutes. The patient and the history are the app's sample
// data and are labelled as such on screen. ?demo=0 leaves demo mode. Pure functions, easy to test.

export const DEMO_DEFAULT_PATIENT = 'tendai';
const KEY = 'rl.demo';

export interface DemoState {
  on: boolean;
  patientId: string;
}

/** Read the demo state from a query string and the value kept for this browser tab. */
export function readDemo(search: string, kept: { demo: string | null; patient: string | null }): DemoState {
  const q = new URLSearchParams(search);
  const flag = q.get('demo');
  const on = flag === '1' ? true : flag === '0' ? false : kept.demo === '1';
  const asked = q.get('patient');
  const patientId = asked && /^[a-z0-9_-]{1,40}$/i.test(asked) ? asked : (kept.patient ?? DEMO_DEFAULT_PATIENT);
  return { on, patientId };
}

function session(): Storage | null {
  try {
    return window.sessionStorage;
  } catch {
    return null;
  }
}

/** Current demo state for this tab (remembered in sessionStorage so navigation keeps it). */
export function currentDemo(): DemoState {
  const s = session();
  const kept = { demo: s?.getItem(KEY) ?? null, patient: s?.getItem(`${KEY}.patient`) ?? null };
  const state = readDemo(typeof window === 'undefined' ? '' : window.location.search, kept);
  try {
    if (state.on) {
      s?.setItem(KEY, '1');
      s?.setItem(`${KEY}.patient`, state.patientId);
    } else {
      s?.removeItem(KEY);
      s?.removeItem(`${KEY}.patient`);
    }
  } catch {
    // demo mode still works for this page load
  }
  return state;
}
