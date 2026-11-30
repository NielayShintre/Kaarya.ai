"""Deterministic booking engine. The LLM collects details; this module decides.

Every booking passes the PRD Part 9 gate: supported service, covered locality,
complete + certain details, explicit customer confirmation, available slot,
atomic reservation, autonomy mode, and no escalation condition.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.db import IST

REQUIRED = ("service_requested", "customer_name", "customer_phone", "locality", "service_address", "selected_slot")

# Hinglish/English keywords -> seeded service names (exact name match is tried first).
SERVICE_KEYWORDS = {
    "Pipe leakage repair": {"leak", "leakage", "leaking", "pipe", "seepage", "burst", "phat"},
    "Tap installation or replacement": {"tap", "taps", "nal", "nall", "faucet", "tonti", "toti"},
    "Drain blockage": {"drain", "block", "blocked", "blockage", "choke", "choked", "jam", "clog", "clogged", "gutter"},
    "Water pump repair": {"pump", "motor"},
    "Bathroom fittings installation": {"fitting", "fittings", "shower", "commode", "basin", "flush", "toilet"},
}
UNSUPPORTED = {"ac", "electrician", "electric", "wiring", "paint", "painting", "carpenter", "fridge", "geyser", "cleaning"}

RISKS = {
    "gas_hazard": ("gas", "lpg", "cylinder"),
    "flooding": ("flood", "flooding", "paani bhar", "bhar gaya", "burst", "phat gaya", "bahut paani", "overflow"),
    "complaint": ("complaint", "shikayat", "refund", "dispute", "kharab kaam", "bad service", "paisa wapas"),
    "human_request": ("human", "insaan", "owner se", "manager", "kisi se baat", "real person", "malik"),
}
HARD_ESCALATIONS = ("gas_hazard", "complaint", "human_request")

FieldName = Literal["service_requested", "problem_description", "customer_name", "customer_phone", "locality",
                    "service_address", "preferred_date", "preferred_time_window", "selected_slot"]


class ConversationState(BaseModel):
    """PRD 8.1 structured state, preserved across turns (stored in conversations.structured_state)."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    intent: Literal["book_service", "check_status", "complaint", "human_help", "other"] = "book_service"
    language: Literal["hindi", "hinglish", "english", "marathi", "other"] = "hinglish"
    service_requested: str | None = Field(None, max_length=120)
    problem_description: str | None = Field(None, max_length=1000)
    customer_name: str | None = Field(None, min_length=2, max_length=80)
    customer_phone: str | None = None
    locality: str | None = Field(None, max_length=120)
    service_address: str | None = Field(None, max_length=300)
    preferred_date: date | None = None
    preferred_time_window: Literal["morning", "afternoon", "evening", "any"] | None = None
    selected_slot: datetime | None = None
    urgency: Literal["normal", "high", "emergency"] = "normal"
    customer_confirmed: bool = False
    uncertain_fields: list[FieldName] = []

    @field_validator("customer_phone")
    @classmethod
    def _phone(cls, v: str | None) -> str | None:
        if v is None:
            return v
        d = re.sub(r"\D", "", v)
        d = d[2:] if len(d) == 12 and d.startswith("91") else d[1:] if len(d) == 11 and d.startswith("0") else d
        if not re.fullmatch(r"[6-9]\d{9}", d):
            raise ValueError("Indian mobile number must have 10 digits starting with 6-9")
        return "+91" + d

    @field_validator("selected_slot")
    @classmethod
    def _aware(cls, v: datetime | None) -> datetime | None:
        if v is not None and v.tzinfo is None:
            return v.replace(tzinfo=IST)  # spoken times are IST
        return v

    @property
    def missing_fields(self) -> list[str]:
        return [f for f in REQUIRED if getattr(self, f) in (None, "")]


def _words(text: str | None) -> str:
    return " " + " ".join(re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).split()) + " "


def match_service(text: str | None, services: list[dict]) -> dict | None:
    t = _words(text)
    if t.strip() == "":
        return None
    for s in services:
        if s["name"].lower() in t:
            return s
    by_name = {s["name"]: s for s in services}
    scores = {n: sum(f" {k} " in t for k in kws) for n, kws in SERVICE_KEYWORDS.items() if n in by_name}
    best = max(scores, key=scores.get, default=None)  # type: ignore[arg-type]
    if best and scores[best] and not any(f" {u} " in t for u in UNSUPPORTED):
        return by_name[best]
    return None


