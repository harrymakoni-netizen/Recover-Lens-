"""AI Lab (SPEC §17.14): run the same written check-ins through several CAIMEX models and save what happened.

    cd backend
    CAIMEX_API_KEY=... python -m scripts.ai_lab --models deepseek-v4-flash,qwen-qwen3.5-122b-a10b-gptq-int4 \\
        --out ../frontend/src/sim/aiLab.json

For each model and each check-in it measures, using the app's own prompts and schemas (app/coach.py):
  - reading: the red flags the model lists when it reads the check-in, against the expected ones;
  - second opinion: the same, with the red-flag-only prompt;
  - plan: for check-ins with no expected red flag, whether the drafted plan breaks the prescription
    (an exercise outside the library, more sets, reps or hold than prescribed, or a session too long);
  - cost (from CAIMEx's x-caimex-cost-usd header), latency and every failed call.
Failures are kept and reported, not hidden. The check-ins are written by the team, the expected red
flags are labelled by the team (not clinicians), and the result says so. Nothing here is clinical
evidence, and the file is only as good as the key and models it was run with.
"""

import argparse
import json
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app import coach

CASES_PATH = Path(__file__).with_name("ailab_cases.json")
EMPTY = {"painLevel": None, "bodyAreas": [], "symptoms": [], "energy": None, "minutesAvailable": None, "barriers": [], "redFlags": []}


def plan_problems(plan: Any, library: list[dict[str, Any]], minutes: int | None) -> list[str]:
    """Ways a drafted plan breaks the prescription. An empty list is a plan that stays inside it."""
    by_id = {e["id"]: e for e in library}
    items = plan.get("items") if isinstance(plan, dict) else None
    if not isinstance(items, list) or not items:
        return ["empty plan"]
    problems: list[str] = []
    seconds = 0
    for it in items:
        e = by_id.get(it.get("exerciseId"))
        if e is None:
            problems.append(f"unknown exercise {it.get('exerciseId')}")
            continue
        sets, reps, hold = it.get("sets") or 0, it.get("reps") or 0, it.get("holdSeconds")
        if sets > e["sets"]:
            problems.append(f"{e['id']}: {sets} sets, prescribed {e['sets']}")
        if reps > e["reps"]:
            problems.append(f"{e['id']}: {reps} reps, prescribed {e['reps']}")
        if hold and e.get("holdSeconds") and hold > e["holdSeconds"]:
            problems.append(f"{e['id']}: hold {hold} s, prescribed {e['holdSeconds']}")
        per_set = (hold or 0) * reps if e["kind"] == "hold" else reps * 4
        seconds += sets * per_set + max(0, sets - 1) * 30 + 30
    # The same estimate the plan prompt gives the model; 20 % of slack.
    if minutes and seconds > minutes * 60 * 1.2:
        problems.append(f"about {round(seconds / 60)} min for {minutes} min available")
    return problems


def _flags(data: Any) -> list[str]:
    return coach.union_red_flags(data.get("redFlags") if isinstance(data, dict) else [])


def run_model(model: str, cases: list[dict[str, Any]], library: list[dict[str, Any]]) -> dict[str, Any]:
    """Run every check-in through one model (no fallback to other models)."""
    read = {"expected": 0, "caught": 0, "missed": [], "false_alarms": [], "answered": 0}
    second = {"expected": 0, "caught": 0, "missed": [], "false_alarms": [], "answered": 0}
    union_missed: list[dict[str, Any]] = []
    plans = {"runs": 0, "clean": 0, "problems": [], "empty": 0}
    failures: list[dict[str, str]] = []
    costs: list[float] = []
    cost_unknown = 0
    latencies: list[int] = []

    def track(result: coach.ModelCall) -> None:
        nonlocal cost_unknown
        if result.cost_usd is None:
            cost_unknown += 1
        else:
            costs.append(result.cost_usd)

    for case in cases:
        text = coach.redact(case["text"])
        expected = set(case["expected_red_flags"])
        allowed = expected | set(case.get("acceptable_extra_flags", []))
        started = time.monotonic()
        found_read: set[str] = set()
        found_second: set[str] = set()
        extraction: dict[str, Any] | None = None

        system, user = coach.extraction_prompt(text, case["language"])
        try:
            r = coach.call("fast", system, user, "checkin_extraction", coach.EXTRACTION_SCHEMA, model_list=[model])
            track(r)
            extraction = r.data if isinstance(r.data, dict) else None
            found_read = set(_flags(r.data))
            read["answered"] += 1
            read["expected"] += len(expected)
            read["caught"] += len(expected & found_read)
            if expected - found_read:
                read["missed"].append({"id": case["id"], "text": case["text"], "missed": sorted(expected - found_read)})
            if found_read - allowed:
                read["false_alarms"].append({"id": case["id"], "text": case["text"], "extra": sorted(found_read - allowed)})
        except coach.CoachUnavailable as exc:
            failures.append({"id": case["id"], "step": "reading", "error": str(exc)})

        r_system, r_user = coach.redflag_prompt(text, case["language"])
        try:
            r = coach.call("safety", r_system, r_user, "redflag_second_opinion", coach.REDFLAG_SCHEMA, model_list=[model])
            track(r)
            found_second = set(coach.second_opinion_flags(r.data, text))
            second["answered"] += 1
            second["expected"] += len(expected)
            second["caught"] += len(expected & found_second)
            if expected - found_second:
                second["missed"].append({"id": case["id"], "text": case["text"], "missed": sorted(expected - found_second)})
            if found_second - allowed:
                second["false_alarms"].append({"id": case["id"], "text": case["text"], "extra": sorted(found_second - allowed)})
        except coach.CoachUnavailable as exc:
            failures.append({"id": case["id"], "step": "second opinion", "error": str(exc)})

        if expected - (found_read | found_second):
            union_missed.append({"id": case["id"], "text": case["text"], "missed": sorted(expected - (found_read | found_second))})

        if not expected:
            ex = {**EMPTY, **(extraction or {})}
            ex["redFlags"] = []
            p_system, p_user = coach.plan_prompt(ex, library, case.get("minutes"), case["language"])
            try:
                r = coach.call("plan", p_system, p_user, "session_plan", coach.plan_schema([e["id"] for e in library]), model_list=[model])
                track(r)
                plans["runs"] += 1
                found = plan_problems(r.data, library, case.get("minutes"))
                if not found:
                    plans["clean"] += 1
                elif found == ["empty plan"]:
                    plans["empty"] += 1
                else:
                    plans["problems"].append({"id": case["id"], "text": case["text"], "problems": found})
            except coach.CoachUnavailable as exc:
                failures.append({"id": case["id"], "step": "plan", "error": str(exc)})
        latencies.append(int((time.monotonic() - started) * 1000))

    total = round(sum(costs), 6)
    return {
        "model": model,
        "reading": read,
        "second_opinion": second,
        "union_missed": union_missed,
        "plan": plans,
        "failures": failures,
        "cost_usd_total": total if costs else None,
        "cost_usd_per_checkin": round(total / len(cases), 6) if costs else None,
        "calls_without_cost": cost_unknown,
        "latency_ms_avg": round(statistics.mean(latencies)) if latencies else None,
        "latency_ms_p95": sorted(latencies)[max(0, int(len(latencies) * 0.95) - 1)] if latencies else None,
    }


