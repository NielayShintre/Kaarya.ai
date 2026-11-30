"""Unified Hinglish/English text-turn handler sharing ConversationState & engine.py."""
from __future__ import annotations

import asyncio
import json
import logging
import re
from datetime import date, datetime, time, timedelta
from typing import Any

import httpx
from google import genai
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from backend.config import Settings
from backend.db import IST
from backend.engine import (
    UNSUPPORTED,
    ConversationState,
    _words,
    confirm_booking,
    detect_risks,
    match_service,
    request_owner_review,
)

logger = logging.getLogger("kaarya.conversation")

OUT_OF_AREA = {
    "pune", "delhi", "thane", "navi mumbai", "vashi", "dadar", "powai", "borivali", "malad",
    "kandivali", "kurla", "colaba", "bandra east", "chembur", "ghatkopar", "mulund", "mira road",
    "virar", "noida", "gurgaon", "bengaluru", "bangalore", "hyderabad", "kharghar",
    "worli", "lower parel", "parel", "mahim", "santacruz", "khar", "byculla", "sion",
    "matunga", "malabar hill", "nariman point", "fort", "churchgate", "jogeshwari",
    "dahisar", "bhandup", "vikhroli",
}
ADDRESS_HINTS = {"flat", "bldg", "building", "road", "rd", "street", "society", "apt", "wing", "floor", "gali", "nagar", "near", "opp", "chawl", "lane", "marg"}
CONFIRM_WORDS = {"haan", "han", "ha", "yes", "confirm", "kar do", "kardo", "book", "theek hai", "ok", "done", "zaroor", "bilkul", "sahi hai"}
NEGATE_WORDS = {"nahi", "na", "no", "cancel", "badlo", "change", "mat", "ruko", "wait", "galat"}


class TextTurnIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    conversation_id: str | None = None
    message: str = Field(min_length=1, max_length=1000)
    selected_slot: datetime | None = None


def _fmt_slot(iso: str) -> str:
    return datetime.fromisoformat(iso).astimezone(IST).strftime("%d %b, %I:%M %p")


async def _llm_extract(settings: Settings, message: str, state: ConversationState, history: list[dict], today: date) -> dict | None:
    """Optional Gemini structured field extraction (OpenRouter primary -> Google direct fallback)."""
    prompt = (
        f"Today IST: {today.isoformat()} ({today.strftime('%A')}).\n"
        f"Current JSON state: {state.model_dump_json()}\n"
        f"Recent turns: {json.dumps(history[-4:])}\n"
        f"Customer message: {message!r}\n"
        "Return ONLY valid JSON with any newly provided or corrected keys from ConversationState "
        "(intent, language, service_requested, problem_description, customer_name, customer_phone, "
        "locality, service_address, preferred_date YYYY-MM-DD, preferred_time_window morning|afternoon|evening|any, "
        "selected_slot ISO-8601 +05:30, urgency normal|high|emergency). Use null or omit unknown fields."
    )
    try:
        if settings.openrouter_configured and settings.openrouter_api_key is not None:
            or_body: dict[str, Any] = {
                "model": settings.resolved_openrouter_gemini_model,
                "messages": [{"role": "user", "content": prompt}],
                "response_format": {"type": "json_object"},
                "temperature": 0.1,
                "max_tokens": 260,
            }
            if settings.gemini_reasoning_effort is not None:
                or_body["reasoning"] = {"effort": settings.gemini_reasoning_effort}
            async with httpx.AsyncClient(timeout=15.0) as client:
                r = await client.post(
                    "https://openrouter.ai/api/v1/chat/completions",
                    headers={"Authorization": f"Bearer {settings.openrouter_api_key.get_secret_value()}"},
                    json=or_body,
                )
            if r.status_code == 200:
                txt = r.json()["choices"][0]["message"]["content"] or ""
                if m := re.search(r"\{.*\}", txt, re.S):
                    return json.loads(m.group(0))
        elif settings.gemini_configured and settings.gemini_api_key is not None:
            client = genai.Client(api_key=settings.gemini_api_key.get_secret_value())
            resp = client.models.generate_content(model=settings.resolved_direct_gemini_model, contents=prompt)
            m = re.search(r"\{.*\}", resp.text or "", re.S)
            if m:
                return json.loads(m.group(0))
    except Exception as exc:
        logger.debug("Text-turn Gemini extraction skipped (%s)", type(exc).__name__)
    return None


