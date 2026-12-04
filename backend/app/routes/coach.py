"""Adaptive coach endpoints (SPEC §17). The answers are proposals: the browser validates them."""

import os
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Annotated, Any, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlmodel import Session, col, select

from .. import coach
from ..db import get_db
from ..models import CoachEvent, Patient

router = APIRouter(prefix="/coach", tags=["coach"])

Language = Literal["en", "sn", "nd"]
BodyArea = Literal["neck", "shoulder", "elbow", "wrist", "back", "hip", "knee", "ankle", "other"]
Barrier = Literal["pain", "time", "motivation", "forgot", "space", "other"]
RedFlag = Literal["severe_pain", "chest_pain", "numbness", "swelling", "fall", "dizziness", "breathless"]


class ExtractIn(BaseModel):
    patient_id: Optional[str] = Field(None, max_length=64)
    text: str = Field(min_length=1, max_length=500)
    language: Language = "en"


class ExtractionIn(BaseModel):
    painLevel: Optional[int] = Field(None, ge=0, le=10)
    bodyAreas: list[BodyArea] = Field(default_factory=list, max_length=9)
    symptoms: list[Annotated[str, Field(max_length=60)]] = Field(default_factory=list, max_length=8)
    energy: Optional[Literal["low", "ok", "high"]] = None
    minutesAvailable: Optional[int] = Field(None, ge=1, le=180)
    barriers: list[Barrier] = Field(default_factory=list, max_length=6)
    redFlags: list[RedFlag] = Field(default_factory=list, max_length=7)


class LibraryItemIn(BaseModel):
    id: str = Field(max_length=64, pattern=r"^[a-z0-9_]+$")
    name: str = Field(max_length=80)
    region: str = Field(max_length=20)
    kind: Literal["reps", "hold", "guided"]
    sets: int = Field(ge=1, le=10)
    reps: int = Field(ge=1, le=50)
    holdSeconds: Optional[int] = Field(None, ge=1, le=300)


class PlanIn(BaseModel):
    patient_id: Optional[str] = Field(None, max_length=64)
    language: Language = "en"
    extraction: ExtractionIn
    library: list[LibraryItemIn] = Field(min_length=1, max_length=20)
    minutes_available: Optional[int] = Field(None, ge=1, le=180)


def _log(
    db: Session, kind: str, patient_id: Optional[str], started: float, inp: Any, out: Any,
    call: Optional[coach.ModelCall], error: Optional[str], prompt_id: Optional[str] = None,
) -> None:
    db.add(
        CoachEvent(
            id=str(uuid.uuid4()),
            patient_id=patient_id,
            kind=kind,
            model=call.model if call else None,
            provider=call.provider if call else coach.provider(),
            prompt_id=call.prompt_id if call else prompt_id,
            prompt_version=call.prompt_version if call else (coach.PROMPTS.get(prompt_id or "") if prompt_id else None),
            cost_usd=call.cost_usd if call else None,
            ok=error is None,
            latency_ms=int((time.monotonic() - started) * 1000),
            input_json=inp,
            output_json=out,
            error=error,
        )
    )
    db.commit()


class MessageIn(BaseModel):
    patient_id: Optional[str] = Field(None, max_length=64)
    language: Language = "en"
    nudge: Literal["gentle", "small_step", "progress", "social"] = "gentle"
    barrier: Optional[Barrier] = None
    days_since: int = Field(ge=0, le=3650)
    active_days_28: int = Field(0, ge=0, le=28)
    total_active_days: int = Field(0, ge=0, le=100000)


@router.post("/message")
def message(body: MessageIn, db: Session = Depends(get_db)) -> dict[str, Any]:
    """A short, blame-free welcome-back message. The browser checks its length and falls back to a
    translated template when the model is unavailable."""
    _check_allowed(db, body.patient_id)
    started = time.monotonic()
    system, user = coach.message_prompt(body.language, body.nudge, body.barrier, body.days_since, body.active_days_28, body.total_active_days)
    inp = body.model_dump(exclude={"patient_id"})
    try:
        result = coach.call("fast", system, user, "comeback_message", coach.MESSAGE_SCHEMA)
    except coach.CoachUnavailable as exc:
        _log(db, "message", body.patient_id, started, inp, None, None, str(exc), "comeback_message")
        raise _unavailable(str(exc)) from exc
    _log(db, "message", body.patient_id, started, inp, result.data, result, None)
    out = result.data
    return {"message": out.get("message", "") if isinstance(out, dict) else "", "model": result.model, "meta": result.meta()}