def detect_risks(*texts: str | None) -> list[str]:
    t = _words(" ".join(x or "" for x in texts))
    return [r for r, kws in RISKS.items() if any(f" {k} " in t for k in kws)]


ADVICE = {
    "gas_hazard": "Gas leak ho toh turant gas supply band karein, khidkiyan kholein aur 1906 (LPG emergency) ya 112 par call karein. Humne owner ko alert kar diya hai.",
    "complaint": "Main aapki baat owner tak pahuncha rahi hoon, woh aapse jaldi sampark karenge.",
    "human_request": "Main owner ko inform kar rahi hoon, woh aapko call karenge.",
    "unsupported_service": "Yeh service hum abhi provide nahi karte. Owner ko bata diya hai.",
    "out_of_area": "Yeh area abhi hamare service area mein nahi hai. Owner ko bata diya hai.",
    "urgent": "Situation urgent lag rahi hai, owner ko turant alert kiya hai. Arrival time owner confirm karenge.",
    "no_availability": "Is din koi technician free nahi hai. Owner aapse sampark karke time fix karenge.",
}


def request_owner_review(store, state: ConversationState, reason: str, conversation_id: str | None = None,
                         channel: str = "web_voice") -> dict:
    """Escalation = conversation marked 'escalated' with reason; the dashboard Attention Queue reads these."""
    cid = store.save_conversation(conversation_id, {**state.model_dump(mode="json"), "escalation_reason": reason},
                                  status="escalated", channel=channel)
    return {"outcome": "escalated", "reason": reason, "conversation_id": cid,
            "customer_message_hint": ADVICE.get(reason, ADVICE["human_request"])}


def confirm_booking(store, state: ConversationState, conversation_id: str | None = None,
                    channel: str = "web_voice", now: datetime | None = None) -> dict:
    services = store.services()
    risks = detect_risks(state.problem_description, state.service_requested)
    esc = lambda reason: request_owner_review(store, state, reason, conversation_id, channel)  # noqa: E731

    if hard := next((r for r in HARD_ESCALATIONS if r in risks), None):
        return esc(hard)
    if state.intent in ("complaint", "human_help"):
        return esc("complaint" if state.intent == "complaint" else "human_request")
    svc = match_service(state.service_requested, services) or match_service(state.problem_description, services)
    if (state.service_requested or state.problem_description) and not svc:
        return esc("unsupported_service")
    area = store.resolve_area(state.locality)
    if state.locality and not area:
        return esc("out_of_area")
    if state.missing_fields:
        return {"outcome": "needs_info", "missing_fields": state.missing_fields}
    if state.uncertain_fields:
        return {"outcome": "needs_confirmation", "fields": state.uncertain_fields}
    if not state.customer_confirmed:
        return {"outcome": "needs_confirmation", "fields": ["customer_confirmed"]}

    urgent = "flooding" in risks or state.urgency != "normal"
    if urgent and store.business()["autonomy_mode"] != "autonomous":
        return esc("urgent")

    assert state.selected_slot and svc and area
    slot = state.selected_slot
    day = slot.astimezone(IST).date()
    open_slots = store.available_slots(svc["id"], day, now=now)
    if slot not in [datetime.fromisoformat(s) for s in open_slots]:
        if not open_slots:
            nxt = store.available_slots(svc["id"], day + timedelta(days=1), now=now)[:3]
            if not nxt:
                return esc("no_availability")
            return {"outcome": "unavailable", "reason": "slot_unavailable", "alternatives": nxt}
        return {"outcome": "unavailable", "reason": "slot_unavailable", "alternatives": open_slots[:3]}

    cid = store.save_conversation(conversation_id, state.model_dump(mode="json"), status="active", channel=channel)
    r = store.create_booking(service_id=svc["id"], start=slot, customer_name=state.customer_name,
                             customer_phone=state.customer_phone, locality=area["locality_name"],
                             address=state.service_address or "", issue=state.problem_description or "",
                             source="web_text" if channel == "web_text" else "web_voice", conversation_id=cid)
    if not r.get("ok"):
        return {"outcome": "unavailable", "reason": r.get("reason"), "alternatives": r.get("alternatives", [])}
    store.save_conversation(cid, {**state.model_dump(mode="json"), "job_id": r["job_id"]}, status="completed", channel=channel)
    return {"outcome": "booked" if r["status"] == "assigned" else "pending_review", "job_id": r["job_id"],
            "status": r["status"], "public_token": r["public_token"], "conversation_id": cid,
            "service_name": svc["name"], "locality": area["locality_name"],
            "scheduled_start": slot.astimezone(IST).isoformat(), "urgent": urgent}
