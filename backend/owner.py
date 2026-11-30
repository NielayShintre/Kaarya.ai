"""Owner Operations Dashboard API (/api/owner/*).

Exposes stored bookings, conversations, technician roster, PRD Part 19 metrics,
job dispatch/transition controls, and PRD Part 17 business configuration.
"""
from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.db import ACTIVE, IST, TRANSITIONS, get_store
from backend.engine import REQUIRED

owner_router = APIRouter(prefix="/api/owner", tags=["owner-dashboard"])

INELIGIBLE_REASONS = {
    "unsupported_service",
    "out_of_area",
    "gas_hazard",
    "complaint",
    "dispute",
    "human_request",
}

ESCALATION_LABELS = {
    "gas_hazard": "Gas / safety emergency",
    "urgent": "Urgent flooding / emergency",
    "flooding": "Urgent flooding / emergency",
    "out_of_area": "Outside service area",
    "unsupported_service": "Unsupported service request",
    "no_availability": "No available slots",
    "scheduling_conflict": "Scheduling conflict",
    "complaint": "Customer complaint / dispute",
    "dispute": "Customer complaint / dispute",
    "human_request": "Requested human callback",
    "uncertain_details": "Uncertain customer details",
    "special_appointment": "Special appointment request",
}


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class OwnerStatusIn(_In):
    status: Literal["confirmed", "assigned", "in_progress", "completed", "cancelled"]


class OwnerAssignIn(_In):
    technician_id: str = Field(min_length=1)


class ResolveConversationIn(_In):
    notes: str = Field(default="", max_length=500)


class BusinessConfigIn(_In):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    start_hour: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    end_hour: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    autonomy_mode: Literal["conservative", "balanced", "autonomous"] | None = None


class ServiceConfigIn(_In):
    active: bool | None = None
    duration_minutes: int | None = Field(default=None, ge=15, le=480)


class AreaActiveIn(_In):
    active: bool


class AreaCreateIn(_In):
    locality_name: str = Field(min_length=2, max_length=120)
    aliases: list[str] = Field(default_factory=list)


class TechnicianConfigIn(_In):
    active: bool | None = None
    start_time: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    end_time: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    service_ids: list[str] | None = None

    @field_validator("service_ids")
    @classmethod
    def _clean_ids(cls, v: list[str] | None) -> list[str] | None:
        return [x.strip() for x in v if x.strip()] if v is not None else None


def _parse_dt(raw: str) -> datetime:
    dt_obj = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    return dt_obj if dt_obj.tzinfo else dt_obj.replace(tzinfo=timezone.utc)


def _ist_date(raw: str | None) -> date | None:
    if not raw:
        return None
    try:
        return _parse_dt(raw).astimezone(IST).date()
    except Exception:
        return None


def _fmt_ist_short(raw: str) -> str:
    try:
        return _parse_dt(raw).astimezone(IST).strftime("%d %b, %I:%M %p IST")
    except Exception:
        return raw


def _parse_hours(raw_hours: object) -> dict[str, str]:
    parsed = json.loads(raw_hours) if isinstance(raw_hours, str) else dict(raw_hours or {})  # type: ignore[arg-type]
    return {"start": str(parsed.get("start", "09:00"))[:5], "end": str(parsed.get("end", "19:00"))[:5]}


