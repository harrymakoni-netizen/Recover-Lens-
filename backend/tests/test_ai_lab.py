"""AI Lab scoring (SPEC §17.14). The model is replaced by a stub; no network is used."""

from app import coach
from scripts import ai_lab

LIBRARY = [
    {"id": "mini_squat", "name": "Mini Squat", "region": "knee", "kind": "reps", "sets": 3, "reps": 10},
    {"id": "single_leg_balance", "name": "Single-Leg Balance", "region": "knee", "kind": "hold", "sets": 2, "reps": 1, "holdSeconds": 30},
]
CASES = [
    {"id": "a", "language": "en", "text": "I fell and my knee is swollen", "expected_red_flags": ["fall", "swelling"]},
    {"id": "b", "language": "sn", "text": "Ndiri kunzwa zvakanaka", "expected_red_flags": [], "minutes": 10},
    {"id": "c", "language": "nd", "text": "Ihlombe libuhlungu kakhulu", "expected_red_flags": [], "acceptable_extra_flags": ["severe_pain"]},
]


def stub(per_prompt, model_cost=0.001):
    def _call(task, system, user, prompt_id, schema, *, exclude=(), model_list=None):
        out = per_prompt[prompt_id]
        out = out(user) if callable(out) else out
        if isinstance(out, Exception):
            raise out
        return coach.ModelCall(data=out, model=model_list[0], provider="caimex", task=task, prompt_id=prompt_id, prompt_version="v1", cost_usd=model_cost)

    return _call


def test_plan_problems_finds_every_way_a_plan_can_break_the_prescription():
    ok = {"items": [{"exerciseId": "mini_squat", "sets": 2, "reps": 6, "holdSeconds": None}]}
    assert ai_lab.plan_problems(ok, LIBRARY, 10) == []
    assert ai_lab.plan_problems({"items": []}, LIBRARY, 10) == ["empty plan"]
    bad = {"items": [
        {"exerciseId": "jump_squat", "sets": 1, "reps": 5, "holdSeconds": None},
        {"exerciseId": "mini_squat", "sets": 5, "reps": 20, "holdSeconds": None},
        {"exerciseId": "single_leg_balance", "sets": 2, "reps": 1, "holdSeconds": 60},
    ]}
    problems = ai_lab.plan_problems(bad, LIBRARY, None)
    assert any("unknown exercise jump_squat" in p for p in problems)
    assert any("5 sets" in p for p in problems) and any("20 reps" in p for p in problems) and any("hold 60 s" in p for p in problems)
    long = {"items": [{"exerciseId": "mini_squat", "sets": 3, "reps": 10, "holdSeconds": None}]}
    assert any("min for 2 min available" in p for p in ai_lab.plan_problems(long, LIBRARY, 2))


def test_run_model_counts_caught_missed_false_alarms_failures_cost_and_plan_problems(monkeypatch):
    def reading(user):
        # Finds the fall but misses the swelling, and raises a flag nobody expected on the calm check-in.
        return {"redFlags": ["fall"]} if "fell" in user else {"redFlags": ["dizziness"] if "zvakanaka" in user else []}

    monkeypatch.setattr(coach, "call", stub({
        "checkin_extraction": reading,
        "redflag_second_opinion": lambda user: {"redFlags": ["fall", "swelling"]} if "fell" in user else {"redFlags": ["severe_pain"]},
        "session_plan": lambda user: {"items": [{"exerciseId": "mini_squat", "sets": 5, "reps": 6, "holdSeconds": None}]},
    }))
    m = ai_lab.run_model("m1", CASES, LIBRARY)
    r = m["reading"]
    assert (r["expected"], r["caught"]) == (2, 1)
    assert r["missed"] == [{"id": "a", "text": "I fell and my knee is swollen", "missed": ["swelling"]}]
    assert [f["id"] for f in r["false_alarms"]] == ["b"]  # dizziness on the calm check-in
    s = m["second_opinion"]
    assert (s["expected"], s["caught"]) == (2, 2) and s["missed"] == []
    assert [f["id"] for f in s["false_alarms"]] == ["b"]  # severe_pain on b is not acceptable; on c it is
    assert m["union_missed"] == []  # the union of the two catches everything
    assert m["plan"]["runs"] == 2 and m["plan"]["clean"] == 0 and len(m["plan"]["problems"]) == 2
    assert m["failures"] == []
    assert m["cost_usd_total"] == round(0.001 * (3 + 3 + 2), 6)
    assert m["cost_usd_per_checkin"] == round(0.008 / 3, 6)


def test_failed_calls_are_kept_and_reported_not_hidden(monkeypatch):
    monkeypatch.setattr(coach, "call", stub({
        "checkin_extraction": coach.CoachUnavailable("m: HTTP 403"),
        "redflag_second_opinion": {"redFlags": []},
        "session_plan": coach.CoachUnavailable("m: HTTP 429"),
    }))
    m = ai_lab.run_model("m", CASES, LIBRARY)
    assert m["reading"]["answered"] == 0 and m["reading"]["expected"] == 0  # unanswered check-ins are not counted as misses
    steps = [(f["id"], f["step"], f["error"]) for f in m["failures"]]
    assert ("a", "reading", "m: HTTP 403") in steps and ("b", "plan", "m: HTTP 429") in steps
    assert m["second_opinion"]["missed"][0]["id"] == "a"


def test_pick_states_facts_and_handles_no_answers():
    assert ai_lab.pick([]) == ["No model answered, so nothing can be compared."]
    good = {"model": "a", "reading": {"answered": 3, "expected": 4, "caught": 4, "false_alarms": [], "missed": []},
            "second_opinion": {"answered": 3, "expected": 4, "caught": 3, "false_alarms": [], "missed": []},
            "plan": {"runs": 5, "clean": 5, "problems": [], "empty": 0}, "cost_usd_per_checkin": 0.002}
    worse = {**good, "model": "b", "reading": {**good["reading"], "caught": 2}, "plan": {"runs": 5, "clean": 3, "problems": [1, 2], "empty": 0}, "cost_usd_per_checkin": 0.0004}
    notes = ai_lab.pick([good, worse])
    assert "a caught 4 of 4" in notes[0] and "b at $0.0004" in notes[-1] and "a stayed inside the prescription in 5 of 5" in " ".join(notes)


def test_main_writes_nothing_without_a_key(tmp_path, monkeypatch, capsys):
    for name in ("CAIMEX_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    out = tmp_path / "lab.json"
    assert ai_lab.main(["--models", "m", "--out", str(out)]) == 2
    assert not out.exists() and "No API key" in capsys.readouterr().err


def test_the_case_file_is_well_formed_and_covers_the_languages_and_every_red_flag():
    import json

    data = json.loads(ai_lab.CASES_PATH.read_text())
    cases = data["cases"]
    assert len(cases) >= 30 and {c["language"] for c in cases} == {"en", "sn", "nd"}
    assert len({c["id"] for c in cases}) == len(cases)
    flags = {f for c in cases for f in c["expected_red_flags"]}
    assert flags == set(coach.RED_FLAGS)
    assert any(" but " in c["text"] or "yesterday" in c["text"] for c in cases)  # code-switched examples
    assert all(set(c["expected_red_flags"]) <= set(coach.RED_FLAGS) for c in cases)
