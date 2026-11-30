from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from agent.main import BackendToolClient, KaaryaVoiceAgent
from backend.config import get_settings
from backend.db import IST, SqliteStore, get_store
from backend.main import create_app


@pytest.fixture
def store():
    return SqliteStore(":memory:")


@pytest.fixture
def zero_key_client(store, monkeypatch):
    app = create_app()
    app.dependency_overrides[get_store] = lambda: store
    s = get_settings()
    monkeypatch.setattr(s, "kaarya_agent_shared_secret", SecretStr("secret-p5"))
    monkeypatch.setattr(s, "openrouter_api_key", None)
    monkeypatch.setattr(s, "gemini_api_key", None)
    return app, TestClient(app)


def _day(days: int = 3) -> str:
    return (datetime.now(IST) + timedelta(days=days)).date().isoformat()


def test_conversation_and_messages_persistence(store):
    cid = store.save_conversation(None, {"locality": "Juhu"}, channel="web_voice", livekit_room_name="kaarya-room-1")
    store.add_message(cid, "customer", "Mere bathroom ka nal leak hai", source="voice_transcript")
    store.add_message(cid, "agent", "Samajh gayi, aapka area?", source="voice_transcript")
    store.add_message(cid, "customer", "   ", source="voice_transcript")  # blank ignored
    store.save_conversation(cid, {"locality": "Juhu", "service_requested": "Tap installation or replacement"},
                            status="completed", ended_at="2026-12-01T10:00:00+00:00")
    conv = store.get_conversation(cid)
    assert conv and conv["livekit_room_name"] == "kaarya-room-1" and conv["status"] == "completed" and conv["ended_at"]
    msgs = store.messages(cid)
    assert [(m["speaker"], m["source"]) for m in msgs] == [("customer", "voice_transcript"), ("agent", "voice_transcript")]


def test_voice_agent_all_11_tools_in_process(zero_key_client, store):
    app, _ = zero_key_client
    events: list[dict] = []

    async def _run():
        backend = BackendToolClient("http://testserver", "secret-p5", transport=httpx.ASGITransport(app=app))
        agent = KaaryaVoiceAgent(
            backend,
            room_name="kaarya-room-test",
            publish_event=lambda p: asyncio.sleep(0, result=events.append(p)),
        )
        ctx = SimpleNamespace()
        try:
            assert len(agent.tools) == 11
            biz = json.loads(await agent.get_business_configuration(ctx))
            assert biz["today_ist"] and len(biz["services"]) == 5
            assert len(json.loads(await agent.get_supported_services(ctx))) == 5

            area = json.loads(await agent.check_service_area(
                ctx, "Lokhandwala mein rehta hoon", service_requested="Pipe leakage repair"
            ))
            assert area["covered"] is True and area["locality"] == "Andheri West"
            assert agent.state["service_requested"] == "Pipe leakage repair"

            bad_phone = json.loads(await agent.create_or_update_pending_job(ctx, customer_phone="12345"))
            assert bad_phone["ok"] is False and "validation_error" in bad_phone

            slots_res = json.loads(await agent.get_available_slots(ctx, "pipe leak", _day(), "afternoon"))
            assert slots_res["slots"]
            chosen = slots_res["slots"][0]

            techs = json.loads(await agent.find_eligible_technicians(ctx, "Pipe leakage repair", chosen))
            assert techs["count"] >= 1
            tech_id = techs["technicians"][0]["id"]

            draft = json.loads(await agent.create_or_update_pending_job(
                ctx,
                problem_description="Bathroom pipe leakage",
                service_address="Flat 402, Sea Breeze, Andheri West",
                customer_name="Rohan Mehta",
                customer_phone="98200 12345",
                selected_slot=chosen,
            ))
            assert draft["missing_fields"] == []
            await agent.flush()

            # Pre-confirmation check + explicit confirmation
            res = json.loads(await agent.confirm_booking(ctx, customer_confirmed=True))
            assert res["outcome"] == "booked" and res["public_token"] and agent.terminal_status == "completed"
            jid = res["job_id"]

            assert json.loads(await agent.assign_technician(ctx, jid, tech_id))["ok"] is True
            assert json.loads(await agent.get_job_status(ctx, jid))["status"] == "assigned"
            assert json.loads(await agent.update_job_status(ctx, jid, "in_progress"))["status"] == "in_progress"

            esc = json.loads(await agent.request_owner_review(ctx, "complaint", "Customer requested callback"))
            assert esc["outcome"] == "escalated" and agent.terminal_status == "escalated"

            # Out-of-area escalates immediately in a single check_service_area call
            ooa_agent = KaaryaVoiceAgent(
                backend,
                room_name="kaarya-room-ooa",
                publish_event=lambda p: asyncio.sleep(0, result=events.append(p)),
            )
            worli = json.loads(await ooa_agent.check_service_area(ctx, "Worli"))
            assert worli["covered"] is False and worli["escalated"] is True
            await ooa_agent.flush()
            saved = store.get_conversation(ooa_agent.conversation_id)
            assert saved and saved["status"] == "escalated" and saved["structured_state"]["locality"] == "Worli"
        finally:
            await agent.flush()
            await backend.aclose()

    asyncio.run(_run())
    types = [e["type"] for e in events]
    assert "slots_available" in types and "draft_updated" in types and "booking_outcome" in types


