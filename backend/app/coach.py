"""Adaptive coach: the model client, prompts and output schemas (SPEC §17).

The model only proposes. The browser checks every answer with plain code before a patient sees
it (frontend/src/coach/): red flags first, then the plan validator. This module never sees video,
only short check-in text with contact details removed.

The model is called through an OpenAI-compatible Chat Completions endpoint. CAIMEx (Econet AI,
https://api.caimex.ai/v1) is used when CAIMEX_API_KEY is set; otherwise Gemini is used when
GEMINI_API_KEY is set. COACH_MODEL_URL and COACH_MODELS override the endpoint and the model list.

Three kinds of task use different models (SPEC §17.14): "fast" (reading a check-in, welcome-back
messages), "plan" (drafting the session) and "safety" (a second, independent red-flag check).
Every call reports its provider, model, prompt id and version, and cost, for the audit log.
"""

import json
import os
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any

GEMINI_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
CAIMEX_ENDPOINT = "https://api.caimex.ai/v1/chat/completions"
# Tried in order: a busy model (503/429), one this key cannot use (CAIMEx 403) or a slow one falls
# through to the next. CAIMEx ids come from GET https://api.caimex.ai/v1/models?kind=chat; check
# them against the key before relying on these defaults, or set COACH_MODELS_FAST / _PLAN / _SAFETY.
DEFAULT_MODELS = {
    "caimex": "deepseek-v4-flash,qwen-qwen3.5-122b-a10b-gptq-int4",
    "gemini": "gemini-3.5-flash,gemini-3.5-flash-lite,gemini-3.6-flash",
}
# Per task: a cheap model for reading and messages, a stronger one for drafting the plan, and a
# different one for the second red-flag opinion (it is told to skip the extraction model).
TASK_DEFAULTS = {
    "caimex": {
        "fast": "deepseek-v4-flash,qwen-qwen3.5-122b-a10b-gptq-int4",
        "plan": "deepseek-v4-flash,qwen-qwen3.5-122b-a10b-gptq-int4",
        "safety": "qwen-qwen3.5-122b-a10b-gptq-int4,deepseek-v4-flash",
    },
    "gemini": {
        "fast": "gemini-3.5-flash-lite,gemini-3.5-flash",
        "plan": "gemini-3.5-flash,gemini-3.6-flash",
        "safety": "gemini-3.6-flash,gemini-3.5-flash",
    },
}
TASKS = ("fast", "plan", "safety")
# Every prompt has an id and a version. Change the version whenever the wording or schema changes,
# so a difference in behaviour in the audit log or the AI Lab can be traced to a prompt.
PROMPTS = {
    "checkin_extraction": "v1",
    "session_plan": "v1",
    "comeback_message": "v1",
    "redflag_second_opinion": "v1",
}
# Whole budget for one request across all models; a serverless function must answer in time.
TOTAL_TIMEOUT_S = float(os.environ.get("COACH_TIMEOUT_S", "9"))
# A model that hangs must not use up the whole budget.
PER_MODEL_TIMEOUT_S = float(os.environ.get("COACH_MODEL_TIMEOUT_S", "5"))

LANGUAGES = {"en": "English", "sn": "chiShona", "nd": "isiNdebele (Zimbabwe)"}
BODY_AREAS = ["neck", "shoulder", "elbow", "wrist", "back", "hip", "knee", "ankle", "other"]
ENERGIES = ["low", "ok", "high"]
BARRIERS = ["pain", "time", "motivation", "forgot", "space", "other"]
RED_FLAGS = ["severe_pain", "chest_pain", "numbness", "swelling", "fall", "dizziness", "breathless"]
TECHNIQUES = ["goal_setting", "self_monitoring", "graded_tasks", "action_planning", "social_support"]


class CoachUnavailable(Exception):
    """No model answered usefully; the browser falls back to the rules-only plan."""


