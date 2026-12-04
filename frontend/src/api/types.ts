// Shapes returned by the FastAPI backend (SPEC §9).
import type { FatigueLevel } from '../pose/fatigue';

export interface Program {
  id: string;
  patient_id: string;
  exercise_id: string;
  sets: number;
  reps: number;
  target_angle: number | null;
  active: boolean;
}

export interface Patient {
  id: string;
  name: string;
  initials: string;
  contact: string;
  condition: string;
  clinician_id: string;
  clinician_name: string | null;
  created_at: string;
  latest_score: number | null;
  adherence: number;
  unresolved_alerts: number;
  last_session_at: string | null;
  session_count: number;
  programs: Program[];
  /** False when the physiotherapist has switched the AI coach off (SPEC §17.3). */
  coach_ai_allowed?: boolean;
}

/** One entry of the coach audit log (SPEC §17.3). */
export interface CoachEvent {
  id: string;
  kind: 'extract' | 'redflag_check' | 'plan' | 'message';
  created_at: string;
  model: string | null;
  provider?: string | null;
  prompt?: { id: string; version: string } | null;
  /** From CAIMEx's x-caimex-cost-usd header; null when none was sent. */
  cost_usd?: number | null;
  ok: boolean;
  latency_ms: number;
  input: Record<string, unknown> | null;
  output: unknown;
  error: string | null;
}

export type SessionMode = 'self' | 'caregiver';

export interface SessionRecord {
  id: string;
  patient_id: string;
  exercise_id: string;
  mode: SessionMode;
  started_at: string;
  duration_s: number;
  reps: number;
  correct_reps: number;
  avg_top_angle: number | null;
  movement_score: number | null;
  torso_alignment_avg: number | null;
  symmetry_avg: number | null;
  top_fault: string | null;
  pain_before: number | null;
  pain_after: number | null;
  pain_confirmed_by_patient: boolean;
  /** Logged by hand without the camera (caregiver manual log). */
  manual?: boolean;
  /** Fatigue signs measured from the session's own reps (pose/fatigue.ts); null with < 6 reps. */
  fatigue_level?: FatigueLevel | null;
  fatigue_slower_pct?: number | null;
  fatigue_shorter_pct?: number | null;
  fatigue_form_points?: number | null;
  /** Weight held in the hand (kg) and the joint-load estimate (pose/effort.ts), N·m. */
  load_kg?: number | null;
  peak_torque_nm?: number | null;
  /** % of the active time the needed joints were in view; low values explain a low count. */
  tracking_coverage?: number | null;
  /** Step-down: average time to lower, seconds. */
  avg_descent_s?: number | null;
  /** Comma list of reasons a person should look at the result: tracking_gaps, arms_used. */
  review_flags?: string | null;
  arms_used_reps?: number | null;
  reach_target_pct?: number | null;
  reach_peak_pct?: number | null;
  reach_hold_s?: number | null;
  trunk_lean_max_deg?: number | null;
}

export interface PatientDetail extends Patient {
  sessions: SessionRecord[];
}

export interface Alert {
  id: string;
  patient_id: string;
  patient_name: string | null;
  session_id: string | null;
  type: string;
  message: string;
  created_at: string;
  resolved: boolean;
}

export type Sport = 'football' | 'basketball' | 'running' | 'general';

export interface Athlete {
  id: string;
  name: string;
  sport: Sport;
  team: string | null;
}

export type ObservationStatus = 'good' | 'review';

export interface Observation {
  id: string;
  label: string;
  status: ObservationStatus;
  detail: string;
  recommendation: string | null;
}

export interface ScreeningResults {
  observations: Observation[];
  tests: Array<{ id: string; name: string; reps?: number; holdSeconds?: number; score: number | null }>;
}

export interface Screening {
  id: string;
  athlete_id: string;
  athlete_name: string | null;
  sport: Sport;
  created_at: string;
  results_json: ScreeningResults;
  overall: ObservationStatus;
}