def test_text_turn_zero_key_happy_path_and_slot_change(zero_key_client, store):
    _, client = zero_key_client
    r1 = client.post("/api/conversation/text-turn", json={"message": "Mere bathroom ka pipe leak ho raha hai"}).json()
    cid = r1["conversation_id"]
    assert "locality" in r1["missing_fields"]

    r2 = client.post("/api/conversation/text-turn", json={"conversation_id": cid, "message": "Lokhandwala"}).json()
    assert r2["state"]["locality"] == "Andheri West" and "service_address" in r2["missing_fields"]

    r3 = client.post("/api/conversation/text-turn", json={"conversation_id": cid, "message": "Flat 7B, Rose Apt"}).json()
    assert "customer_name" in r3["missing_fields"]

    r4 = client.post("/api/conversation/text-turn", json={"conversation_id": cid, "message": "Ananya Joshi"}).json()
    assert "customer_phone" in r4["missing_fields"]

    r5 = client.post("/api/conversation/text-turn", json={"conversation_id": cid, "message": "98201 55566"}).json()
    assert r5["missing_fields"] == ["selected_slot"] and len(r5["available_slots"]) >= 2

    # Pick slot 1, then correct to slot 2 before confirming
    r6 = client.post("/api/conversation/text-turn", json={
        "conversation_id": cid,
        "message": "Pehla slot le lo",
        "selected_slot": r5["available_slots"][0],
    }).json()
    assert r6["outcome"] == "awaiting_confirmation"

    r7 = client.post("/api/conversation/text-turn", json={
        "conversation_id": cid,
        "message": "Nahi, dusra slot change kar do",
        "selected_slot": r5["available_slots"][1],
    }).json()
    assert r7["outcome"] == "awaiting_confirmation"
    assert datetime.fromisoformat(r7["state"]["selected_slot"]) == datetime.fromisoformat(r5["available_slots"][1])

    r8 = client.post("/api/conversation/text-turn", json={"conversation_id": cid, "message": "Haan confirm kar do"}).json()
    assert r8["outcome"] == "booked" and r8["public_token"]
    assert client.get(f"/api/booking/{r8['public_token']}").status_code == 200
    assert all(m["source"] == "text_fallback" for m in store.messages(cid))


def test_text_turn_escalations_and_conservative_mode(zero_key_client, store):
    _, client = zero_key_client
    gas = client.post("/api/conversation/text-turn", json={"message": "Kitchen mein gas cylinder ki smell hai"}).json()
    assert gas["outcome"] == "escalated" and gas["reason"] == "gas_hazard" and "1906" in gas["reply"]

    ooa = client.post("/api/conversation/text-turn", json={"message": "Pune mein tap lagwana hai"}).json()
    assert ooa["outcome"] == "escalated" and ooa["reason"] == "out_of_area"

    store.set_autonomy("conservative")
    r1 = client.post("/api/conversation/text-turn", json={"message": "Drain choke ho gaya hai Bandra West mein"}).json()
    cid = r1["conversation_id"]
    client.post("/api/conversation/text-turn", json={"conversation_id": cid, "message": "Flat 4, Pali Hill Road"})
    client.post("/api/conversation/text-turn", json={"conversation_id": cid, "message": "Kabir Sen"})
    r_slots = client.post("/api/conversation/text-turn", json={"conversation_id": cid, "message": "98200 77788"}).json()
    client.post("/api/conversation/text-turn", json={
        "conversation_id": cid,
        "message": "Slot",
        "selected_slot": r_slots["available_slots"][0],
    })
    done = client.post("/api/conversation/text-turn", json={"conversation_id": cid, "message": "Yes confirm"}).json()
    assert done["outcome"] == "pending_review"


def test_voice_agent_null_strings_and_resilient_partial_save(zero_key_client):
    app, _ = zero_key_client
    events: list[dict] = []

    async def _run():
        backend = BackendToolClient("http://testserver", "secret-p5", transport=httpx.ASGITransport(app=app))
        agent = KaaryaVoiceAgent(
            backend,
            room_name="kaarya-room-nulls",
            publish_event=lambda p: asyncio.sleep(0, result=events.append(p)),
        )
        ctx = SimpleNamespace()
        try:
            draft = json.loads(await agent.create_or_update_pending_job(
                ctx,
                service_requested="Drain blockage",
                problem_description="drainage problem",
                locality="Bandra West",
                service_address="New Horizon Society, 4th floor, 402",
                customer_name="Rahul",
                customer_phone="7208712575",
                preferred_date="null",
                preferred_time_window="null",
                selected_slot="null",
                urgency="null",
                uncertain_fields_csv="null",
            ))
            assert draft["missing_fields"] == ["selected_slot"]
            assert agent.state["customer_name"] == "Rahul"
            assert agent.state["customer_phone"] == "+917208712575"
            assert agent.state["service_address"] == "New Horizon Society, 4th floor, 402"
            assert agent.state["uncertain_fields"] == []

            # Pre-confirmation must NOT emit booking_outcome
            pre = json.loads(await agent.confirm_booking(ctx, customer_confirmed=False))
            assert pre["outcome"] == "needs_info"
            assert not any(e["type"] == "booking_outcome" for e in events)

            slots_res = json.loads(await agent.get_available_slots(ctx, "Drain blockage", _day(), "evening"))
            chosen = slots_res["slots"][0]

            confirmed = json.loads(await agent.confirm_booking(
                ctx,
                customer_confirmed=True,
                selected_slot=chosen,
            ))
            assert confirmed["outcome"] == "booked"
            outcome_events = [e for e in events if e["type"] == "booking_outcome"]
            assert len(outcome_events) == 1
            assert outcome_events[0]["outcome"] == "booked"
        finally:
            await agent.flush()
            await backend.aclose()

    asyncio.run(_run())