@owner_router.get("/snapshot")
def owner_snapshot(store=Depends(get_store)):
    biz = store.business()
    if store.backend == "supabase":
        with ThreadPoolExecutor(max_workers=6) as pool:
            f_services = pool.submit(store.all_services)
            f_areas = pool.submit(store.all_areas)
            f_techs = pool.submit(store.technicians_roster)
            f_jobs = pool.submit(store.jobs_detailed)
            f_convs = pool.submit(store.conversations_list, 100)
            f_events = pool.submit(store.recent_events, 30)
            services = f_services.result()
            areas = f_areas.result()
            techs = f_techs.result()
            jobs = f_jobs.result()
            conversations = f_convs.result()
            recent_events = f_events.result()
    else:
        services = store.all_services()
        areas = store.all_areas()
        techs = store.technicians_roster()
        jobs = store.jobs_detailed()
        conversations = store.conversations_list(100)
        recent_events = store.recent_events(30)

    now_utc = datetime.now(timezone.utc)
    today_ist = now_utc.astimezone(IST).date()
    confirmed_statuses = ("confirmed", "assigned", "in_progress", "completed")

    new_enquiries_today = sum(1 for c in conversations if _ist_date(c.get("created_at")) == today_ist)
    confirmed_bookings_today = sum(
        1 for j in jobs if _ist_date(j.get("scheduled_start")) == today_ist and j["status"] in confirmed_statuses
    )
    active_jobs_count = sum(1 for j in jobs if j["status"] in ACTIVE)
    todays_jobs = [j for j in jobs if _ist_date(j.get("scheduled_start")) == today_ist]

    attention_items: list[dict] = []
    for j in jobs:
        if j["status"] == "pending_review":
            attention_items.append({
                "id": j["id"],
                "kind": "job",
                "job_id": j["id"],
                "conversation_id": j.get("conversation_id"),
                "title": f"{j.get('service_name') or 'Plumbing job'} · {j.get('customer_name') or 'Customer'}",
                "reason": "Awaiting owner confirmation & technician dispatch",
                "customer_summary": " · ".join(filter(None, [
                    j.get("locality") or "Mumbai",
                    _fmt_ist_short(j["scheduled_start"]),
                    j.get("customer_phone"),
                ])),
                "urgent": False,
                "created_at": j["created_at"],
            })

    for c in conversations:
        if c["status"] == "escalated":
            st = c.get("structured_state") or {}
            raw_reason = str(st.get("escalation_reason") or "human_request")
            label = ESCALATION_LABELS.get(raw_reason, "Owner review needed")
            who = st.get("customer_name") or st.get("locality") or "Customer enquiry"
            summary = " · ".join(filter(None, [
                st.get("service_requested") or st.get("problem_description"),
                st.get("locality"),
                st.get("customer_phone"),
            ]))
            attention_items.append({
                "id": c["id"],
                "kind": "conversation",
                "job_id": None,
                "conversation_id": c["id"],
                "title": f"{label} · {who}",
                "reason": label,
                "customer_summary": summary or "Voice/text conversation awaiting owner follow-up",
                "urgent": raw_reason in ("gas_hazard", "urgent", "flooding"),
                "created_at": c["created_at"],
            })

    attention_items.sort(key=lambda item: (not item["urgent"], item["created_at"]))

    enriched_techs: list[dict] = []
    for t in techs:
        t_jobs = [j for j in jobs if j.get("assigned_technician_id") == t["id"]]
        jobs_today = sum(
            1 for j in t_jobs if _ist_date(j.get("scheduled_start")) == today_ist and j["status"] != "cancelled"
        )
        busy_now = any(
            j["status"] == "in_progress"
            or (j["status"] in ACTIVE and _parse_dt(j["scheduled_start"]) <= now_utc <= _parse_dt(j["scheduled_end"]))
            for j in t_jobs
        )
        if not t["active"]:
            status = "cancelled"
            label = "Off duty (inactive)"
        elif busy_now:
            status = "in_progress"
            label = f"On active job now · {t['start_time']}–{t['end_time']} IST"
        elif jobs_today > 0:
            status = "assigned"
            label = f"{jobs_today} job{'s' if jobs_today != 1 else ''} today · {t['start_time']}–{t['end_time']} IST"
        else:
            status = "assigned"
            label = f"Available · {t['start_time']}–{t['end_time']} IST"

        enriched_techs.append({
            **t,
            "jobs_today_count": jobs_today,
            "busy_now": busy_now,
            "status": status,
            "availability_label": label,
        })

    # PRD Part 19 metrics computed strictly from stored records
    total_enquiries = len(conversations)
    eligible_enquiries = sum(
        1 for c in conversations if (c.get("structured_state") or {}).get("escalation_reason") not in INELIGIBLE_REASONS
    )
    confirmed_jobs = [j for j in jobs if j["status"] in confirmed_statuses]
    conv_confirmed = [j for j in confirmed_jobs if j.get("conversation_id")]
    eligible_conversion_pct = (
        round(100.0 * len(conv_confirmed) / eligible_enquiries, 1) if eligible_enquiries > 0 else None
    )
    conv_jobs = [j for j in jobs if j.get("conversation_id") and j["status"] != "cancelled"]
    automated_eligible_pct = (
        round(100.0 * sum(1 for j in conv_jobs if j.get("booking_mode") in ("balanced", "autonomous")) / len(conv_jobs), 1)
        if conv_jobs
        else None
    )
    conv_by_id = {c["id"]: c for c in conversations}
    confirm_durations = [
        max(0.0, (_parse_dt(j["created_at"]) - _parse_dt(conv_by_id[j["conversation_id"]]["created_at"])).total_seconds())
        for j in confirmed_jobs
        if j.get("conversation_id") in conv_by_id and j.get("created_at") and conv_by_id[j["conversation_id"]].get("created_at")
    ]
    avg_confirmation_seconds = (
        round(sum(confirm_durations) / len(confirm_durations), 1) if confirm_durations else None
    )
    assignment_conflicts = sum(
        1
        for c in conversations
        if (c.get("structured_state") or {}).get("escalation_reason") in ("no_availability", "scheduling_conflict")
    )
    abandoned_conversations = sum(1 for c in conversations if c["status"] == "abandoned")
    incomplete_details_count = sum(
        1
        for c in conversations
        if c["status"] != "completed"
        and any((c.get("structured_state") or {}).get(f) in (None, "") for f in REQUIRED)
    )

    return {
        "business": {
            "id": biz["id"],
            "name": biz["name"],
            "timezone": biz["timezone"],
            "operating_hours": _parse_hours(biz["operating_hours"]),
            "autonomy_mode": biz["autonomy_mode"],
        },
        "today_ist": today_ist.isoformat(),
        "overview": {
            "new_enquiries_today": new_enquiries_today,
            "confirmed_bookings_today": confirmed_bookings_today,
            "jobs_requiring_attention": len(attention_items),
            "active_jobs": active_jobs_count,
        },
        "todays_jobs": todays_jobs,
        "jobs": jobs,
        "conversations": conversations,
        "attention_items": attention_items,
        "technicians": enriched_techs,
        "recent_events": recent_events,
        "services": services,
        "areas": areas,
        "metrics": {
            "eligible_conversion_pct": eligible_conversion_pct,
            "eligible_enquiries": eligible_enquiries,
            "conversation_confirmed_bookings": len(conv_confirmed),
            "total_enquiries": total_enquiries,
            "confirmed_bookings": len(confirmed_jobs),
            "attention_required": len(attention_items),
            "avg_confirmation_seconds": avg_confirmation_seconds,
            "automated_eligible_pct": automated_eligible_pct,
            "assignment_conflicts": assignment_conflicts,
            "abandoned_conversations": abandoned_conversations,
            "incomplete_details_count": incomplete_details_count,
        },
    }


