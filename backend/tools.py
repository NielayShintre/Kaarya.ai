"""The 11 PRD agent tools as protected HTTP endpoints (X-Kaarya-Agent-Secret).

The LiveKit agent calls these; the model can request operations but only the
backend decides outcomes. Responses never include other customers' data.
"""
from __future__ import annotations

import secrets
from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from backend.config import Settings, get_settings
from backend.conversation import TextTurnIn, handle_text_turn
from backend.db import IST, get_store
from backend.engine import ConversationState, confirm_booking, match_service, request_owner_review


def require_agent_secret(x_kaarya_agent_secret: str | None = Header(default=None)) -> None:
    expected = get_settings().kaarya_agent_shared_secret
    if expected is None or not Settings._has_secret(expected):
        raise HTTPException(503, "Key not set: KAARYA_AGENT_SHARED_SECRET")
    if not x_kaarya_agent_secret or not secrets.compare_digest(x_kaarya_agent_secret, expected.get_secret_value()):
        raise HTTPException(401, "Invalid agent secret")


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class AreaIn(_In):
    text: str = Field(min_length=1, max_length=200)


class SlotsIn(_In):
    service: str = Field(min_length=1, max_length=200)
    date: date
    window: Literal["morning", "afternoon", "evening", "any"] | None = None


class TechIn(_In):
    service: str = Field(min_length=1, max_length=200)
    start: datetime


class StateIn(_In):
    conversation_id: str | None = None
    channel: Literal["web_voice", "web_text"] = "web_voice"
    status: Literal["active", "completed", "escalated", "abandoned"] = "active"
    livekit_room_name: str | None = None
    ended_at: datetime | None = None
    state: ConversationState


class MessageIn(_In):
    conversation_id: str = Field(min_length=1, max_length=120)
    speaker: Literal["customer", "agent", "system"]
    transcript: str = Field(min_length=1, max_length=4000)
    source: Literal["voice_transcript", "text_fallback"] = "voice_transcript"


class ReviewIn(StateIn):
    reason: Literal["unsupported_service", "out_of_area", "no_availability", "special_appointment", "uncertain_details",
                    "complaint", "dispute", "human_request", "urgent", "gas_hazard", "scheduling_conflict"]


class AssignIn(_In):
    job_id: str
    technician_id: str


class StatusIn(_In):
    status: Literal["confirmed", "assigned", "in_progress", "completed", "cancelled"]


router = APIRouter(prefix="/api/agent", tags=["agent-tools"], dependencies=[Depends(require_agent_secret)])


def _service_or_404(store, text: str) -> dict:
    svc = match_service(text, store.services())
    if not svc:
        raise HTTPException(404, {"outcome": "escalate", "reason": "unsupported_service"})
    return svc


@router.get("/business")  # get_business_configuration
def get_business_configuration(store=Depends(get_store)):
    b = store.business()
    now_ist = datetime.now(IST)
    return {"name": b["name"], "timezone": b["timezone"], "operating_hours": store._hours(),
            "autonomy_mode": b["autonomy_mode"], "services": store.services(),
            "areas": [a["locality_name"] for a in store.areas()],
            "today_ist": now_ist.date().isoformat(), "weekday": now_ist.strftime("%A")}


@router.get("/services")  # get_supported_services
def get_supported_services(store=Depends(get_store)):
    return store.services()


@router.post("/service-area")  # check_service_area
def check_service_area(body: AreaIn, store=Depends(get_store)):
    a = store.resolve_area(body.text)
    return {"covered": bool(a), "locality": a["locality_name"] if a else None,
            "covered_areas": None if a else [x["locality_name"] for x in store.areas()]}


@router.post("/slots")  # get_available_slots
def get_available_slots(body: SlotsIn, store=Depends(get_store)):
    svc = _service_or_404(store, body.service)
    window = None if body.window == "any" else body.window
    return {"service": svc["name"], "date": body.date.isoformat(),
            "slots": store.available_slots(svc["id"], body.date, window=window)}


@router.post("/technicians")  # find_eligible_technicians
def find_eligible_technicians(body: TechIn, store=Depends(get_store)):
    from datetime import timedelta
    svc = _service_or_404(store, body.service)
    start = body.start if body.start.tzinfo else body.start.replace(tzinfo=IST)
    techs = store.eligible(svc["id"], start, start + timedelta(minutes=svc["duration_minutes"]))
    return {"count": len(techs), "technicians": [{"id": t["id"], "first_name": t["name"].split()[0]} for t in techs]}


@router.post("/conversation")  # create_or_update_pending_job (draft state, before confirmation)
def create_or_update_pending_job(body: StateIn, store=Depends(get_store)):
    ended = body.ended_at.isoformat() if body.ended_at else None
    cid = store.save_conversation(
        body.conversation_id, body.state.model_dump(mode="json"),
        status=body.status, channel=body.channel,
        livekit_room_name=body.livekit_room_name, ended_at=ended,
    )
    return {"conversation_id": cid, "missing_fields": body.state.missing_fields}


@router.post("/messages")  # append voice_transcript or text_fallback message
def add_conversation_message(body: MessageIn, store=Depends(get_store)):
    store.add_message(body.conversation_id, body.speaker, body.transcript, source=body.source)
    return {"ok": True}


@router.post("/confirm")  # confirm_booking
def confirm(body: StateIn, store=Depends(get_store)):
    return confirm_booking(store, body.state, body.conversation_id, body.channel)


@router.post("/assign")  # assign_technician
def assign_technician(body: AssignIn, store=Depends(get_store)):
    return store.assign(body.job_id, body.technician_id, actor="agent")


@router.post("/review")  # request_owner_review
def owner_review(body: ReviewIn, store=Depends(get_store)):
    return request_owner_review(store, body.state, body.reason, body.conversation_id, body.channel)


@router.get("/jobs/{job_id}")  # get_job_status
def get_job_status(job_id: str, store=Depends(get_store)):
    j = store.job_status(job_id)
    if not j:
        raise HTTPException(404, "Job not found")
    return {**{k: v for k, v in j.items() if k != "technician_name"},
            "technician_first_name": (j["technician_name"] or "").split(" ")[0] or None}


@router.post("/jobs/{job_id}/status")  # update_job_status
def update_job_status(job_id: str, body: StatusIn, store=Depends(get_store)):
    return store.transition(job_id, body.status, actor="agent")


public_router = APIRouter(prefix="/api", tags=["public"])


@public_router.post("/conversation/text-turn")  # unified text fallback sharing ConversationState & engine
async def conversation_text_turn(body: TextTurnIn, store=Depends(get_store)):
    return await handle_text_turn(store, get_settings(), body)


@public_router.get("/booking/{token}")  # customer confirmation page; scoped fields only
def public_booking(token: str, store=Depends(get_store)):
    b = store.public_booking(token)
    if not b:
        raise HTTPException(404, "Booking not found")
    return b
