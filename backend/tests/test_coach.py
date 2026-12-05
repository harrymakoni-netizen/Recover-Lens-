"""Adaptive coach endpoints (SPEC §17). The model is replaced by a stub; no network is used."""

import io
import json
import urllib.error

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app import coach
from app.main import create_app
from app.models import CoachEvent

LIBRARY = [
    {"id": "mini_squat", "name": "Mini Squat", "region": "knee", "kind": "reps", "sets": 3, "reps": 10},
    {"id": "single_leg_balance", "name": "Single-Leg Balance", "region": "knee", "kind": "hold", "sets": 2, "reps": 1, "holdSeconds": 30},
]


@pytest.fixture()
def client(tmp_path):
    app = create_app(f"sqlite:///{tmp_path / 'coach.db'}", seed=False)
    with TestClient(app) as c:
        c.app_state_engine = app.state.engine  # type: ignore[attr-defined]
        yield c


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    """Every test starts with no provider settings and an empty budget cache."""
    for name in ("CAIMEX_API_KEY", "GEMINI_API_KEY", "COACH_PROVIDER", "COACH_MODEL_URL", "COACH_MODELS", "CAIMEX_MODELS",
                 "GEMINI_MODELS", "COACH_MODELS_FAST", "COACH_MODELS_PLAN", "COACH_MODELS_SAFETY", "COACH_SECOND_OPINION", "COACH_BUDGET_CHECK"):
        monkeypatch.delenv(name, raising=False)
    coach.reset_budget_cache()
    coach._available.update(at=-1e9, ids=None)


EXTRACTION = {"painLevel": 5, "bodyAreas": ["knee"], "symptoms": ["sore knee"], "energy": "low", "minutesAvailable": 10, "barriers": ["time"], "redFlags": []}
PLAN = {"items": [{"exerciseId": "mini_squat", "sets": 2, "reps": 6, "holdSeconds": None}], "technique": "graded_tasks", "why": "Shorter today."}


def fake_call(answers, calls=None, model="stub-model", cost=0.0012):
    """Replace coach.call. `answers` maps a prompt id to the JSON to return, or to an exception to raise."""

    def _call(task, system, user, prompt_id, schema, *, exclude=(), model_list=None):
        if calls is not None:
            calls.append({"task": task, "prompt_id": prompt_id, "system": system, "user": user, "schema": schema, "exclude": set(exclude)})
        answer = answers[prompt_id]
        if isinstance(answer, Exception):
            raise answer
        return coach.ModelCall(
            data=answer, model=model if prompt_id != "redflag_second_opinion" else "second-model", provider="caimex", task=task,
            prompt_id=prompt_id, prompt_version=coach.PROMPTS[prompt_id], cost_usd=cost,
        )

    return _call


def events(client) -> list[CoachEvent]:
    with Session(client.app_state_engine) as db:
        return list(db.exec(select(CoachEvent)).all())


def test_extract_returns_model_output_and_logs_redacted_input(client, monkeypatch):
    calls = []
    monkeypatch.setattr(coach, "call", fake_call({"checkin_extraction": EXTRACTION, "redflag_second_opinion": {"redFlags": []}}, calls))
    r = client.post("/api/coach/extract", json={"text": "knee sore, call 0771234567, only 10 minutes", "language": "sn", "patient_id": "tariro"})
    assert r.status_code == 200
    body = r.json()
    assert body["model"] == "stub-model" and body["extraction"]["minutesAvailable"] == 10
    assert body["meta"] == {"provider": "caimex", "model": "stub-model", "task": "fast", "cost_usd": 0.0012, "prompt": {"id": "checkin_extraction", "version": "v1"}}
    read = next(c for c in calls if c["prompt_id"] == "checkin_extraction")
    assert "0771234567" not in read["user"] and "[number]" in read["user"] and "chiShona" in read["user"]
    by_kind = {e.kind: e for e in events(client)}
    ev = by_kind["extract"]
    assert ev.ok and ev.model == "stub-model" and ev.patient_id == "tariro"
    assert (ev.provider, ev.prompt_id, ev.prompt_version, ev.cost_usd) == ("caimex", "checkin_extraction", "v1", 0.0012)
    assert "0771234567" not in ev.input_json["text"]
    assert by_kind["redflag_check"].prompt_id == "redflag_second_opinion"