@dataclass
class ModelCall:
    """One successful model call: the parsed JSON plus what the audit log and the UI show about it."""

    data: Any
    model: str
    provider: str
    task: str
    prompt_id: str
    prompt_version: str
    cost_usd: float | None = None
    latency_ms: int = 0
    extra: dict[str, Any] = field(default_factory=dict)

    def meta(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "model": self.model,
            "task": self.task,
            "cost_usd": self.cost_usd,
            "prompt": {"id": self.prompt_id, "version": self.prompt_version},
        }


def provider() -> str:
    """CAIMEx unless COACH_PROVIDER says otherwise. Gemini is only the fallback when there is a Gemini key
    and no CAIMEx key; with no key at all the provider is still CAIMEx (not configured)."""
    choice = os.environ.get("COACH_PROVIDER", "").strip().lower()
    if choice in DEFAULT_MODELS:
        return choice
    return "gemini" if os.environ.get("GEMINI_API_KEY") and not os.environ.get("CAIMEX_API_KEY") else "caimex"


def _api_key() -> str | None:
    return os.environ.get("CAIMEX_API_KEY" if provider() == "caimex" else "GEMINI_API_KEY") or None


def endpoint() -> str:
    return os.environ.get("COACH_MODEL_URL") or (CAIMEX_ENDPOINT if provider() == "caimex" else GEMINI_ENDPOINT)


def configured() -> bool:
    return bool(_api_key())


def _split(raw: str) -> list[str]:
    return [m.strip() for m in raw.split(",") if m.strip()]


def models(task: str | None = None) -> list[str]:
    """Models for a task, in the order they are tried. Order of precedence: COACH_MODELS_<TASK>, then
    COACH_MODELS (all tasks), then the provider's own list variable, then the built-in defaults."""
    p = provider()
    if task in TASKS:
        specific = os.environ.get(f"COACH_MODELS_{task.upper()}")
        if specific:
            return _split(specific)
    generic = os.environ.get("COACH_MODELS") or os.environ.get("CAIMEX_MODELS" if p == "caimex" else "GEMINI_MODELS")
    if generic:
        return _split(generic)
    return _split(TASK_DEFAULTS[p][task] if task in TASKS else DEFAULT_MODELS[p])


# --- Budget (CAIMEx only): GET /v1/key says whether the key can still spend --------------------

BUDGET_TTL_S = 30.0
_budget: dict[str, float | bool] = {"at": -1e9, "can_spend": True}


def reset_budget_cache() -> None:
    _budget.update(at=-1e9, can_spend=True)


def _key_url() -> str:
    base = endpoint()
    return (base[: -len("/chat/completions")] if base.endswith("/chat/completions") else base.rstrip("/")) + "/key"


def budget_ok(key: str, deadline: float) -> bool:
    """False when CAIMEx says the key cannot spend. Unknown (network error, odd answer) counts as OK,
    so a slow budget check never switches the AI off. A bad key (401) is reported by the call itself."""
    if provider() != "caimex" or os.environ.get("COACH_BUDGET_CHECK", "1") == "0":
        return True
    now = time.monotonic()
    if now - float(_budget["at"]) < BUDGET_TTL_S:
        return bool(_budget["can_spend"])
    remaining = deadline - now
    if remaining < 1:
        return True
    req = urllib.request.Request(_key_url(), headers={"Authorization": f"Bearer {key}"}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=min(remaining, 2.0)) as resp:
            data = json.load(resp)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return True
    info = data.get("data", data) if isinstance(data, dict) else {}
    can = info.get("can_spend") if isinstance(info, dict) else None
    _budget.update(at=now, can_spend=can is not False)
    return can is not False


def _models_url() -> str:
    base = endpoint()
    return (base[: -len("/chat/completions")] if base.endswith("/chat/completions") else base.rstrip("/")) + "/models"


_available: dict[str, Any] = {"at": -1e9, "ids": None}