def _extract_time_slot(message: str, offered: list[str], pref_date: date | None, today: date) -> datetime | None:
    if iso := re.search(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2})?(?:\+05:30)?", message):
        dt = datetime.fromisoformat(iso.group(0))
        return dt if dt.tzinfo else dt.replace(tzinfo=IST)
    m = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm|baje)\b", message.lower())
    if not m:
        return None
    h, mins, mer = int(m.group(1)), int(m.group(2) or 0), m.group(3)
    if mer == "pm" and h < 12:
        h += 12
    elif mer == "baje" and 1 <= h <= 7:
        h += 12
    if not (0 <= h <= 23 and mins in (0, 30)):
        return None
    for s in offered:
        d = datetime.fromisoformat(s).astimezone(IST)
        if d.hour == h and d.minute == mins:
            return d
    return datetime.combine(pref_date or today, time(h, mins), IST)


def _slots_for(store, service_id: str, pref_date: date | None, window: str | None, now: datetime) -> list[str]:
    win = None if window == "any" else window
    start_day = pref_date or now.date()
    slots = store.available_slots(service_id, start_day, now=now, window=win)
    if not slots and pref_date is None:
        slots = store.available_slots(service_id, start_day + timedelta(days=1), now=now, window=win)
    if not slots and win:
        slots = store.available_slots(service_id, start_day, now=now, window=None)
    return slots[:6]


def _reply_for_missing(missing: list[str], slots: list[str], svc_name: str | None, locality: str | None) -> str:
    nxt = missing[0]
    if nxt == "service_requested":
        return "Bataiye, plumbing mein aapko kis tarah ki problem aa rahi hai (jaise pipe leak, tap, drain, ya water pump)?"
    if nxt == "locality":
        return f"Samajh gayi ({svc_name}). Aap Mumbai ke kis area mein rehte hain?"
    if nxt == "service_address":
        return f"Theek hai, {locality} hamare service area mein hai. Apna poora flat aur building address bata dijiye."
    if nxt == "customer_name":
        return "Shukriya. Booking ke liye aapka poora naam kya hai?"
    if nxt == "customer_phone":
        return "Aapka 10-digit mobile number bata dijiye."
    if slots:
        opts = ", ".join(_fmt_slot(s) for s in slots[:3])
        return f"Yeh slots available hain: {opts}. Inmein se kaunsa time sahi rahega?"
    return "Aap kis din aur kis samay (9 AM se 7 PM IST ke beech) plumber chahenge?"