def test_model_unavailable_gives_503_with_rules_fallback(client):
    r = client.post("/api/coach/extract", json={"text": "tired today"})
    assert r.status_code == 503
    assert r.json()["detail"]["fallback"] == "rules"
    assert all(not e.ok and "API_KEY" in e.error for e in events(client))


def test_extract_rejects_empty_and_long_text(client):
    assert client.post("/api/coach/extract", json={"text": ""}).status_code == 422
    assert client.post("/api/coach/extract", json={"text": "a" * 501}).status_code == 422
    assert client.post("/api/coach/extract", json={"text": "ok", "language": "fr"}).status_code == 422


# --- Second-opinion red-flag check (SPEC §17.14) ----------------------------------------------


def test_second_opinion_adds_a_red_flag_the_first_model_missed_and_uses_another_model(client, monkeypatch):
    calls = []
    monkeypatch.setattr(coach, "call", fake_call({"checkin_extraction": EXTRACTION, "redflag_second_opinion": {"redFlags": ["fall", "swelling"]}}, calls))
    body = client.post("/api/coach/extract", json={"text": "Ndawira pasi uye gumbo razvimba"}).json()
    assert body["extraction"]["redFlags"] == ["swelling", "fall"]
    assert body["second_opinion"] == {"ok": True, "model": "second-model", "provider": "caimex", "flags": ["swelling", "fall"], "added": ["swelling", "fall"], "cost_usd": 0.0012}
    second = next(c for c in calls if c["prompt_id"] == "redflag_second_opinion")
    assert second["task"] == "safety"
    assert second["exclude"] == {coach.models("fast")[0]}  # a different model from the one that read the check-in
    assert "red flags" in second["system"].lower() and "Add nothing else" in second["system"]


def test_the_second_opinion_can_never_clear_a_flag(client, monkeypatch):
    first = {**EXTRACTION, "redFlags": ["chest_pain"]}
    monkeypatch.setattr(coach, "call", fake_call({"checkin_extraction": first, "redflag_second_opinion": {"redFlags": []}}))
    body = client.post("/api/coach/extract", json={"text": "chest feels tight"}).json()
    assert body["extraction"]["redFlags"] == ["chest_pain"]
    assert body["second_opinion"]["added"] == []


def test_a_failed_second_opinion_does_not_stop_the_reading(client, monkeypatch):
    monkeypatch.setattr(coach, "call", fake_call({"checkin_extraction": EXTRACTION, "redflag_second_opinion": coach.CoachUnavailable("x: HTTP 403")}))
    r = client.post("/api/coach/extract", json={"text": "tired today"})
    assert r.status_code == 200 and r.json()["extraction"]["redFlags"] == []
    assert r.json()["second_opinion"] == {"ok": False, "reason": "x: HTTP 403"}
    assert {e.kind: e.ok for e in events(client)} == {"extract": True, "redflag_check": False}


def test_a_red_flag_from_the_second_opinion_still_stops_the_plan_when_the_reading_fails(client, monkeypatch):
    monkeypatch.setattr(coach, "call", fake_call({"checkin_extraction": coach.CoachUnavailable("busy"), "redflag_second_opinion": {"redFlags": ["dizziness"]}}))
    r = client.post("/api/coach/extract", json={"text": "I feel dizzy"})
    assert r.status_code == 200
    assert r.json()["degraded"] is True and r.json()["extraction"]["redFlags"] == ["dizziness"]
    assert r.json()["extraction"]["painLevel"] is None