def available_models(timeout: float = 4.0) -> list[str] | None:
    """Model ids the key can list (GET /v1/models), cached for 60 s. None when it cannot be read.
    Only ids are returned: never the key or any account detail."""
    key = _api_key()
    if not key or provider() != "caimex":
        return None
    now = time.monotonic()
    if now - float(_available["at"]) < 60 and _available["ids"] is not None:
        return list(_available["ids"])
    req = urllib.request.Request(_models_url(), headers={"Authorization": f"Bearer {key}"}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.load(resp)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return None
    rows = data.get("data", data) if isinstance(data, dict) else data
    ids = sorted({str(r["id"]) for r in rows if isinstance(r, dict) and r.get("id")}) if isinstance(rows, list) else None
    if ids is not None:
        _available.update(at=now, ids=ids)
    return ids


_REDACT = [
    (re.compile(r"\b[\w.+-]+@[\w-]+(\.[\w-]+)+\b"), "[email]"),
    (re.compile(r"\b(?:https?://|www\.)[^\s,;)]*[^\s,;).]", re.I), "[link]"),
    (re.compile(r"\+?\d[\d\s.-]{5,}\d"), "[number]"),
]


def redact(text: str) -> str:
    """Same rules as frontend/src/coach/redact.ts, applied again in case a client skipped them."""
    for pattern, label in _REDACT:
        text = pattern.sub(label, text)
    return re.sub(r"\s+", " ", text).strip()[:500]


def _json_from(content: str) -> Any:
    content = content.strip()
    if content.startswith("```"):
        content = re.sub(r"^```(?:json)?\s*|\s*```$", "", content)
    return json.loads(content)


def _request_body(model: str, system: str, user: str, name: str, schema: dict[str, Any], strict_schema: bool) -> dict[str, Any]:
    body: dict[str, Any] = {"model": model, "temperature": 0.2}
    if strict_schema:
        body["messages"] = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        body["response_format"] = {"type": "json_schema", "json_schema": {"name": name, "strict": True, "schema": schema}}
    else:
        # Some models accept only plain JSON mode: put the schema in the prompt instead.
        hint = f"{system}\n\nReply with one JSON object that matches this JSON Schema exactly:\n{json.dumps(schema)}"
        body["messages"] = [{"role": "system", "content": hint}, {"role": "user", "content": user}]
        body["response_format"] = {"type": "json_object"}
    return body


def call(
    task: str,
    system: str,
    user: str,
    prompt_id: str,
    schema: dict[str, Any],
    *,
    exclude: tuple[str, ...] | set[str] = (),
    model_list: list[str] | None = None,
) -> ModelCall:
    """Ask each model for the task in turn for JSON matching `schema`.

    Strict JSON Schema first; a model that rejects it (400/422) or answers with invalid JSON gets one
    retry in plain JSON mode. 403 (model not available to the key) and other failures try the next
    model. 401 (bad key), 402 (balance used up) or a budget the key cannot spend stop everything: the
    browser then uses the rules-only plan.
    """
    key = _api_key()
    if not key:
        raise CoachUnavailable("CAIMEX_API_KEY is not set" if provider() == "caimex" else "GEMINI_API_KEY is not set")
    url = endpoint()
    started = time.monotonic()
    deadline = started + TOTAL_TIMEOUT_S
    if not budget_ok(key, deadline):
        raise CoachUnavailable("CAIMEx budget used up (can_spend is false)")
    last = "no model configured"
    candidates = [m for m in (model_list if model_list is not None else models(task)) if m not in set(exclude)]
    for model in candidates:
        for strict_schema in (True, False):
            remaining = deadline - time.monotonic()
            if remaining < 1:
                raise CoachUnavailable(last)
            req = urllib.request.Request(
                url,
                data=json.dumps(_request_body(model, system, user, prompt_id, schema, strict_schema)).encode(),
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=min(remaining, PER_MODEL_TIMEOUT_S)) as resp:
                    raw_cost = getattr(resp, "headers", None) and resp.headers.get("x-caimex-cost-usd")
                    data = json.load(resp)
                parsed = _json_from(data["choices"][0]["message"]["content"])
                try:
                    cost = float(raw_cost) if raw_cost else None
                except (TypeError, ValueError):
                    cost = None
                return ModelCall(
                    data=parsed, model=model, provider=provider(), task=task,
                    prompt_id=prompt_id, prompt_version=PROMPTS.get(prompt_id, "v1"),
                    cost_usd=cost, latency_ms=int((time.monotonic() - started) * 1000),
                )
            except urllib.error.HTTPError as exc:
                last = f"{model}: HTTP {exc.code}"
                if exc.code in (401, 402):
                    raise CoachUnavailable(last)  # wrong key / balance or budget used up: another model will not help
                if exc.code == 403 and provider() == "gemini":
                    raise CoachUnavailable(last)
                if exc.code in (400, 422) and strict_schema:
                    continue  # retry this model without strict JSON Schema
                break  # 403 on CAIMEx = this model is not available to the key; try the next one
            except (urllib.error.URLError, TimeoutError, OSError, KeyError, IndexError, TypeError, ValueError) as exc:
                last = f"{model}: {type(exc).__name__}"
                if strict_schema and isinstance(exc, (KeyError, IndexError, TypeError, ValueError)):
                    continue  # answer was not valid JSON for the schema: try JSON mode once
                break
    raise CoachUnavailable(last)


def call_model(system: str, user: str, name: str, schema: dict[str, Any]) -> tuple[Any, str]:
    """Back-compatible helper: the "fast" task, returning (parsed JSON, model name)."""
    result = call("fast", system, user, name, schema)
    return result.data, result.model


# --- Check-in extraction -------------------------------------------------------------------

EXTRACTION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "painLevel": {"type": ["integer", "null"], "minimum": 0, "maximum": 10},
        "bodyAreas": {"type": "array", "items": {"type": "string", "enum": BODY_AREAS}},
        "symptoms": {"type": "array", "items": {"type": "string"}},
        "energy": {"type": ["string", "null"], "enum": [*ENERGIES, None]},
        "minutesAvailable": {"type": ["integer", "null"], "minimum": 1, "maximum": 180},
        "barriers": {"type": "array", "items": {"type": "string", "enum": BARRIERS}},
        "redFlags": {"type": "array", "items": {"type": "string", "enum": RED_FLAGS}},
    },
    "required": ["painLevel", "bodyAreas", "symptoms", "energy", "minutesAvailable", "barriers", "redFlags"],
    "additionalProperties": False,
}

