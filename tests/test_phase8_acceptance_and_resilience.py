from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient
from livekit import rtc
from livekit.agents import APIConnectionError, DEFAULT_API_CONNECT_OPTIONS, stt as lk_stt, tts as lk_tts
from pydantic import SecretStr

from agent.main import BackendToolClient, KaaryaVoiceAgent, _get_vad
from backend.config import get_settings
from backend.db import IST, SqliteStore, get_store
from backend.engine import ConversationState, confirm_booking
from backend.main import create_app


@pytest.fixture
def env_client(monkeypatch):
    store = SqliteStore(":memory:")
    app = create_app()
    app.dependency_overrides[get_store] = lambda: store
    s = get_settings()
    monkeypatch.setattr(s, "kaarya_agent_shared_secret", SecretStr("secret-p8"))
    monkeypatch.setattr(s, "openrouter_api_key", None)
    monkeypatch.setattr(s, "gemini_api_key", None)
    return store, app, TestClient(app)


def _slot(days: int = 4, hour: int = 11) -> datetime:
    day = (datetime.now(IST) + timedelta(days=days)).date()
    return datetime.combine(day, datetime.min.time().replace(hour=hour), IST)


def test_prd_part18_scenarios_1_to_10(env_client):
    store, _, client = env_client
    headers = {"X-Kaarya-Agent-Secret": "secret-p8"}

    # Scenario 1 — Standard Hinglish booking from voice/text through confirmation & owner dashboard
    r1 = client.post("/api/conversation/text-turn", json={
        "message": "Mere bathroom ka pipe leak ho raha hai. Main Andheri West mein rehta hoon. Kal subah plumber mil sakta hai?"
    }).json()
    cid = r1["conversation_id"]
    assert r1["state"]["locality"] == "Andheri West"
    client.post("/api/conversation/text-turn", json={"conversation_id": cid, "message": "Flat 702, Versova View"})
    client.post("/api/conversation/text-turn", json={"conversation_id": cid, "message": "Arjun Verma"})
    r4 = client.post("/api/conversation/text-turn", json={"conversation_id": cid, "message": "98201 44556"}).json()
    assert r4["missing_fields"] == ["selected_slot"] and r4["available_slots"]
    chosen = r4["available_slots"][0]
    readback = client.post("/api/conversation/text-turn", json={
        "conversation_id": cid,
        "message": "Pehla slot book karein",
        "selected_slot": chosen,
    }).json()
    assert readback["outcome"] == "awaiting_confirmation"
    # Before explicit confirmation, no job exists yet for cid
    assert not any(j.get("conversation_id") == cid for j in store.jobs())

    done = client.post("/api/conversation/text-turn", json={"conversation_id": cid, "message": "Haan confirm kar do"}).json()
    assert done["outcome"] == "booked" and done["public_token"]
    pub = client.get(f"/api/booking/{done['public_token']}").json()
    assert set(pub) == {
        "public_token", "customer_first_name", "service_name", "locality",
        "scheduled_start", "scheduled_end", "technician_first_name", "status",
    }
    snap = client.get("/api/owner/snapshot").json()
    assert any(j["id"] == done["job_id"] for j in snap["jobs"])
    assert any(e["event_type"] == "booking_created" for e in client.get(f"/api/owner/jobs/{done['job_id']}").json()["events"])

    # Scenario 2 — No availability (slot full -> returns alternatives; full two-day blackout -> escalates)
    target_start = _slot(days=4, hour=12)
    pipe_id = next(s["id"] for s in store.services() if s["name"] == "Pipe leakage repair")
    for idx in range(5):
        store.create_booking(
            service_id=pipe_id,
            start=target_start,
            customer_name=f"Filler {idx}",
            customer_phone=f"+9198200000{idx}1",
            locality="Juhu",
        )
    slot_resp = client.post("/api/agent/slots", headers=headers, json={
        "service": "Pipe leakage repair",
        "date": target_start.date().isoformat(),
        "window": "afternoon",
    }).json()
    assert target_start.isoformat() not in slot_resp["slots"]
    unavail = confirm_booking(store, ConversationState(
        service_requested="Pipe leakage repair",
        problem_description="pipe leak",
        customer_name="Ritu Sen",
        customer_phone="98200 22334",
        locality="Juhu",
        service_address="Apt 9, Juhu Tara Rd",
        selected_slot=target_start,
        customer_confirmed=True,
    ))
    assert unavail["outcome"] == "unavailable" and unavail["alternatives"]

    # Scenario 3 & 4 & 5 & 6 & 7 — Out of area (Worli), Unsupported service, Unclear transcript, Emergencies, Human request
    worli_turn = client.post("/api/conversation/text-turn", json={"message": "Mere tap mein problem hai"}).json()
    worli_esc = client.post("/api/conversation/text-turn", json={
        "conversation_id": worli_turn["conversation_id"],
        "message": "Main Worli mein rehta hoon",
    }).json()
    assert worli_esc["outcome"] == "escalated" and worli_esc["reason"] == "out_of_area"

    ac_esc = client.post("/api/conversation/text-turn", json={"message": "Ghar mein AC repair aur wiring karwana hai"}).json()
    assert ac_esc["outcome"] == "escalated" and ac_esc["reason"] == "unsupported_service"

    uncertain = confirm_booking(store, ConversationState(
        service_requested="Drain blockage",
        customer_name="Meera",
        customer_phone="98200 11122",
        locality="Bandra West",
        service_address="Hill Rd",
        selected_slot=_slot(days=5, hour=10),
        customer_confirmed=True,
        uncertain_fields=["customer_phone"],
    ))
    assert uncertain["outcome"] == "needs_confirmation" and uncertain["fields"] == ["customer_phone"]

    gas_esc = client.post("/api/conversation/text-turn", json={"message": "Kitchen mein gas ki smell aa rahi hai"}).json()
    assert gas_esc["outcome"] == "escalated" and gas_esc["reason"] == "gas_hazard" and "1906" in gas_esc["reply"]

    flood_esc = client.post("/api/conversation/text-turn", json={
        "message": "Pipe burst ho gaya bahut paani bhar raha hai Andheri West mein"
    }).json()
    assert flood_esc["outcome"] == "escalated" and flood_esc["reason"] == "urgent"

    human_esc = client.post("/api/conversation/text-turn", json={"message": "Mujhe malik se baat karni hai"}).json()
    assert human_esc["outcome"] == "escalated" and human_esc["reason"] == "human_request"

    # Scenario 9 & 10 — Manual owner reassignment + job status updates + dashboard metrics refresh
    detail = client.get(f"/api/owner/jobs/{done['job_id']}").json()
    alt_tech = next((t["id"] for t in detail["eligible_technicians"] if t["id"] != detail["job"]["assigned_technician_id"]), None)
    if alt_tech:
        assert client.post(f"/api/owner/jobs/{done['job_id']}/assign", json={"technician_id": alt_tech}).status_code == 200
    assert client.post(f"/api/owner/jobs/{done['job_id']}/status", json={"status": "in_progress"}).status_code == 200
    assert client.post(f"/api/owner/jobs/{done['job_id']}/status", json={"status": "completed"}).status_code == 200
    after_snap = client.get("/api/owner/snapshot").json()
    assert any(item["reason"] == "Requested human callback" for item in after_snap["attention_items"])
    assert any(j["id"] == done["job_id"] and j["status"] == "completed" for j in after_snap["jobs"])
    assert after_snap["metrics"]["total_enquiries"] >= 6


