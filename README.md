# RecoverLens

> **This is the Econet E-Novate Hackathon 2026 version** (branch `econet-hackathon`). The version submitted to the Hack2skill Future Health Challenge is preserved unchanged on branch `claude/hello-u4df3i` (commit `6af29fb`, live at <https://recover-lens.vercel.app>). Changes for Econet, including moving the AI coach onto CAIMEX, are made only on this branch and deployed to a separate Vercel project (`recover-lens-econet`) with its own data.

AI rehab mirror in the browser. A phone camera, MediaPipe pose tracking and voice coaching guide patients through rehab exercises. Clinicians and coaches see the results. Built by The Forge (Harry James Makoni and Fabilous Lashidi, NUST, Zimbabwe) for TENT Gig 2026, the Fifth ATU Africa Innovation Challenge and the Hack2skill Future Health Digital Innovation Challenge.

The full specification is in [`docs/SPEC.md`](docs/SPEC.md). Rules for working on the code are in [`CLAUDE.md`](CLAUDE.md).

> Demonstration build. Exercise targets are illustrative and not yet clinically validated.

## Hack2skill Future Health Challenge 09

**Entry:** The Forge, product RecoverLens, stage *Prototype*. Challenge 09, *Sustaining Healthy Behaviors*: support that adapts to a person's goals, circumstances, motivation and setbacks over time. Our focus is physical activity and recovery exercise. Live at <https://recover-lens.vercel.app> (no login).

**The idea.** People drop out of home rehab after one missed day, and the physiotherapist rarely sees it happen. RecoverLens keeps the camera coaching on the phone (video never leaves it) and adds a loop around it: a daily plan that fits how the person feels, an early warning before a session is missed, a blame-free comeback after a lapse, and habits that never reset. The AI proposes; plain code decides.

**What was built during the challenge** (details in the SPEC section named in each row):

| Part | What it does | SPEC |
|---|---|---|
| Daily check-in and safety rules | Pain, time and energy become a small session from the prescribed plan. Red flags stop the plan before and after the model call; a validator keeps every plan inside the prescription; "Why am I seeing this?" explains it. Rules-only fallback. | §17.1–17.4 |
| Lapse and comeback | Lapse after 2 days, a one-tap barrier question, a nudge bandit, a smaller session, progress that never resets. | §17.5 |
| Outcome simulation | 300 simulated people, three arms, 12 weeks, every assumption shown and labelled as simulated (`/outcomes`). | §17.6 |
| FHIR export and AI evidence | FHIR R4 bundle per patient; 30 check-ins run through the real model and the validator (`npm run coach:evidence`). | §17.7–17.8 |
| Early warning | Recent sessions against the person's own pattern (tiring, form, pain, shorter sessions, gaps, energy, sleep, water); a lighter day with every reason and its numbers; the physio sees the same signs. | §17.9 |
| Daily habits | Sleep, water, food, a walk. Kept on the phone; shared per habit; deletable. | §17.10 |
| 17 live exercises (24 in all, with the 7 guided timers) | Wall and knee push-ups, 30-second chair stand (practice and CDC STEADI modes), Otago strength set, scaption. | §17.11 |
| Live reach training | Seated reach to a personal on-screen target, camera setup check, tracking coverage and review flags, clinician targets. | §17.12 |
| Wall sit, step-down, knee-to-wall | Time in a knee-angle band, timed descent with heel lowering, shin tilt in degrees. | §17.13 |
| Portals and languages | Patient, caregiver, sports, clinician and coach portals; English, chiShona and isiNdebele voice and text; offline use; WCAG 2.2 AA checks. | §6–§10 |

**Submission materials**

- Deck: [`docs/hack2skill/RecoverLens-Future-Health-submission.pptx`](docs/hack2skill/RecoverLens-Future-Health-submission.pptx) (PDF alongside) and the architecture diagram in the same folder.
- Research behind the newer exercises: [`reports/Live tracked rehab exercises.md`](reports/Live%20tracked%20rehab%20exercises.md), with the notes in `research_notes/`.
- Earlier planning: `docs/atu/` (ATU proposal and the Hack2skill upgrade plan).

**What is and is not evidence.** Be careful with these when quoting the project:

- The 69% against 39% week-12 figure is from the **simulation**, which shows how the loop behaves under stated assumptions. It is not a result with real people. There is **no study with real patients yet**; the 12-week pilot in the deck is designed to measure it.
- The newer exercises (everything in §17.11–17.13) have been tested on simulated bodies and one recording, not on patients. Their limits are starting values marked `// TUNE:`.
- Published agreement of 0.81 to 0.995 for automated chair-stand, TUG and balance scoring comes from a study of a LiDAR-enabled iPad (PLOS Digital Health, 2026), not a phone camera. RecoverLens has to report its own agreement with a human count.
- Seated reach is a prototype for local validation, not a validated measure. The wall sit does not measure contact with the wall.
- The chiShona and isiNdebele text was written with AI assistance and still needs a native speaker's review.
- The demo has no sign-in and uses invented people; role-based sign-in comes before any real patient data.

**Check it yourself**

```sh
cd frontend && npm test && npm run build     # 237 tests, typecheck and build
cd backend && pytest                         # 40 API tests
cd frontend && npm run coach:evidence        # needs CAIMEX_API_KEY; the saved run is shown on /outcomes
```

Try the tour in the deck: view as Liam Ncube for the early-warning card and habits, as Tendai Sibanda for the comeback, and open the Clinician Portal for the AI switch, AI log, early warning and FHIR export. "Reset demo data" is at the bottom of the Clinician Portal.

## Quick start

Requirements: Node 20+ and Python 3.11+.

```sh
# Backend (http://localhost:8000). Creates and seeds recoverlens.db on first start.
cd backend
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000

# Frontend (http://localhost:5173). /api is proxied to :8000.
cd frontend
npm install          # also copies the MediaPipe WASM into public/mediapipe
npm run dev
```

Open http://localhost:5173 on a laptop. On a phone, the camera only works over **HTTPS**, so use the deployed URL or an HTTPS tunnel.

Useful URLs:
- `/mirror/shoulder_abduction?reps=5`: short demo set (SPEC §15)
- add `&debug=1` for the debug panel: FPS, raw and smoothed angle, state, and a **Record landmarks** button
- `/mirror/shoulder_abduction?mode=caregiver`: caregiver mode
- `POST /api/seed`: reset the demo data (the "Reset demo data" button at the bottom of the Clinician Portal)
- `GET /api/cron/reseed`: the nightly reset (Vercel scheduled job, 22:00 UTC = midnight in Harare)

## Tests

```sh
cd frontend && npm test     # 237 Vitest tests
cd backend && pytest        # 40 API tests (TEST_DATABASE_URL=postgresql://… runs them on Postgres)
```

The frontend tests cover every rep-counter case in SPEC §12.2, including holding 3 s at the top. They also cover form rules, scoring, geometry, the voice queue, cue mapping, sports screening analysis, and translations: every screen string and voice cue must exist in Shona and Ndebele with the same placeholders. End-to-end engine tests run on a synthetic body: calibration "step back", 10/10 reps with pauses, amber within 0.5 s of leaning, squats, single-leg balance, single-arm abduction, visibility flicker, and counting at 4 fps.

### Recorded-landmarks fixtures

`frontend/src/pose/__tests__/replay.test.ts` replays every `fixtures/*_<N>reps.json` file through the full engine and requires exactly N reps (files named `*leaning*` must also flag the lean on every rep). Bundled now:

- `synthetic_…`: made by the test simulator.
- `realperson_…` and `realperson-leaning_…`: real MediaPipe output on the reference photos of a real person (`docs/reference`), stitched into a video. Real landmarks, but the movement between poses is instant.

Neither is a real person moving. Add real recordings (next section) before the final.

## Testing the computer vision on real people

Three ways, all running the same counting engine as the app:

1. **In the app, from a video file:** open `/mirror/<exercise>?source=file&reps=5&debug=1` and pick a clip. The live pipeline (skeleton, HUD, voice, counting) runs on it, with no countdown. Also a demo backup if the venue camera or lighting fails.
2. **In the app, live:** add `&debug=1`, tap **Record landmarks**, do the set, then tap **Stop & download**.
3. **From any phone video, offline:**
   ```sh
   pip install mediapipe opencv-python-headless
   python tools/extract_landmarks.py clip.mp4 --exercise mini_squat --reps 5
   cd frontend && npm run eval -- ../recorded_mini_squat_5reps.json
   ```
   `npm run eval` prints every rep (time, top angle, quality, form faults), calibration problems and pauses.

Save good recordings as `frontend/src/pose/__tests__/fixtures/recorded_<exercise>_<N>reps.json` so they become regression tests.

**What to record** (phone on a stand at waist height, 2–3 m away, whole body in frame, about 5 s standing still first):

| Clip | Exercise id | What to do |
|---|---|---|
| 1 | `shoulder_abduction` | 10 reps, pause at the top on some |
| 2 | `shoulder_abduction` | 5 reps leaning sideways (should be flagged) |
| 3 | `shoulder_abduction` | 5 reps with one arm only (run with `--side left`/`right`) |
| 4 | `mini_squat` | 10 small squats |
| 5 | `squat_screen` | 5 deep squats, knees caving in on 3 of them |
| 6 | `sit_to_stand` | 5 reps, side-on to the camera |
| 7 | `single_leg_balance` | 30 s on each leg |

Record each with 2–3 different people, in normal and dim light, and in fitted and baggy clothes if you can.

## The AI coach

All of this runs on the phone, offline, from the same pose data; video never leaves the device.

- **Fatigue signs from the patient's own reps** (`frontend/src/pose/fatigue.ts`). The first third of a session's reps is compared with the last third: reps slowing (≥ 15 %), less of the target range (≥ 8 %) and a lower form score (≥ 8 points). None, one or two-plus signs read as *none*, *slight* or *clear*. Shown on the summary card, stored with the session, and shown to the clinician. Thresholds are `// TUNE:`.
- **Adaptive voice coaching.** Within a set, if the latest 3 reps are clearly slower (≥ 25 %) or shorter (≥ 10 %) than the set's first 3, the coach says once per set: "You're slowing down. Take your time, and rest if you need to." It is merged into the rep announcement so it is never cut off, and it never stops the exercise (CLAUDE.md rule 2).
- **Personal baseline** (`frontend/src/lib/baseline.ts`). The summary compares the session with the average of the same person's last 3 sessions of that exercise: movement score, good-form share and range (a deeper squat counts as more range).
- **Coach insights** (`frontend/src/lib/insights.ts`), on Home and Patient Detail: movement score and range trends, a **projection** of how many sessions until the clinician's target angle at the current rate (or that it has been reached), exercise days in the last week, repeated tiring, a form fault fading or coming back, and pain after exercise. Observations only, never a diagnosis (CLAUDE.md rule 9).
- **Joint load** (`frontend/src/pose/effort.ts`): the turning force (N·m) gravity puts on the elbow or shoulder from the limb and anything held, from Winter's body-segment tables for an average adult (70 kg, 1.70 m). Shown on the summary for shoulder abduction, shoulder flexion and the new **elbow curl**, whose check-in asks what is held (nothing, a 500 ml bottle, 1 kg, 2 kg). A static estimate, labelled as one. Checked against OpenSim's elbow torque on a public 8-person curl dataset: the same physics form reached R² 0.85 (leave-one-subject-out) on lab-measured angles.

The backend stores the fatigue fields (`fatigue_level`, `fatigue_slower_pct`, `fatigue_shorter_pct`, `fatigue_form_points`). A database created by an older version gains the new columns automatically on start-up (`add_missing_columns` in `backend/app/db.py`).

## Adaptive coach

The Hack2skill upgrade (SPEC §17) turns RecoverLens into an adaptive recovery-adherence loop. The model (CAIMEx) personalises; plain code decides what a patient may do.

- **Today's check-in** on Home: consent, free text with a live view of what is sent, minutes, energy, pain and a red-flag question. Red flags are checked before and after the model, and the model can add one but never clear one. The plan only uses the patient's prescribed exercises and passes the validator; "Why am I seeing this?" lists who planned it and every change made.
- **Comeback after a lapse** (2 days without a session): a blame-free welcome-back message chosen by a nudge bandit, progress that never resets, "What got in the way?", a session adapted to the answer and a reminder time with a WhatsApp link.
- **Early warning before a lapse:** signs of tiring sooner, slipping form, rising pain, shorter sessions, growing gaps, low energy, short sleep or little water, each compared with the patient's own usual pattern. Home suggests a lighter session and shows every reason with its numbers ("movement score 76 lately, usually 82"); the patient can keep their usual programme. The physio sees the same reasons. Try it as Liam.
- **Daily habits:** sleep, water, fruit and vegetables and a walk, with the patient's own goals. Progress never resets, and a run rests for a day instead of breaking. Habits stay on the phone unless the patient switches on sharing for one, and "Delete my habit data" removes them everywhere.
- **More exercises, live tracked:** wall and knee push-ups, the 30-second chair stand (a timed strength and falls-risk test), the Otago strength set (seated knee extension, standing knee curl, heel raise) and scaption. Chosen from research on proven camera tracking (`reports/Live tracked rehab exercises.md`); each needs only a wall or a chair.
- **Live reach training:** seated reach-to-target with a movement target drawn on the video (set from the patient's own practice reach, or by the clinician), a camera setup check that rings the joints the exercise needs and says what to move, a tracking-coverage figure so a low count can be told apart from poor capture, and the 30-second chair stand with a practice mode and a CDC STEADI test mode (arm use is recorded for review, never an automatic zero). A prototype for local validation, not a validated measure (SPEC §17.12).
- **Wall sit, lateral step-down, knee-to-wall:** time held inside a clinician-set knee-angle band, control on the way down (timed) with how far the free heel lowers, and forward shin tilt in degrees with the heel down. Thresholds are starting values to tune on real patients (SPEC §17.13).
- **Physiotherapist control:** an AI coach switch per patient and the AI coach log (every model call, redacted) on Patient Detail.
- **Outcome simulation** (`/outcomes`): 300 simulated people, three arms, 12 weeks, results at weeks 4, 8 and 12, every assumption shown, clearly labelled as simulated, and a list of where RecoverLens does not come out ahead.
- **Safety check with the real AI** (`npm run coach:evidence`): 30 written test check-ins through the model and the validator, shown on the same page.
- **FHIR R4 export** beside the CSV on Patient Detail.
- Everything works without the model: the rules-only plan and translated templates take over.

To use the model, set `CAIMEX_API_KEY` on the backend (on Vercel: Project Settings, Environment Variables; never commit it). Optional: `COACH_MODELS_FAST`, `COACH_MODELS_PLAN`, `COACH_MODELS_SAFETY` (exact CAIMEx ids from `GET https://api.caimex.ai/v1/models?kind=chat`), `COACH_SECOND_OPINION=0`, `COACH_BUDGET_CHECK=0`. `GEMINI_API_KEY` is only a fallback when there is no CAIMEx key. All variables are in SPEC §17.4. Without a key the app uses the rules-only plan. Try it with `npm run coach:check -- http://localhost:8000` against a running backend.

**Econet E-Novate (branch `caimex-enovate`, SPEC §17.14):** per-task CAIMEx models, a budget check before each call, the cost of each call shown in "Why am I seeing this?" and the physio log, a second red-flag opinion from a different model (a flag can be added, never cleared), prompt versions, a read-only **AI Lab** page (`/ai-lab`) and a **demo mode** (`/?demo=1`: sample patient, three-minute tour, labelled as sample data).

**AI Lab evaluation** (needs a CAIMEX key; the page is empty until it has been run):

```sh
cd backend
CAIMEX_API_KEY=... python -m scripts.ai_lab --models deepseek-v4-flash,qwen-qwen3.5-122b-a10b-gptq-int4 --out ../frontend/src/sim/aiLab.json
cd ../frontend && npm run build        # the page reads the file at build time
```

## For clinicians and patients

- **Share** a session summary (WhatsApp or clipboard) from the summary card, for patients and caregivers, including fatigue signs and joint load.
- **Download data (CSV)** and **Print or save as PDF** on Patient Detail: the print view is a clean report with the logo, insights, alerts, trends and the session table.
- **Privacy** page (`/privacy`, linked from the sidebar and the disclaimer line) in all three languages.
- **Display and reading** is a floating button, bottom right on every page.
- **Demo reset protection:** set `SEED_KEY` and `POST /api/seed` then needs an `X-Seed-Key` header with that value.

## Brand

The logo lives in `frontend/public/brand/`: the mark for light and dark backgrounds, app icons (192, 512, maskable), the Apple touch icon and a link-preview image. The wordmark is set in Outfit, which is now self-hosted (`@fontsource/outfit`), so the app makes no third-party requests and the font works offline.

## Accessibility (WCAG 2.2 AA)

Built for people with low vision as well as everyone else:

- **Display and reading** (eye button in the header): normal, large or extra-large text, and high contrast. High contrast switches on by itself when the device asks for more contrast. Saved per device (`frontend/src/lib/display.ts`).
- Text and controls meet AA contrast (4.5:1 for text, 3:1 for control borders and focus outlines). The voice coach speaks every instruction, so the camera screens can be followed without reading them.
- Keyboard and screen readers: a skip link, page titles, focus moved to the new page after navigating, dialogs that keep focus inside and return it, labelled landmarks, charts described in words, and live status messages.
- WCAG 2.2 additions: focused controls are never hidden under the sticky header or tab bar (2.4.11), and every tap target is at least 24 × 24 px (2.5.8).
- Checked with axe-core on every screen, at phone and desktop widths, at 320 px with extra-large text, and in high contrast. Automated checks catch only part of WCAG, so a test with a screen-reader user and a low-vision user is still on the list below.

## Layout

```
docs/                 SPEC.md, exercise_library.json, reference images, hack2skill/ (deck), atu/
reports/              research report behind the newer exercises (notes in research_notes/)
frontend/src/pose/    pure TypeScript pose engine (no React): geometry, smoothing, calibration,
                      repCounter, holdTimer, formRules, scoring, fatigue, screening, sessionEngine
frontend/src/lib/     baseline (vs your usual), insights (coach insights), display settings, records
frontend/src/coach/  adaptive coach, pure TypeScript: validator, red flags, lapse, comeback, drift (early
                      warning), habits
frontend/src/exercises/  one ExerciseConfig per exercise (strength.ts holds the newer ones)
frontend/src/voice/   voiceEngine (priorities and cooldowns), phrases (en/sn/nd), cue mapping
frontend/src/hooks/   useCamera, usePoseLandmarker, useSession, useApi
frontend/src/api/     fetch client (5 s timeout), IndexedDB offline queue, sync status
frontend/public/models/pose_landmarker_lite.task   self-hosted model
frontend/scripts/eval-recording.ts   replay a recording and print what the engine saw (npm run eval)
tools/extract_landmarks.py           phone video → landmark recording, using the app's pose model
backend/app/          FastAPI + SQLModel (SQLite), alerts.py (recovery intelligence), seed.py
```

## Deploy to Vercel

The repo deploys as **one Vercel project**: the React app is served as static files and the FastAPI backend runs as a Python function at `/api` (`vercel.json`, `api/index.py`). The frontend calls `/api` on the same domain, so no API URL or CORS setup is needed.

1. Go to https://vercel.com/new and import the `Recover-Lens-` GitHub repository. Leave the framework preset as **Other** and the root directory as the repo root; `vercel.json` sets the build.
2. Click **Deploy**. The app works immediately with seeded demo data.
3. **Add a database before demoing across devices.** Without one, the API stores data in `/tmp` on each serverless instance, so a session saved on a phone may not show on the laptop. In the project, open **Storage → Create Database → Neon (Postgres)** and connect it to the project. This sets `DATABASE_URL`/`POSTGRES_URL`; then **redeploy**. The tables are created and seeded on first request.
4. Open the HTTPS URL on a phone: the camera needs HTTPS, which Vercel provides.

To reset the demo data: `curl -X POST https://<your-app>.vercel.app/api/seed` (set `ENABLE_SEED_ENDPOINT=false` to disable this).

Other hosts: the frontend also works on Netlify (`public/_redirects`, with `VITE_API_URL` pointing at the API) and the backend on Render (`render.yaml`).

## Where this build differs from the spec

- **Front-view knee angles are 3D.** From the front, a squat bends the knee towards the camera, so the flat 2D hip–knee–ankle angle barely changes. Mini squat, the squat screen and single-leg squat use MediaPipe world landmarks. Shoulder and side-view angles stay 2D in pixel space (§5.2).
- **Smoothing is time-based.** The §5.3/§5.6 alphas apply at 30 fps and are rescaled for slower frame rates. Without this, a slow phone lagged behind the body and missed reps.
- **Compact HUD also on short screens.** The merged bottom bar is used under 640 px wide *or* under 520 px tall (landscape phones), so the panels never cover the torso.
- **Countdown shows in the instruction pill**, not over the body.
- **Side-view exercises track whichever side faces the camera** (`side: 'auto'`).
- **Guided timer mode** covers shoulder rotations, pendulum, quad set, straight leg raise, heel slide and step-up.
- **Range-of-motion alerts know direction:** a deeper squat (smaller angle) is progress, not a drop.
- **Squat depth is measured from each person's own standing angle.** Real 3D knee angles read about 157–164° on a straight leg, not 180°, so a fixed 170°→135° range never let a rep finish. The resting angle is captured at the end of the countdown (`relativeRange`).
- **Thresholds retuned on real MediaPipe output** (reference photos of a real person): abduction counts at 80° (arms held level read 83° and 98°), symmetry warns below 78% (level arms read 84%), elbow warns below 145°.
- **Counting continues down to 40% landmark visibility** once a set has started; calibration still needs 60%.
- **Abduction can be done with one arm** (arm choice in the check-in, or `?side=left|right`), as most shoulder rehab is.
- **Every screen and voice cue is in English, chiShona and isiNdebele**, where SPEC §6.2 asked for a proof of concept. Screenings and alerts are stored in English and translated when shown (`frontend/src/i18n/records.ts`).

## Still to do before the final

- Record the clips in "Testing the computer vision on real people" and tune the `// TUNE:` thresholds on 3–5 people. Squats are the least proven: their thresholds have not yet been checked on a real person squatting. The same goes for every exercise in SPEC §17.11–17.13 (push-ups, chair stand, heel raise, seated reach, wall sit, step-down, knee-to-wall), and for the agreement between the app's rep counts and a human reviewer's.
- Test with a screen-reader user (TalkBack on Android) and a low-vision user, and have native speakers check the new accessibility wording too.
- Have native speakers check the Shona and Ndebele text (`frontend/src/voice/phrases.ts`, `frontend/src/i18n/sn.json`, `nd.json`).
- Test on iPhone Safari and Android Chrome over HTTPS (camera, speech unlock, GPU→CPU fallback).

### AI Lab on the live app

`cd frontend && npx tsx scripts/ailab-live.ts https://recoverlens-econet.vercel.app` runs the 38 written check-ins through the deployed app (models, plain-code rules, validator) and writes `frontend/src/sim/aiLabLive.json`, which `/ai-lab` shows. SPEC §17.15.