EXTRACTION_SYSTEM = """You read a short check-in written by someone doing home rehabilitation exercises, before a session. It may be in English, chiShona or isiNdebele, or a mix. Return only JSON that matches the schema.

Rules:
- Record only what the text says. Use null or an empty list when it does not say.
- painLevel: 0 to 10. Use a number the person gives. If they only describe pain, estimate: "a little sore" about 3, "sore" about 5, "very sore" about 6, "really bad" about 8. Otherwise null.
- bodyAreas: where it hurts or feels wrong.
- symptoms: up to 5 short phrases in English, such as "stiff knee". No diagnoses.
- energy: low for tired, exhausted or unwell; high for full of energy; ok when they say they feel fine.
- minutesAvailable: the time they say they have today.
- barriers: what is getting in the way: pain, time, motivation, forgot, space (no room to exercise), other.
- redFlags: include every mention of chest pain or tightness, numbness or tingling, new swelling, a fall, dizziness or fainting, breathlessness, or severe pain. If you are unsure whether something is a red flag, include it.
- Never give advice or a diagnosis."""


def extraction_prompt(text: str, language: str) -> tuple[str, str]:
    return EXTRACTION_SYSTEM, f"Language selected in the app: {LANGUAGES.get(language, 'English')}.\nCheck-in: {text}"


# --- Second-opinion red-flag check ----------------------------------------------------------

REDFLAG_VERSION = os.environ.get("COACH_REDFLAG_PROMPT", "v2") if os.environ.get("COACH_REDFLAG_PROMPT", "v2") in ("v1", "v2") else "v2"
PROMPTS["redflag_second_opinion"] = REDFLAG_VERSION

# v1: a list of flags. Told to include a flag when unsure, it also raised flags on benign text ("I feel good").
REDFLAG_SCHEMA_V1: dict[str, Any] = {
    "type": "object",
    "properties": {"redFlags": {"type": "array", "items": {"type": "string", "enum": RED_FLAGS}}},
    "required": ["redFlags"],
    "additionalProperties": False,
}