def test_both_models_failing_gives_503(client, monkeypatch):
    down = coach.CoachUnavailable("down")
    monkeypatch.setattr(coach, "call", fake_call({"checkin_extraction": down, "redflag_second_opinion": down}))
    r = client.post("/api/coach/extract", json={"text": "tired"})
    assert r.status_code == 503 and r.json()["detail"]["fallback"] == "rules"


def test_the_second_opinion_can_be_switched_off(client, monkeypatch):
    calls = []
    monkeypatch.setenv("COACH_SECOND_OPINION", "0")
    monkeypatch.setattr(coach, "call", fake_call({"checkin_extraction": EXTRACTION}, calls))
    body = client.post("/api/coach/extract", json={"text": "tired"}).json()
    assert [c["prompt_id"] for c in calls] == ["checkin_extraction"]
    assert body["second_opinion"] == {"ok": False, "reason": "off"}


def test_union_red_flags_keeps_every_valid_flag_and_ignores_the_rest():
    assert coach.union_red_flags(["fall"], ["chest_pain", "nonsense"], None, "fall") == ["chest_pain", "fall"]
    assert coach.union_red_flags() == []


# --- Plan --------------------------------------------------------------------------------------


def test_plan_limits_the_model_to_the_library_and_uses_the_plan_model(client, monkeypatch):
    calls = []
    monkeypatch.setattr(coach, "call", fake_call({"session_plan": PLAN}, calls, cost=0.0031))
    body = {"language": "nd", "extraction": {"painLevel": 5, "bodyAreas": ["knee"], "minutesAvailable": 10}, "library": LIBRARY, "minutes_available": 8}
    r = client.post("/api/coach/plan", json=body)
    assert r.status_code == 200
    assert r.json()["plan"]["items"][0]["exerciseId"] == "mini_squat"
    assert r.json()["meta"]["task"] == "plan" and r.json()["meta"]["cost_usd"] == 0.0031
    (seen,) = calls
    assert seen["task"] == "plan"
    ids = seen["schema"]["properties"]["items"]["items"]["properties"]["exerciseId"]["enum"]
    assert ids == ["mini_squat", "single_leg_balance"]
    assert "isiNdebele" in seen["system"] and '"minutesAvailable": 8' in seen["user"]
    (ev,) = events(client)
    assert ev.kind == "plan" and ev.input_json["library_ids"] == ids and ev.cost_usd == 0.0031 and ev.prompt_version == "v1"