@router.get("/status")
def status(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Whether the model is configured and how the last call went. Makes no model call and never
    reveals the key, so it is safe to leave public; the app can use it to say AI is available."""
    last = db.exec(select(CoachEvent).order_by(col(CoachEvent.created_at).desc()).limit(1)).first()
    return {
        "configured": coach.configured(),
        "provider": coach.provider(),
        "models": coach.models(),
        "tasks": {task: coach.models(task) for task in coach.TASKS},
        "prompts": coach.PROMPTS,
        "second_opinion": _second_opinion_on(),
        "last_call": None
        if last is None
        else {
            "kind": last.kind, "ok": last.ok, "model": last.model, "provider": last.provider,
            "prompt": last.prompt_id, "at": last.created_at, "error": last.error,
        },
    }


@router.get("/models")
def available(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Which models the key can list, next to the ones each task is set to use, so a model the key is
    not allowed to call (HTTP 403) is easy to spot. Ids only: no key, no account detail."""
    listed = coach.available_models()
    tasks = {task: coach.models(task) for task in coach.TASKS}
    return {
        "provider": coach.provider(),
        "listed": listed,
        "tasks": {t: [{"model": m, "listed": (m in listed) if listed is not None else None} for m in ms] for t, ms in tasks.items()},
    }


def _check_allowed(db: Session, patient_id: Optional[str]) -> None:
    """A physiotherapist can switch the AI coach off for a patient; then no model is called."""
    if patient_id:
        patient = db.get(Patient, patient_id)
        if patient and patient.coach_ai_allowed is False:
            raise HTTPException(403, {"error": "The AI coach is turned off for this patient", "fallback": "rules"})


@router.get("/events")
def list_events(patient_id: str, limit: int = 20, db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    """The audit log for one patient, newest first, for the clinician (SPEC §17.3)."""
    rows = db.exec(
        select(CoachEvent).where(CoachEvent.patient_id == patient_id).order_by(col(CoachEvent.created_at).desc()).limit(max(1, min(limit, 50)))
    ).all()
    return [
        {
            "id": e.id,
            "kind": e.kind,
            "created_at": e.created_at.isoformat().replace("+00:00", "Z") if e.created_at.tzinfo else e.created_at.isoformat() + "Z",
            "model": e.model,
            "provider": e.provider,
            "prompt": {"id": e.prompt_id, "version": e.prompt_version} if e.prompt_id else None,
            "cost_usd": e.cost_usd,
            "ok": e.ok,
            "latency_ms": e.latency_ms,
            "input": e.input_json,
            "output": e.output_json,
            "error": e.error,
        }
        for e in rows
    ]


def _unavailable(reason: str) -> HTTPException:
    return HTTPException(503, {"error": "The coach model is unavailable", "reason": reason, "fallback": "rules"})


def _second_opinion_on() -> bool:
    return os.environ.get("COACH_SECOND_OPINION", "1") != "0"


# The reading of a check-in with no information in it, used when only the second opinion answered.
_EMPTY_EXTRACTION: dict[str, Any] = {
    "painLevel": None, "bodyAreas": [], "symptoms": [], "energy": None,
    "minutesAvailable": None, "barriers": [], "redFlags": [],
}


@router.post("/extract")
def extract(body: ExtractIn, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Read a check-in, and ask a second, different model to list red flags only (SPEC §17.14).

    Red flags from either model are united: a flag can be added here, never cleared. The browser
    unites them again with its own plain-code rules before it decides anything.
    """
    _check_allowed(db, body.patient_id)
    started = time.monotonic()
    text = coach.redact(body.text)
    system, user = coach.extraction_prompt(text, body.language)
    inp = {"text": text, "language": body.language}
    r_system, r_user = coach.redflag_prompt(text, body.language)

    def read() -> coach.ModelCall:
        return coach.call("fast", system, user, "checkin_extraction", coach.EXTRACTION_SCHEMA)

    def second() -> coach.ModelCall:
        # A different model from the one that reads the check-in.
        return coach.call("safety", r_system, r_user, "redflag_second_opinion", coach.REDFLAG_SCHEMA, exclude=set(coach.models("fast")[:1]))

    main: Optional[coach.ModelCall] = None
    main_error: Optional[str] = None
    other: Optional[coach.ModelCall] = None
    other_error: Optional[str] = None
    with ThreadPoolExecutor(max_workers=2) as pool:
        f_main = pool.submit(read)
        f_other = pool.submit(second) if _second_opinion_on() else None
        try:
            main = f_main.result()
        except coach.CoachUnavailable as exc:
            main_error = str(exc)
        if f_other is not None:
            try:
                other = f_other.result()
            except coach.CoachUnavailable as exc:
                other_error = str(exc)

    if main is not None:
        _log(db, "extract", body.patient_id, started, inp, main.data, main, None)
    else:
        _log(db, "extract", body.patient_id, started, inp, None, None, main_error, "checkin_extraction")
    if f_other is not None:
        if other is not None:
            _log(db, "redflag_check", body.patient_id, started, inp, other.data, other, None)
        else:
            _log(db, "redflag_check", body.patient_id, started, inp, None, None, other_error, "redflag_second_opinion")

    other_flags = coach.union_red_flags(other.data.get("redFlags") if other is not None and isinstance(other.data, dict) else [])
    if main is None:
        if other_flags:
            # The reading failed but the second opinion found a red flag: that still stops the plan.
            extraction = {**_EMPTY_EXTRACTION, "redFlags": other_flags}
            assert other is not None
            return {"extraction": extraction, "model": other.model, "meta": other.meta(), "degraded": True,
                    "second_opinion": {"ok": True, "model": other.model, "flags": other_flags, "added": other_flags, "cost_usd": other.cost_usd}}
        raise _unavailable(main_error or "no model answered")

    extraction = dict(main.data) if isinstance(main.data, dict) else dict(_EMPTY_EXTRACTION)
    first_flags = coach.union_red_flags(extraction.get("redFlags"))
    extraction["redFlags"] = coach.union_red_flags(first_flags, other_flags)
    second_info: dict[str, Any]
    if f_other is None:
        second_info = {"ok": False, "reason": "off"}
    elif other is None:
        second_info = {"ok": False, "reason": other_error}
    else:
        second_info = {
            "ok": True, "model": other.model, "provider": other.provider, "flags": other_flags,
            "added": [f for f in other_flags if f not in first_flags], "cost_usd": other.cost_usd,
        }
    return {"extraction": extraction, "model": main.model, "meta": main.meta(), "second_opinion": second_info}


@router.post("/plan")
def plan(body: PlanIn, db: Session = Depends(get_db)) -> dict[str, Any]:
    # Defence in depth: the browser never asks for a plan after a red flag, and neither does this.
    if body.extraction.redFlags:
        raise HTTPException(409, {"error": "A red flag was reported; no plan is made", "red_flag": True})
    _check_allowed(db, body.patient_id)
    started = time.monotonic()
    extraction = body.extraction.model_dump()
    library = [item.model_dump(exclude_none=True) for item in body.library]
    ids = sorted({item["id"] for item in library})
    system, user = coach.plan_prompt(extraction, library, body.minutes_available, body.language)
    inp = {"extraction": extraction, "library_ids": ids, "minutes_available": body.minutes_available, "language": body.language}
    try:
        result = coach.call("plan", system, user, "session_plan", coach.plan_schema(ids))
    except coach.CoachUnavailable as exc:
        _log(db, "plan", body.patient_id, started, inp, None, None, str(exc), "session_plan")
        raise _unavailable(str(exc)) from exc
    _log(db, "plan", body.patient_id, started, inp, result.data, result, None)
    return {"plan": result.data, "model": result.model, "meta": result.meta()}