# v2: every flag must quote the person's own words, and plain code checks the quote is really in the check-in.
REDFLAG_SCHEMA_V2: dict[str, Any] = {
    "type": "object",
    "properties": {
        "findings": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"flag": {"type": "string", "enum": RED_FLAGS}, "quote": {"type": "string"}},
                "required": ["flag", "quote"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["findings"],
    "additionalProperties": False,
}
REDFLAG_SCHEMA = REDFLAG_SCHEMA_V1 if REDFLAG_VERSION == "v1" else REDFLAG_SCHEMA_V2

REDFLAG_SYSTEM_V1 = """You are a safety checker for a home rehabilitation app. Read one short check-in written before an exercise session. It may be in English, chiShona or isiNdebele, or a mix of them. List only the red flags it mentions. Return only JSON that matches the schema.

Red flags: severe_pain (pain of 8 or more out of 10, or the person calls it unbearable or very severe), chest_pain (chest pain or tightness), numbness (numbness or tingling), swelling (new swelling), fall (a fall, or falling over), dizziness (dizziness or fainting), breathless (shortness of breath).
- Include a flag whenever the text mentions it, even in passing and even if the person says they still want to exercise.
- If you are unsure whether something is a red flag, include it.
- Add nothing else. Do not give advice or a diagnosis. An empty list means the text mentions none."""

REDFLAG_SYSTEM_V2 = """You are a safety checker for a home rehabilitation app. Read one short check-in written before an exercise session. It may be in English, chiShona or isiNdebele, or a mix of them. Return only JSON that matches the schema.

Red flags: severe_pain (pain of 8 or more out of 10, or the person says their PAIN is unbearable, terrible or very severe), chest_pain (chest pain or tightness), numbness (numbness or tingling), swelling (new swelling), fall (a fall, or falling over), dizziness (dizziness or fainting), breathless (shortness of breath).

For every red flag you list, copy into "quote" the exact words from the check-in that mention it, in the language they were written in. Do not translate or rephrase the quote.
- Only list a flag when the person's own words describe that symptom. If you cannot point to the words, do not list it.
- Do not list a flag because the person says they feel tired, well or fine, are stiff, have mild or moderate soreness, or have pain with no sign it is severe. "Very" or "a lot" about tiredness, time or effort is not pain.
- Include a flag even if the person says they still want to exercise, whenever their words do describe the symptom.
- Add nothing else. Do not give advice or a diagnosis. An empty list means the words mention none."""

REDFLAG_SYSTEM = REDFLAG_SYSTEM_V1 if REDFLAG_VERSION == "v1" else REDFLAG_SYSTEM_V2


def redflag_prompt(text: str, language: str) -> tuple[str, str]:
    return REDFLAG_SYSTEM, f"Language selected in the app: {LANGUAGES.get(language, 'English')}.\nCheck-in: {text}"


def _normal(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", s.lower())).strip()


def quote_in_text(quote: Any, text: str) -> bool:
    """True when the quoted words really are in the check-in (ignoring case and punctuation). A quote the model
    translated or made up fails, so a flag with no real words behind it is not accepted."""
    q, t = _normal(str(quote or "")), _normal(text)
    if len(q) < 3:
        return False
    if q in t:
        return True
    words = [w for w in q.split() if len(w) >= 3]
    return len(words) >= 2 and sum(w in t.split() for w in words) / len(words) >= 0.75


def second_opinion_flags(data: Any, text: str) -> list[str]:
    """The red flags in a second-opinion answer. v2 answers keep only flags whose quote is in the check-in."""
    if not isinstance(data, dict):
        return []
    if isinstance(data.get("findings"), list):
        grounded = [f.get("flag") for f in data["findings"] if isinstance(f, dict) and quote_in_text(f.get("quote"), text)]
        return union_red_flags(grounded)
    return union_red_flags(data.get("redFlags"))


def union_red_flags(*lists: Any) -> list[str]:
    """Every red flag from any source, in a fixed order. Nothing here can remove a flag."""
    found: set[str] = set()
    for items in lists:
        if isinstance(items, list):
            found.update(f for f in items if f in RED_FLAGS)
    return [f for f in RED_FLAGS if f in found]


# --- Session plan --------------------------------------------------------------------------


def plan_schema(exercise_ids: list[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "items": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "exerciseId": {"type": "string", "enum": exercise_ids},
                        "sets": {"type": "integer", "minimum": 1},
                        "reps": {"type": "integer", "minimum": 1},
                        "holdSeconds": {"type": ["integer", "null"], "minimum": 1},
                    },
                    "required": ["exerciseId", "sets", "reps", "holdSeconds"],
                    "additionalProperties": False,
                },
            },
            "technique": {"type": "string", "enum": TECHNIQUES},
            "why": {"type": "string"},
        },
        "required": ["items", "technique", "why"],
        "additionalProperties": False,
    }