@owner_router.get("/jobs/{job_id}")
def get_owner_job(job_id: str, store=Depends(get_store)):
    job = next((j for j in store.jobs_detailed() if j["id"] == job_id), None)
    if not job:
        raise HTTPException(404, "Job not found")
    events = store.events(job_id)
    messages = store.messages(job["conversation_id"]) if job.get("conversation_id") else []
    eligible = store.eligible(
        job["service_id"],
        _parse_dt(job["scheduled_start"]),
        _parse_dt(job["scheduled_end"]),
        exclude_job=job_id,
    )
    return {
        "job": job,
        "events": events,
        "messages": messages,
        "eligible_technicians": eligible,
        "allowed_transitions": sorted(TRANSITIONS.get(job["status"], set())),
    }


@owner_router.post("/jobs/{job_id}/status")
def owner_transition_job(job_id: str, body: OwnerStatusIn, store=Depends(get_store)):
    res = store.transition(job_id, body.status, actor="owner")
    if not res["ok"]:
        code = 404 if res.get("reason") == "not_found" else 409
        raise HTTPException(code, detail=res)
    return res


@owner_router.post("/jobs/{job_id}/assign")
def owner_assign_job(job_id: str, body: OwnerAssignIn, store=Depends(get_store)):
    res = store.assign(job_id, body.technician_id, actor="owner")
    if not res["ok"]:
        code = 404 if res.get("reason") == "not_found" else 409
        raise HTTPException(code, detail=res)
    return res