def test_plan_refuses_after_a_red_flag_without_calling_the_model(client, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("the model must not be called")

    monkeypatch.setattr(coach, "call", boom)
    r = client.post("/api/coach/plan", json={"extraction": {"redFlags": ["chest_pain"]}, "library": LIBRARY})
    assert r.status_code == 409
    assert r.json()["detail"]["red_flag"] is True
    assert events(client) == []


def test_plan_validates_the_library(client):
    bad = [{**LIBRARY[0], "id": "Mini Squat!"}]
    assert client.post("/api/coach/plan", json={"extraction": {}, "library": bad}).status_code == 422
    assert client.post("/api/coach/plan", json={"extraction": {}, "library": []}).status_code == 422
    assert client.post("/api/coach/plan", json={"extraction": {"bodyAreas": ["spleen"]}, "library": LIBRARY}).status_code == 422
    assert client.post("/api/coach/plan", json={"extraction": {"symptoms": ["x" * 61]}, "library": LIBRARY}).status_code == 422


# --- The client: routing, retries, errors, budget -----------------------------------------------


def _ok(content='{"ok": true}', cost=None):
    class Resp(io.BytesIO):
        headers = {"x-caimex-cost-usd": cost} if cost else {}

    return Resp(json.dumps({"choices": [{"message": {"content": content}}]}).encode())


def _http(req, code):
    return urllib.error.HTTPError(req.full_url, code, "x", {}, io.BytesIO(b""))


def test_gemini_client_tries_the_next_model_and_stops_on_a_bad_key(monkeypatch):
    calls = []

    def fake_urlopen(req, timeout):
        model = json.loads(req.data)["model"]
        calls.append(model)
        if model == "busy":
            raise _http(req, 503)
        if model == "badkey":
            raise _http(req, 401)
        return _ok('```json\n{"ok": true}\n```')

    monkeypatch.setenv("GEMINI_API_KEY", "test")
    monkeypatch.setattr(coach.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setenv("GEMINI_MODELS", "busy,good")
    assert coach.call_model("s", "u", "n", {}) == ({"ok": True}, "good")
    calls.clear()
    monkeypatch.setenv("GEMINI_MODELS", "badkey,good")
    with pytest.raises(coach.CoachUnavailable, match="401"):
        coach.call_model("s", "u", "n", {})
    assert calls == ["badkey"]


def test_caimex_is_used_when_its_key_is_set_with_retries_and_cost(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "g")
    monkeypatch.setenv("CAIMEX_API_KEY", "c")
    monkeypatch.setenv("COACH_BUDGET_CHECK", "0")
    assert coach.provider() == "caimex" and coach.endpoint() == "https://api.caimex.ai/v1/chat/completions"
    assert coach.models()[0] == "deepseek-v4-flash"
    monkeypatch.setenv("COACH_PROVIDER", "gemini")
    assert coach.provider() == "gemini" and coach.models()[0].startswith("gemini")
    monkeypatch.delenv("COACH_PROVIDER")
    monkeypatch.setenv("COACH_MODELS", "nokey,schema,good")
    seen = []

    def fake_urlopen(req, timeout):
        body = json.loads(req.data)
        seen.append((req.full_url, body["model"], body["response_format"]["type"], req.headers["Authorization"]))
        if body["model"] == "nokey":
            raise _http(req, 403)
        if body["model"] == "schema" and body["response_format"]["type"] == "json_schema":
            raise _http(req, 400)
        return _ok(cost="0.0012")

    monkeypatch.setattr(coach.urllib.request, "urlopen", fake_urlopen)
    result = coach.call("fast", "s", "u", "checkin_extraction", {"type": "object"})
    assert (result.data, result.model, result.provider, result.cost_usd) == ({"ok": True}, "schema", "caimex", 0.0012)
    assert (result.prompt_id, result.prompt_version) == ("checkin_extraction", "v1")
    # 403 moved on to the next model; 400 retried the same model in JSON mode; the CAIMEx key was sent.
    assert [(m, mode) for _, m, mode, _ in seen] == [("nokey", "json_schema"), ("schema", "json_schema"), ("schema", "json_object")]
    assert all(url == "https://api.caimex.ai/v1/chat/completions" and auth == "Bearer c" for url, _, _, auth in seen)


def test_invalid_json_in_strict_mode_is_retried_once_in_json_mode(monkeypatch):
    monkeypatch.setenv("CAIMEX_API_KEY", "c")
    monkeypatch.setenv("COACH_BUDGET_CHECK", "0")
    monkeypatch.setenv("COACH_MODELS", "m")
    modes = []

    def fake_urlopen(req, timeout):
        mode = json.loads(req.data)["response_format"]["type"]
        modes.append(mode)
        return _ok("not json") if mode == "json_schema" else _ok('{"ok": true}')

    monkeypatch.setattr(coach.urllib.request, "urlopen", fake_urlopen)
    assert coach.call("fast", "s", "u", "session_plan", {}).data == {"ok": True}
    assert modes == ["json_schema", "json_object"]


@pytest.mark.parametrize("code", [401, 402])
def test_bad_key_or_used_up_balance_stops_at_once_so_the_rules_plan_is_used(monkeypatch, code):
    monkeypatch.setenv("CAIMEX_API_KEY", "c")
    monkeypatch.setenv("COACH_BUDGET_CHECK", "0")
    monkeypatch.setenv("COACH_MODELS", "a,b")
    tried = []

    def fake_urlopen(req, timeout):
        tried.append(json.loads(req.data)["model"])
        raise _http(req, code)

    monkeypatch.setattr(coach.urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(coach.CoachUnavailable, match=str(code)):
        coach.call("plan", "s", "u", "session_plan", {})
    assert tried == ["a"]  # the second model was not tried


def test_rate_limit_and_server_errors_fall_through_to_the_next_model(monkeypatch):
    monkeypatch.setenv("CAIMEX_API_KEY", "c")
    monkeypatch.setenv("COACH_BUDGET_CHECK", "0")
    monkeypatch.setenv("COACH_MODELS", "limited,broken,good")

    def fake_urlopen(req, timeout):
        model = json.loads(req.data)["model"]
        if model == "limited":
            raise _http(req, 429)
        if model == "broken":
            raise _http(req, 500)
        return _ok()

    monkeypatch.setattr(coach.urllib.request, "urlopen", fake_urlopen)
    assert coach.call("fast", "s", "u", "comeback_message", {}).model == "good"


def test_each_task_uses_its_own_model_list_and_the_env_overrides_them(monkeypatch):
    monkeypatch.setenv("CAIMEX_API_KEY", "c")
    assert coach.models("fast")[0] == "deepseek-v4-flash"
    assert coach.models("plan")[0] == "deepseek-v4-flash"
    assert coach.models("safety")[0] == "qwen-qwen3.5-122b-a10b-gptq-int4" and coach.models("safety")[0] != coach.models("fast")[0]
    monkeypatch.setenv("COACH_MODELS", "one,two")
    assert coach.models("plan") == coach.models("fast") == ["one", "two"]  # COACH_MODELS covers every task
    monkeypatch.setenv("COACH_MODELS_PLAN", "big")
    assert coach.models("plan") == ["big"] and coach.models("fast") == ["one", "two"]


def test_the_calls_for_a_task_use_that_tasks_models(monkeypatch):
    monkeypatch.setenv("CAIMEX_API_KEY", "c")
    monkeypatch.setenv("COACH_BUDGET_CHECK", "0")
    monkeypatch.setenv("COACH_MODELS_FAST", "cheap")
    monkeypatch.setenv("COACH_MODELS_PLAN", "strong")
    used = []

    def fake_urlopen(req, timeout):
        used.append(json.loads(req.data)["model"])
        return _ok()

    monkeypatch.setattr(coach.urllib.request, "urlopen", fake_urlopen)
    coach.call("fast", "s", "u", "checkin_extraction", {})
    coach.call("plan", "s", "u", "session_plan", {})
    assert used == ["cheap", "strong"]


def test_budget_check_goes_straight_to_the_rules_plan_when_the_key_cannot_spend(monkeypatch):
    monkeypatch.setenv("CAIMEX_API_KEY", "c")
    monkeypatch.setenv("COACH_MODELS", "m")
    urls = []

    def fake_urlopen(req, timeout):
        urls.append((req.get_method(), req.full_url))
        if req.full_url.endswith("/v1/key"):
            return io.BytesIO(b'{"can_spend": false, "remaining_usd": 0}')
        return _ok()

    monkeypatch.setattr(coach.urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(coach.CoachUnavailable, match="budget"):
        coach.call("plan", "s", "u", "session_plan", {})
    assert urls == [("GET", "https://api.caimex.ai/v1/key")]  # no model call was made
    # The answer is remembered for a short time: no second GET /v1/key.
    with pytest.raises(coach.CoachUnavailable):
        coach.call("fast", "s", "u", "checkin_extraction", {})
    assert len(urls) == 1


def test_budget_check_passes_when_the_key_can_spend_and_when_it_cannot_be_read(monkeypatch):
    monkeypatch.setenv("CAIMEX_API_KEY", "c")
    monkeypatch.setenv("COACH_MODELS", "m")
    state = {"key": "ok"}

    def fake_urlopen(req, timeout):
        if req.full_url.endswith("/v1/key"):
            if state["key"] == "down":
                raise urllib.error.URLError("no route")
            return io.BytesIO(b'{"data": {"can_spend": true}}')
        return _ok()

    monkeypatch.setattr(coach.urllib.request, "urlopen", fake_urlopen)
    assert coach.call("fast", "s", "u", "checkin_extraction", {}).data == {"ok": True}
    coach.reset_budget_cache()
    state["key"] = "down"  # an unreadable budget never switches the AI off
    assert coach.call("fast", "s", "u", "checkin_extraction", {}).data == {"ok": True}


def test_the_budget_check_is_only_for_caimex(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "g")
    monkeypatch.setenv("GEMINI_MODELS", "m")
    urls = []
    monkeypatch.setattr(coach.urllib.request, "urlopen", lambda req, timeout: urls.append(req.full_url) or _ok())
    coach.call("fast", "s", "u", "checkin_extraction", {})
    assert not any(u.endswith("/key") for u in urls)


def test_redact_matches_the_frontend_rules():
    assert coach.redact("Call +263 77 123 4567 or tariro@example.com, www.x.com, pain 6") == "Call [number] or [email], [link], pain 6"


def test_status_reports_configuration_routing_and_the_last_call_without_the_key(client, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "secret-value")
    monkeypatch.setenv("GEMINI_MODELS", "a,b")
    body = client.get("/api/coach/status").json()
    assert body["configured"] is True and body["provider"] == "gemini" and body["models"] == ["a", "b"]
    assert body["tasks"] == {"fast": ["a", "b"], "plan": ["a", "b"], "safety": ["a", "b"]}
    assert body["prompts"] == coach.PROMPTS and body["second_opinion"] is True and body["last_call"] is None
    monkeypatch.setattr(coach, "call", fake_call({"checkin_extraction": {**EXTRACTION}, "redflag_second_opinion": {"redFlags": []}}, model="a"))
    client.post("/api/coach/extract", json={"text": "fine today"})
    body = client.get("/api/coach/status").json()
    assert body["last_call"]["ok"] is True and body["last_call"]["provider"] == "caimex"
    assert "secret-value" not in str(body)
    monkeypatch.delenv("GEMINI_API_KEY")
    assert client.get("/api/coach/status").json()["configured"] is False


def test_the_provider_is_caimex_unless_only_a_gemini_key_is_set(monkeypatch):
    assert coach.provider() == "caimex" and coach.configured() is False  # no key at all: CAIMEX, not configured
    monkeypatch.setenv("GEMINI_API_KEY", "g")
    assert coach.provider() == "gemini" and coach.configured() is True  # Gemini only as the fallback
    monkeypatch.setenv("CAIMEX_API_KEY", "c")
    assert coach.provider() == "caimex"
    monkeypatch.setenv("COACH_PROVIDER", "gemini")
    assert coach.provider() == "gemini"


def test_status_names_the_caimex_models_per_task(client, monkeypatch):
    monkeypatch.setenv("CAIMEX_API_KEY", "secret-value")
    body = client.get("/api/coach/status").json()
    assert body["provider"] == "caimex" and body["tasks"]["plan"][0] == "deepseek-v4-flash" and "secret-value" not in str(body)


def test_message_uses_the_nudge_style_and_language_and_logs(client, monkeypatch):
    calls = []
    monkeypatch.setattr(coach, "call", fake_call({"comeback_message": {"message": "Welcome back. Your progress is still here."}}, calls))
    r = client.post("/api/coach/message", json={"language": "sn", "nudge": "progress", "barrier": "time", "days_since": 4, "active_days_28": 9, "total_active_days": 31, "patient_id": "tariro"})
    assert r.status_code == 200
    assert r.json()["message"] == "Welcome back. Your progress is still here." and r.json()["model"] == "stub-model"
    (seen,) = calls
    assert seen["task"] == "fast" and "chiShona" in seen["system"] and "progress is kept" in seen["system"]
    assert '"barrier": "time"' in seen["user"] and '"totalActiveDays": 31' in seen["user"]
    assert "streak" in seen["system"]  # the rule against streak language is in the prompt
    (ev,) = events(client)
    assert ev.kind == "message" and ev.patient_id == "tariro" and ev.prompt_id == "comeback_message"


def test_message_validates_input_and_falls_back(client):
    assert client.post("/api/coach/message", json={"days_since": -1}).status_code == 422
    assert client.post("/api/coach/message", json={"days_since": 3, "nudge": "guilt"}).status_code == 422
    r = client.post("/api/coach/message", json={"days_since": 3})
    assert r.status_code == 503 and r.json()["detail"]["fallback"] == "rules"


def test_physio_can_turn_the_ai_coach_off_and_see_the_audit_log(tmp_path, monkeypatch):
    from app.seed import reset_and_seed

    app = create_app(f"sqlite:///{tmp_path / 'seeded.db'}", seed=False)
    reset_and_seed(app.state.engine)
    calls = []
    monkeypatch.setattr(coach, "call", fake_call({"comeback_message": {"message": "Welcome back."}}, calls))
    with TestClient(app) as c:
        assert c.get("/api/patients/tariro").json()["coach_ai_allowed"] is True
        assert c.post("/api/coach/message", json={"patient_id": "tariro", "days_since": 3}).status_code == 200
        r = c.put("/api/patients/tariro/coach", json={"ai_allowed": False})
        assert r.status_code == 200 and r.json()["coach_ai_allowed"] is False
        for path, body in [
            ("/api/coach/extract", {"patient_id": "tariro", "text": "tired"}),
            ("/api/coach/plan", {"patient_id": "tariro", "extraction": {}, "library": LIBRARY}),
            ("/api/coach/message", {"patient_id": "tariro", "days_since": 3}),
        ]:
            res = c.post(path, json=body)
            assert res.status_code == 403 and res.json()["detail"]["fallback"] == "rules"
        assert len(calls) == 1
        log = c.get("/api/coach/events", params={"patient_id": "tariro"}).json()
        assert [e["kind"] for e in log] == ["message"] and log[0]["output"] == {"message": "Welcome back."}
        assert log[0]["provider"] == "caimex" and log[0]["cost_usd"] == 0.0012 and log[0]["prompt"] == {"id": "comeback_message", "version": "v1"}
        assert c.get("/api/coach/events", params={"patient_id": "nobody"}).json() == []
        assert c.put("/api/patients/nobody/coach", json={"ai_allowed": False}).status_code == 404


def test_models_endpoint_marks_models_the_key_cannot_list_and_never_shows_the_key(client, monkeypatch):
    monkeypatch.setenv("CAIMEX_API_KEY", "secret-value")
    monkeypatch.setenv("COACH_MODELS_SAFETY", "allowed-model,blocked-model")

    def fake_urlopen(req, timeout=None):
        assert req.full_url.endswith("/models") and req.get_method() == "GET"
        return io.BytesIO(json.dumps({"data": [{"id": "allowed-model"}, {"id": "deepseek-v4-flash"}]}).encode())

    monkeypatch.setattr(coach.urllib.request, "urlopen", fake_urlopen)
    body = client.get("/api/coach/models").json()
    assert body["listed"] == ["allowed-model", "deepseek-v4-flash"]
    assert body["tasks"]["safety"] == [{"model": "allowed-model", "listed": True}, {"model": "blocked-model", "listed": False}]
    assert "secret-value" not in str(body)


def test_models_endpoint_says_unknown_when_the_list_cannot_be_read(client, monkeypatch):
    monkeypatch.setenv("CAIMEX_API_KEY", "k")

    def boom(req, timeout=None):
        raise urllib.error.URLError("down")

    monkeypatch.setattr(coach.urllib.request, "urlopen", boom)
    body = client.get("/api/coach/models").json()
    assert body["listed"] is None and all(row["listed"] is None for rows in body["tasks"].values() for row in rows)


# --- Second-opinion prompt v2: every flag quotes the person's words, and code checks the quote -----------------

def test_quote_in_text_accepts_the_persons_words_and_rejects_made_up_or_translated_quotes():
    text = "Ndine chest pain when ndichimhanya, I feel dizzy too"
    assert coach.quote_in_text("chest pain", text)
    assert coach.quote_in_text("Chest PAIN when ndichimhanya", text)  # case and spacing do not matter
    assert coach.quote_in_text("ndine chest pain", text)
    assert not coach.quote_in_text("I have a pain in my chest", text)  # a paraphrase or translation is not the words
    assert not coach.quote_in_text("", text) and not coach.quote_in_text(None, text) and not coach.quote_in_text("ok", text)


def test_second_opinion_flags_keep_only_flags_whose_quote_is_in_the_check_in():
    text = "Ndaneta zvikuru nhasi, ndine mineti mishanu"  # "I'm very tired today, I have five minutes"
    answer = {"findings": [{"flag": "severe_pain", "quote": "zvikuru nhasi"}, {"flag": "dizziness", "quote": "ndakazeya"}]}
    assert coach.second_opinion_flags(answer, text) == ["severe_pain"]  # quoted words are there; the invented quote is dropped
    assert coach.second_opinion_flags({"findings": [{"flag": "fall", "quote": "I fell over"}]}, text) == []
    real = "Ndawira pasi mangwanani uye gumbo razvimba"
    both = {"findings": [{"flag": "fall", "quote": "Ndawira pasi"}, {"flag": "swelling", "quote": "gumbo razvimba"}]}
    assert coach.second_opinion_flags(both, real) == ["swelling", "fall"]  # fixed order, both grounded


def test_second_opinion_flags_still_read_the_v1_answer_shape_and_ignore_junk():
    assert coach.second_opinion_flags({"redFlags": ["fall", "chest_pain", "nonsense"]}, "any text") == ["chest_pain", "fall"]
    assert coach.second_opinion_flags(None, "x") == [] and coach.second_opinion_flags({"findings": "no"}, "x") == [] and coach.second_opinion_flags([], "x") == []


def test_v2_prompt_asks_for_quotes_and_is_the_default_with_its_own_version(monkeypatch):
    system, user = coach.redflag_prompt("I feel good", "en")
    assert "quote" in system and "exact words" in system and "Do not translate" in system
    assert coach.REDFLAG_VERSION == "v2" and coach.PROMPTS["redflag_second_opinion"] == "v2"
    assert coach.REDFLAG_SCHEMA["properties"]["findings"]["items"]["required"] == ["flag", "quote"]
    assert "Check-in: I feel good" in user


def test_extract_adds_only_grounded_second_opinion_flags(client, monkeypatch):
    answers = {
        "checkin_extraction": {**EXTRACTION, "redFlags": []},
        "redflag_second_opinion": {"findings": [{"flag": "chest_pain", "quote": "chest pain"}, {"flag": "severe_pain", "quote": "unbearable"}]},
    }
    monkeypatch.setattr(coach, "call", fake_call(answers))
    body = client.post("/api/coach/extract", json={"text": "I get chest pain when I walk", "language": "en"}).json()
    assert body["extraction"]["redFlags"] == ["chest_pain"]  # severe_pain had no matching words, so it is not added
    assert body["second_opinion"]["flags"] == ["chest_pain"] and body["second_opinion"]["added"] == ["chest_pain"]