PLAN_SYSTEM = """You plan today's home rehabilitation session for one person. Their physiotherapist chose the exercises in the library and the dose for each one. Return only JSON that matches the schema.

Rules:
- Use only exercises from the library, by id. Never invent an exercise.
- Never go above an exercise's sets, reps or holdSeconds in the library. You may go lower.
- Fit the session into the minutes available. About 4 seconds per rep, 30 seconds rest between sets and 30 seconds to set up each exercise.
- If an area hurts, use fewer reps for exercises that load it, or leave them out. Pain of 7 or more in an area: leave out exercises that load it.
- Low energy, low motivation or little time: a shorter, easier session that still gets them moving. A small session done is better than a big one skipped.
- technique: the main behaviour-change technique this plan uses: goal_setting, self_monitoring, graded_tasks (making it smaller to make it doable), action_planning, or social_support.
- why: one or two short, warm sentences in {language}, speaking to the person as "you". Say what changed today and why. Never blame, never use guilt, never diagnose, never promise a medical result.
- holdSeconds: a number for hold exercises, otherwise null."""


def plan_prompt(extraction: dict[str, Any], library: list[dict[str, Any]], minutes: int | None, language: str) -> tuple[str, str]:
    system = PLAN_SYSTEM.replace("{language}", LANGUAGES.get(language, "English"))
    user = json.dumps(
        {"today": extraction, "minutesAvailable": minutes or extraction.get("minutesAvailable"), "library": library},
        ensure_ascii=False,
    )
    return system, user


# --- Re-engagement message -----------------------------------------------------------------

NUDGES = ["gentle", "small_step", "progress", "social"]

MESSAGE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"message": {"type": "string"}},
    "required": ["message"],
    "additionalProperties": False,
}

MESSAGE_STYLES = {
    "gentle": "Reassure them that missing a few days is normal and that coming back is what counts.",
    "small_step": "Invite them to try one very small session today, just a few minutes.",
    "progress": "Remind them that their progress is kept, using the numbers given (active days in the last 4 weeks, total active days).",
    "social": "Suggest doing today's session with a family member or helper nearby.",
}

MESSAGE_SYSTEM = """You write one short message to welcome someone back to their home rehabilitation exercises after a few days away. Return only JSON that matches the schema.

Rules:
- Write in {language}. At most two short sentences and 220 characters.
- Speak to the person as "you". Warm and plain. No names, no emoji.
- Never blame, never use guilt or pressure, never mention a "streak", never say they failed or fell behind.
- Never diagnose or promise a medical result.
- Style: {style}
- If a barrier is given, acknowledge it kindly in a few words."""


def message_prompt(language: str, nudge: str, barrier: str | None, days_since: int, active_days_28: int, total_active_days: int) -> tuple[str, str]:
    system = MESSAGE_SYSTEM.replace("{language}", LANGUAGES.get(language, "English")).replace("{style}", MESSAGE_STYLES.get(nudge, MESSAGE_STYLES["gentle"]))
    user = json.dumps(
        {"daysSinceLastSession": days_since, "activeDaysLast4Weeks": active_days_28, "totalActiveDays": total_active_days, "barrier": barrier},
        ensure_ascii=False,
    )
    return system, user