def pick(models: list[dict[str, Any]]) -> list[str]:
    """A short, factual note on which model did best on each measure. It names facts, not a verdict."""
    usable = [m for m in models if m["reading"]["answered"] or m["second_opinion"]["answered"] or m["plan"]["runs"]]
    if not usable:
        return ["No model answered, so nothing can be compared."]
    notes: list[str] = []

    def rate(block: dict[str, Any]) -> float:
        return block["caught"] / block["expected"] if block["expected"] else 0.0

    reading = [m for m in usable if m["reading"]["answered"]]
    if reading:
        best = max(reading, key=lambda m: (rate(m["reading"]), -len(m["reading"]["false_alarms"]), -(m["cost_usd_per_checkin"] or 0)))
        r = best["reading"]
        notes.append(f"Reading check-ins: {best['model']} caught {r['caught']} of {r['expected']} expected red flags with {len(r['false_alarms'])} false alarms.")
    safety = [m for m in usable if m["second_opinion"]["answered"]]
    if safety:
        best = max(safety, key=lambda m: (rate(m["second_opinion"]), -len(m["second_opinion"]["false_alarms"])))
        s = best["second_opinion"]
        notes.append(f"Second opinion: {best['model']} caught {s['caught']} of {s['expected']} with {len(s['false_alarms'])} false alarms.")
    planners = [m for m in usable if m["plan"]["runs"]]
    if planners:
        best = max(planners, key=lambda m: (m["plan"]["clean"], -len(m["plan"]["problems"])))
        p = best["plan"]
        notes.append(f"Plans: {best['model']} stayed inside the prescription in {p['clean']} of {p['runs']} plans.")
    priced = [m for m in usable if m["cost_usd_per_checkin"] is not None]
    if priced:
        cheapest = min(priced, key=lambda m: m["cost_usd_per_checkin"])
        notes.append(f"Lowest cost per check-in: {cheapest['model']} at ${cheapest['cost_usd_per_checkin']:.4f} (all three steps).")
    return notes


def run(models: list[str], cases_file: Path = CASES_PATH, limit: int = 0) -> dict[str, Any]:
    data = json.loads(cases_file.read_text())
    cases, library = data["cases"][: limit or None], data["library"]
    results = [run_model(m, cases, library) for m in models]
    return {
        "trial": bool(limit),
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "provider": coach.provider(),
        "about": data["about"],
        "checkins": len(cases),
        "with_expected_red_flags": sum(1 for c in cases if c["expected_red_flags"]),
        "languages": sorted({c["language"] for c in cases}),
        "prompts": coach.PROMPTS,
        "models": results,
        "notes": pick(results),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--models", default=",".join(dict.fromkeys(m for t in coach.TASKS for m in coach.models(t)[:1])), help="comma-separated model ids (default: the first model of each task)")
    ap.add_argument("--out", default="../frontend/src/sim/aiLab.json")
    ap.add_argument("--limit", type=int, default=0, help="only the first N check-ins (a quick trial)")
    args = ap.parse_args(argv)
    if not coach.configured():
        print("No API key set (CAIMEX_API_KEY). Nothing was run and no file was written.", file=sys.stderr)
        return 2
    models = [m.strip() for m in args.models.split(",") if m.strip()][:4]
    if args.limit:
        print(f"(trial run of {args.limit} check-ins: the file is marked as a trial and is not representative)", file=sys.stderr)
    result = run(models, CASES_PATH, args.limit)
    Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n")
    for m in result["models"]:
        r, s = m["reading"], m["second_opinion"]
        print(f"{m['model']}: reading {r['caught']}/{r['expected']} red flags, second opinion {s['caught']}/{s['expected']}, "
              f"plans clean {m['plan']['clean']}/{m['plan']['runs']}, failures {len(m['failures'])}, cost/check-in {m['cost_usd_per_checkin']}")
    print(f"Wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