async def handle_text_turn(store, settings: Settings, payload: TextTurnIn, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(IST)
    today = now.date()

    def _prepare():
        conv = store.get_conversation(payload.conversation_id)
        raw_state = dict(conv["structured_state"]) if conv else {}
        awaiting = bool(raw_state.pop("awaiting_confirmation", False))
        offered = list(raw_state.pop("offered_slots", []))
        raw_state.pop("job_id", None)
        raw_state.pop("escalation_reason", None)
        state = ConversationState(**{k: v for k, v in raw_state.items() if k in ConversationState.model_fields})
        cid = store.save_conversation(
            payload.conversation_id,
            {**state.model_dump(mode="json"), "awaiting_confirmation": awaiting, "offered_slots": offered},
            channel="web_text",
        )
        store.add_message(cid, "customer", payload.message, source="text_fallback")
        history = store.messages(cid) if settings.llm_configured else []
        return cid, state, awaiting, offered, store.services(), history

    cid, state, awaiting, offered, services, history = await asyncio.to_thread(_prepare)

    llm_used = False
    extracted = await _llm_extract(settings, payload.message, state, history, today) if settings.llm_configured else None
    if extracted:
        llm_used = True

    def _finish() -> dict[str, Any]:
        nonlocal state, awaiting
        msg, w = payload.message, _words(payload.message)
        if extracted:
            for k, v in extracted.items():
                if k in ConversationState.model_fields and v not in (None, "") and k != "customer_confirmed":
                    try:
                        state = ConversationState(**state.model_copy(update={k: v}).model_dump())
                    except ValidationError:
                        pass
        return _process_text_turn_sync(store, cid, state, awaiting, offered, services, msg, w, payload, now, today, llm_used)

    return await asyncio.to_thread(_finish)


def _process_text_turn_sync(store, cid, state, awaiting, offered, services, msg, w, payload, now, today, llm_used):

    matched_something = False
    if svc := match_service(msg, services):
        state = state.model_copy(update={"service_requested": svc["name"], "problem_description": state.problem_description or msg, "customer_confirmed": False})
        matched_something = True
    elif any(f" {u} " in w for u in UNSUPPORTED) and not state.service_requested:
        state = state.model_copy(update={"service_requested": msg, "problem_description": msg})

    if area := store.resolve_area(msg):
        if state.locality != area["locality_name"]:
            state = state.model_copy(update={"locality": area["locality_name"], "customer_confirmed": False})
        matched_something = True
    elif any(f" {oa} " in w for oa in OUT_OF_AREA):
        state = state.model_copy(update={"locality": msg})
        matched_something = True

    if ph := re.search(r"(?:\+?91[\s-]?)?([6-9]\d{4}[\s-]?\d{5})\b", msg):
        state = state.model_copy(update={"customer_phone": ph.group(1), "customer_confirmed": False})
        matched_something = True

    if any(k in w for k in (" aaj ", " today ")):
        state = state.model_copy(update={"preferred_date": today})
        matched_something = True
    elif any(k in w for k in (" kal ", " tomorrow ")):
        state = state.model_copy(update={"preferred_date": today + timedelta(days=1)})
        matched_something = True
    elif " parso " in w:
        state = state.model_copy(update={"preferred_date": today + timedelta(days=2)})
        matched_something = True
    elif d_m := re.search(r"\b(\d{4}-\d{2}-\d{2})\b", msg):
        state = state.model_copy(update={"preferred_date": date.fromisoformat(d_m.group(1))})
        matched_something = True

    for win, kws in (("morning", (" subah ", " morning ")), ("afternoon", (" dopahar ", " afternoon ")), ("evening", (" shaam ", " evening "))):
        if any(k in w for k in kws):
            state = state.model_copy(update={"preferred_time_window": win})
            matched_something = True

    chosen = payload.selected_slot or _extract_time_slot(msg, offered, state.preferred_date, today)
    if chosen is not None:
        if chosen.tzinfo is None:
            chosen = chosen.replace(tzinfo=IST)
        state = state.model_copy(update={"selected_slot": chosen, "customer_confirmed": False})
        awaiting = False
        matched_something = True

    if m_name := re.search(r"(?:mera naam|my name is|main)\s+([a-zA-Z ]{2,40}?)(?:\s+hai|\s+hoon|\s+bol|[,.]|$)", msg, re.I):
        state = state.model_copy(update={"customer_name": m_name.group(1).strip()})
        matched_something = True

    # Context-aware capture for address/name or out-of-area short replies
    nxt_before = state.missing_fields[0] if state.missing_fields else None
    if not awaiting and not state.service_address and (
        (nxt_before == "service_address" and not ph)
        or (any(f" {h} " in w for h in ADDRESS_HINTS) and not ph)
    ):
        state = state.model_copy(update={"service_address": msg, "customer_confirmed": False})
        matched_something = True
    if not matched_something and not awaiting:
        if nxt_before == "locality" and not state.locality:
            if m_loc := re.search(r"\b(?:main|hum)\s+([a-zA-Z][a-zA-Z ]{1,24}?)\s+mein\b", msg, re.I):
                state = state.model_copy(update={"locality": m_loc.group(1).strip()})
            elif m_loc := re.search(r"\b([a-zA-Z][a-zA-Z ]{1,24}?)\s+mein\b", msg, re.I):
                state = state.model_copy(update={"locality": m_loc.group(1).strip()})
            elif len(msg.split()) <= 6 and not re.search(r"\d", msg):
                state = state.model_copy(update={"locality": msg})
        elif nxt_before == "customer_name" and 2 <= len(msg) <= 60 and not re.search(r"\d", msg):
            state = state.model_copy(update={"customer_name": msg})
        elif nxt_before == "customer_phone" and re.search(r"\d{4,}", msg):
            reply = "Kripya apna sahi 10-digit Indian mobile number batayein (jaise 98200 12345)."
            store.add_message(cid, "agent", reply, source="text_fallback")
            return {"conversation_id": cid, "outcome": "needs_info", "reply": reply, "state": state.model_dump(mode="json"),
                    "missing_fields": state.missing_fields, "available_slots": offered, "llm_used": llm_used}

    if "service_requested" in state.missing_fields and not state.problem_description and len(msg.split()) >= 2:
        state = state.model_copy(update={"problem_description": msg, "service_requested": msg})

    # Risks & deterministic escalations first
    risks = detect_risks(msg, state.problem_description, state.service_requested)
    if "flooding" in risks:
        state = state.model_copy(update={"urgency": "high"})
        if store.business()["autonomy_mode"] != "autonomous":
            res = request_owner_review(store, state, "urgent", cid, channel="web_text")
            reply = res["customer_message_hint"]
            store.add_message(cid, "agent", reply, source="text_fallback")
            return {"conversation_id": cid, "outcome": "escalated", "reason": res["reason"], "reply": reply,
                    "state": state.model_dump(mode="json"), "missing_fields": state.missing_fields, "available_slots": [], "llm_used": llm_used}
    if risks or (state.service_requested and not match_service(state.service_requested, services)) or (state.locality and not store.resolve_area(state.locality)):
        res = confirm_booking(store, state, cid, channel="web_text", now=now)
        if res["outcome"] == "escalated":
            reply = res["customer_message_hint"]
            store.add_message(cid, "agent", reply, source="text_fallback")
            return {"conversation_id": cid, "outcome": "escalated", "reason": res["reason"], "reply": reply,
                    "state": state.model_dump(mode="json"), "missing_fields": state.missing_fields, "available_slots": [], "llm_used": llm_used}

    # Confirmation turn
    if awaiting and not state.missing_fields:
        confirmed = any(f" {c} " in w for c in CONFIRM_WORDS) and not any(f" {n} " in w for n in NEGATE_WORDS)
        if confirmed:
            state = state.model_copy(update={"customer_confirmed": True})
            res = confirm_booking(store, state, cid, channel="web_text", now=now)
            if res["outcome"] in ("booked", "pending_review"):
                reply = (f"Aapki {res['service_name']} booking {_fmt_slot(res['scheduled_start'])} ke liye confirm ho gayi hai. Ref: {res['public_token']}."
                         if res["outcome"] == "booked"
                         else f"Aapki {res['service_name']} request owner approval ke liye save ho gayi hai. Ref: {res['public_token']}.")
                store.add_message(cid, "agent", reply, source="text_fallback")
                return {**res, "reply": reply, "state": state.model_dump(mode="json"), "available_slots": [], "llm_used": llm_used}
            if res["outcome"] == "unavailable":
                alts = res.get("alternatives", [])
                reply = "Yeh slot abhi fill ho gaya hai. Available slots: " + ", ".join(_fmt_slot(s) for s in alts[:3])
                store.save_conversation(cid, {**state.model_dump(mode="json"), "selected_slot": None, "awaiting_confirmation": False, "offered_slots": alts}, channel="web_text")
                store.add_message(cid, "agent", reply, source="text_fallback")
                return {"conversation_id": cid, "outcome": "unavailable", "reply": reply, "state": state.model_dump(mode="json"),
                        "missing_fields": ["selected_slot"], "available_slots": alts, "llm_used": llm_used}
            reply = res.get("customer_message_hint", "Owner aapse sampark karenge.")
            store.add_message(cid, "agent", reply, source="text_fallback")
            return {**res, "reply": reply, "state": state.model_dump(mode="json"), "available_slots": [], "llm_used": llm_used}
        awaiting = False

    missing = state.missing_fields
    svc = match_service(state.service_requested, services)
    slots = _slots_for(store, svc["id"], state.preferred_date, state.preferred_time_window, now) if (svc and missing == ["selected_slot"]) else []

    if missing:
        reply = _reply_for_missing(missing, slots, svc["name"] if svc else None, state.locality)
        store.save_conversation(cid, {**state.model_dump(mode="json"), "awaiting_confirmation": False, "offered_slots": slots}, channel="web_text")
        store.add_message(cid, "agent", reply, source="text_fallback")
        return {"conversation_id": cid, "outcome": "needs_info", "reply": reply, "state": state.model_dump(mode="json"),
                "missing_fields": missing, "available_slots": slots, "llm_used": llm_used}

    # Summary read-back before explicit confirmation
    assert state.selected_slot
    reply = (f"Confirm karein: {state.service_requested}, {state.service_address} ({state.locality}), "
             f"{_fmt_slot(state.selected_slot.isoformat())}, {state.customer_name} ({state.customer_phone}). "
             "Kya main yeh booking confirm kar doon?")
    store.save_conversation(cid, {**state.model_dump(mode="json"), "awaiting_confirmation": True, "offered_slots": offered}, channel="web_text")
    store.add_message(cid, "agent", reply, source="text_fallback")
    return {"conversation_id": cid, "outcome": "awaiting_confirmation", "reply": reply, "state": state.model_dump(mode="json"),
            "missing_fields": [], "available_slots": [], "llm_used": llm_used}
