from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from backend.config import get_settings
from backend.db import IST, SqliteStore, get_store
from backend.main import create_app


@pytest.fixture
def owner_client():
    store = SqliteStore(":memory:")
    app = create_app()
    app.dependency_overrides[get_store] = lambda: store
    s = get_settings()
    orig_or, orig_gem = s.openrouter_api_key, s.gemini_api_key
    s.openrouter_api_key = None
    s.gemini_api_key = None
    try:
        yield store, TestClient(app)
    finally:
        s.openrouter_api_key, s.gemini_api_key = orig_or, orig_gem


def _slot_iso(days: int = 3, hour: int = 11) -> str:
    day = (datetime.now(IST) + timedelta(days=days)).date()
    return datetime.combine(day, datetime.min.time().replace(hour=hour), IST).isoformat()


def test_owner_snapshot_metrics_and_attention_queue(owner_client):
    store, client = owner_client
    initial = client.get("/api/owner/snapshot")
    assert initial.status_code == 200
    snap0 = initial.json()
    assert snap0["business"]["name"] == "Shree Plumbing Services"
    assert snap0["business"]["autonomy_mode"] == "balanced"
    assert len(snap0["services"]) == 5
    assert len(snap0["areas"]) == 5
    assert len(snap0["technicians"]) == 5
    assert snap0["overview"]["jobs_requiring_attention"] == 1  # seeded pending_review job

    # 1) Create an eligible conversation that converts to a confirmed booking
    slot = _slot_iso(days=4, hour=10)
    r1 = client.post("/api/conversation/text-turn", json={
        "message": "Mere bathroom ka pipe leak hai Andheri West mein"
    }).json()
    cid_ok = r1["conversation_id"]
    client.post("/api/conversation/text-turn", json={"conversation_id": cid_ok, "message": "Flat 401, Sea View"})
    client.post("/api/conversation/text-turn", json={"conversation_id": cid_ok, "message": "Meera Nair"})
    client.post("/api/conversation/text-turn", json={"conversation_id": cid_ok, "message": "98200 11223"})
    client.post("/api/conversation/text-turn", json={
        "conversation_id": cid_ok,
        "message": "Slot",
        "selected_slot": slot,
    })
    booked = client.post("/api/conversation/text-turn", json={
        "conversation_id": cid_ok,
        "message": "Haan confirm kar do",
    }).json()
    assert booked["outcome"] == "booked"

    # 2) Create an ineligible out-of-area escalation
    ooa = client.post("/api/conversation/text-turn", json={"message": "Pune mein tap lagwana hai"}).json()
    assert ooa["outcome"] == "escalated"

    # 3) Create an abandoned incomplete conversation
    store.save_conversation(None, {"service_requested": "Drain blockage"}, status="abandoned", channel="web_voice")

    snap = client.get("/api/owner/snapshot").json()
    metrics = snap["metrics"]
    assert metrics["total_enquiries"] == 3
    assert metrics["eligible_enquiries"] == 2
    assert metrics["conversation_confirmed_bookings"] == 1
    assert metrics["eligible_conversion_pct"] == 50.0
    assert metrics["abandoned_conversations"] == 1
    assert metrics["incomplete_details_count"] >= 1
    assert snap["overview"]["jobs_requiring_attention"] == 2  # pending_review job + Worli escalation


def test_owner_job_lifecycle_conflict_escalation_and_settings(owner_client):
    store, client = owner_client
    snap = client.get("/api/owner/snapshot").json()
    pending = next(j for j in snap["jobs"] if j["status"] == "pending_review")
    pid = pending["id"]

    # Job detail + approve pending_review -> assigned
    detail = client.get(f"/api/owner/jobs/{pid}").json()
    assert len(detail["eligible_technicians"]) >= 1
    assert "assigned" in detail["allowed_transitions"]

    approved = client.post(f"/api/owner/jobs/{pid}/status", json={"status": "assigned"})
    assert approved.status_code == 200
    assert approved.json()["status"] == "assigned"

    # Overlapping technician assignment must fail with 409
    clash_start = datetime.fromisoformat(pending["scheduled_start"])
    svc_id = next(s["id"] for s in snap["services"] if s["id"] == pending["service_id"])
    busy_tech = next(t for t in snap["technicians"] if t["id"] != approved.json()["technician_id"] and svc_id in t["service_ids"])
    store.create_booking(
        service_id=svc_id,
        start=clash_start,
        customer_name="Clash Customer",
        customer_phone="+919820099988",
        locality="Juhu",
    )
    assigned_jobs = [j for j in store.jobs() if j["scheduled_start"] == pending["scheduled_start"] and j["id"] != pid]
    clash_tech_id = assigned_jobs[0]["assigned_technician_id"]
    conflict_res = client.post(f"/api/owner/jobs/{pid}/assign", json={"technician_id": clash_tech_id})
    assert conflict_res.status_code == 409

    # Valid reassignment + status transitions + append-only event audit trail
    free_tech_id = busy_tech["id"]
    if free_tech_id != clash_tech_id:
        reassign_res = client.post(f"/api/owner/jobs/{pid}/assign", json={"technician_id": free_tech_id})
        assert reassign_res.status_code == 200

    assert client.post(f"/api/owner/jobs/{pid}/status", json={"status": "in_progress"}).status_code == 200
    assert client.post(f"/api/owner/jobs/{pid}/status", json={"status": "completed"}).status_code == 200

    history = client.get(f"/api/owner/jobs/{pid}").json()["events"]
    assert [e["event_type"] for e in history].count("status_changed") == 3

    # Escalation resolution
    cid = store.save_conversation(None, {"escalation_reason": "human_request", "customer_name": "Kiran"}, status="escalated")
    conv_detail = client.get(f"/api/owner/conversations/{cid}")
    assert conv_detail.status_code == 200
    resolved = client.post(f"/api/owner/conversations/{cid}/resolve", json={"notes": "Called customer"})
    assert resolved.status_code == 200
    assert store.get_conversation(cid)["status"] == "completed"

    # Business, Service, Area, and Technician settings mutations
    biz_patch = client.patch("/api/owner/business", json={
        "name": "Shree Mumbai Plumbing",
        "start_hour": "08:30",
        "end_hour": "20:00",
        "autonomy_mode": "autonomous",
    })
    assert biz_patch.status_code == 200
    assert biz_patch.json()["business"]["autonomy_mode"] == "autonomous"

    svc_patch = client.patch(f"/api/owner/services/{svc_id}", json={"active": False, "duration_minutes": 30})
    assert svc_patch.status_code == 200
    assert svc_patch.json()["service"]["active"] is False

    new_area = client.post("/api/owner/areas", json={"locality_name": "Bandra East", "aliases": ["bkc"]})
    assert new_area.status_code == 200
    aid = new_area.json()["area"]["id"]
    assert client.patch(f"/api/owner/areas/{aid}", json={"active": False}).json()["area"]["active"] is False

    tech = snap["technicians"][0]
    t_patch = client.patch(f"/api/owner/technicians/{tech['id']}", json={
        "active": False,
        "start_time": "10:00",
        "end_time": "18:00",
        "service_ids": [svc_id],
    })
    assert t_patch.status_code == 200
    assert t_patch.json()["technician"]["active"] is False
    assert t_patch.json()["technician"]["start_time"] == "10:00"
    assert t_patch.json()["technician"]["service_ids"] == [svc_id]