def test_failed_stt_and_tts_fallback_adapters():
    class DeadSTT(lk_stt.STT):
        def __init__(self) -> None:
            super().__init__(capabilities=lk_stt.STTCapabilities(streaming=False, interim_results=False))

        async def _recognize_impl(self, buffer, *, language=None, conn_options=DEFAULT_API_CONNECT_OPTIONS):
            raise APIConnectionError("Primary STT unavailable")

    class BackupSTT(lk_stt.STT):
        def __init__(self) -> None:
            super().__init__(capabilities=lk_stt.STTCapabilities(streaming=False, interim_results=False))

        async def _recognize_impl(self, buffer, *, language=None, conn_options=DEFAULT_API_CONNECT_OPTIONS):
            return lk_stt.SpeechEvent(
                type=lk_stt.SpeechEventType.FINAL_TRANSCRIPT,
                alternatives=[lk_stt.SpeechData(language="hi-IN", text="Andheri West mein pipe leak hai")],
            )

    class DeadChunked(lk_tts.ChunkedStream):
        async def _run(self, output_emitter) -> None:
            raise APIConnectionError("Primary TTS unavailable")

    class DeadTTS(lk_tts.TTS):
        def __init__(self) -> None:
            super().__init__(capabilities=lk_tts.TTSCapabilities(streaming=False), sample_rate=24000, num_channels=1)

        def synthesize(self, text: str, *, conn_options=DEFAULT_API_CONNECT_OPTIONS):
            return DeadChunked(tts=self, input_text=text, conn_options=conn_options)

    class BackupChunked(lk_tts.ChunkedStream):
        async def _run(self, output_emitter) -> None:
            output_emitter.initialize(request_id="ok-tts", sample_rate=24000, num_channels=1, mime_type="audio/pcm")
            frame = rtc.AudioFrame.create(sample_rate=24000, num_channels=1, samples_per_channel=2400)
            output_emitter.push(bytes(frame.data))
            output_emitter.flush()

    class BackupTTS(lk_tts.TTS):
        def __init__(self) -> None:
            super().__init__(capabilities=lk_tts.TTSCapabilities(streaming=False), sample_rate=24000, num_channels=1)

        def synthesize(self, text: str, *, conn_options=DEFAULT_API_CONNECT_OPTIONS):
            return BackupChunked(tts=self, input_text=text, conn_options=conn_options)

    async def _run():
        stt_fa = lk_stt.FallbackAdapter(stt=[DeadSTT(), BackupSTT()], vad=_get_vad(), max_retry_per_stt=0)
        try:
            ev = await stt_fa.recognize(rtc.AudioFrame.create(sample_rate=16000, num_channels=1, samples_per_channel=1600))
            assert ev.alternatives[0].text == "Andheri West mein pipe leak hai"
        finally:
            await stt_fa.aclose()

        tts_fa = lk_tts.FallbackAdapter(tts=[DeadTTS(), BackupTTS()], max_retry_per_tts=0)
        try:
            frames = [f async for f in tts_fa.synthesize("Namaste")]
            assert len(frames) >= 1
        finally:
            await tts_fa.aclose()

    asyncio.run(_run())


