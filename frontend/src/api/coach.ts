// Adaptive coach API (SPEC §17). Answers are proposals: coach/flow.ts validates them.
import type { CoachDeps, CoachLanguage, MessageRequest, PlanRequest } from '../coach';
import { api } from './client';

// The server tries models within COACH_TIMEOUT_S (SPEC §17.4), which a slower CAIMEX model can need
// 10-20 s for; allow for the network on top. The rules-only plan still follows when this runs out.
const COACH_TIMEOUT_MS = 28_000; // TUNE: match the server's COACH_TIMEOUT_S plus network

export function coachDeps(patientId?: string): CoachDeps {
  return {
    extract: (text: string, language: CoachLanguage) =>
      api('/coach/extract', { method: 'POST', body: JSON.stringify({ text, language, patient_id: patientId }) }, COACH_TIMEOUT_MS),
    plan: (body: PlanRequest) =>
      api(
        '/coach/plan',
        {
          method: 'POST',
          body: JSON.stringify({
            ...body,
            patient_id: patientId,
            // The API takes holdSeconds only for hold exercises.
            library: body.library.map(({ holdSeconds, ...rest }) => (holdSeconds ? { ...rest, holdSeconds } : rest)),
          }),
        },
        COACH_TIMEOUT_MS,
      ),
  };
}

export function sendComebackMessage(patientId?: string) {
  return (body: MessageRequest) =>
    api<{ message: unknown; model: string }>('/coach/message', { method: 'POST', body: JSON.stringify({ ...body, patient_id: patientId }) }, COACH_TIMEOUT_MS);
}