@owner_router.get("/conversations/{conversation_id}")
def get_owner_conversation(conversation_id: str, store=Depends(get_store)):
    conv = store.get_conversation(conversation_id)
    if not conv:
        raise HTTPException(404, "Conversation not found")
    return {"conversation": conv, "messages": store.messages(conversation_id)}


@owner_router.post("/conversations/{conversation_id}/resolve")
def owner_resolve_conversation(conversation_id: str, body: ResolveConversationIn, store=Depends(get_store)):
    res = store.resolve_conversation(conversation_id, notes=body.notes)
    if not res["ok"]:
        raise HTTPException(404, "Conversation not found")
    return res


@owner_router.patch("/business")
def update_business_config(body: BusinessConfigIn, store=Depends(get_store)):
    biz = store.business()
    cur_hours = _parse_hours(biz["operating_hours"])
    next_start = body.start_hour or cur_hours["start"]
    next_end = body.end_hour or cur_hours["end"]
    if next_start >= next_end:
        raise HTTPException(422, "Closing hour must be after opening hour")
    updated = store.update_business(
        name=body.name,
        start_hour=next_start,
        end_hour=next_end,
        autonomy_mode=body.autonomy_mode,
    )
    return {
        "ok": True,
        "business": {
            "id": updated["id"],
            "name": updated["name"],
            "timezone": updated["timezone"],
            "operating_hours": _parse_hours(updated["operating_hours"]),
            "autonomy_mode": updated["autonomy_mode"],
        },
    }


@owner_router.patch("/services/{service_id}")
def update_service_config(service_id: str, body: ServiceConfigIn, store=Depends(get_store)):
    res = store.update_service(service_id, active=body.active, duration_minutes=body.duration_minutes)
    if not res["ok"]:
        raise HTTPException(404, "Service not found")
    return res


@owner_router.patch("/areas/{area_id}")
def update_area_config(area_id: str, body: AreaActiveIn, store=Depends(get_store)):
    res = store.update_area(area_id, active=body.active)
    if not res["ok"]:
        raise HTTPException(404, "Service area not found")
    return res


@owner_router.post("/areas")
def create_area_config(body: AreaCreateIn, store=Depends(get_store)):
    return store.add_area(body.locality_name, body.aliases)


@owner_router.patch("/technicians/{tech_id}")
def update_technician_config(tech_id: str, body: TechnicianConfigIn, store=Depends(get_store)):
    if (body.start_time and not body.end_time) or (body.end_time and not body.start_time):
        raise HTTPException(422, "Provide both start_time and end_time")
    if body.start_time and body.end_time and body.start_time >= body.end_time:
        raise HTTPException(422, "Shift end time must be after start time")
    res = store.update_technician(
        tech_id,
        active=body.active,
        start_time=body.start_time,
        end_time=body.end_time,
        service_ids=body.service_ids,
    )
    if not res["ok"]:
        raise HTTPException(404, "Technician not found")
    return res