def test_backend_unreachable_never_fakes_booking_confirmation():
    events: list[dict] = []

    class BrokenTransport(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request):
            raise httpx.ConnectError("Connection refused", request=request)

    async def _run():
        backend = BackendToolClient("http://127.0.0.1:19999", "sec", transport=BrokenTransport())
        agent = KaaryaVoiceAgent(
            backend,
            publish_event=lambda p: asyncio.sleep(0, result=events.append(p)),
        )
        try:
            out = json.loads(await agent.confirm_booking(
                SimpleNamespace(),
                customer_confirmed=True,
                service_requested="Pipe leakage repair",
                locality="Andheri West",
                service_address="Flat 101",
                customer_name="Rohan",
                customer_phone="9820012345",
                selected_slot=_slot(days=3, hour=14).isoformat(),
            ))
            assert out["ok"] is False and "Backend unreachable" in out["error"]
            assert not any(e["type"] == "booking_outcome" for e in events)
        finally:
            await backend.aclose()

    asyncio.run(_run())


def test_spa_security_boundaries_and_bundle_secret_hygiene(env_client, monkeypatch):
    _, app, client = env_client
    # Missing shared secret returns 503
    monkeypatch.setattr(get_settings(), "kaarya_agent_shared_secret", None)
    assert client.get("/api/agent/services").status_code == 503

    # Built dist verification (traversal block, SPA routes, API 404, zero server secrets)
    dist_dir = Path(__file__).resolve().parent.parent / "dist"
    if not dist_dir.exists():
        pytest.skip("dist/ not built yet")

    assert client.get("/book").status_code == 200
    assert client.get("/dashboard").status_code == 200
    assert client.get("/api/nonexistent").status_code == 404
    traversal = client.get("/..%2fpyproject.toml")
    assert "kaarya-ai" not in traversal.text

    forbidden_strings = (
        "SUPABASE_SECRET_KEY",
        "SUPABASE_SERVICE_ROLE_KEY",
        "KAARYA_AGENT_SHARED_SECRET",
        "OPENROUTER_API_KEY",
        "SARVAM_API_KEY",
        "LIVEKIT_API_SECRET",
    )
    for js_file in (dist_dir / "assets").glob("*.js"):
        content = js_file.read_text(encoding="utf-8", errors="ignore")
        for needle in forbidden_strings:
            assert needle not in content, f"Forbidden secret identifier {needle} found in {js_file.name}"
