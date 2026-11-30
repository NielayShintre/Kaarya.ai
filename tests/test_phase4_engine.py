from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError

from backend.db import IST, SqliteStore, get_store
from backend.engine import ConversationState, confirm_booking, detect_risks, match_service


@pytest.fixture
def store():
    return SqliteStore(":memory:")


def slot(days=3, h=12):
    return datetime.combine((datetime.now(IST) + timedelta(days=days)).date(), datetime.min.time(), IST).replace(hour=h)


def full(**kw):
    base = dict(service_requested="bathroom ka pipe leak ho raha hai", problem_description="pipe leak",
                customer_name="Rohan Mehta", customer_phone="98200 12345", locality="Lokhandwala",
                service_address="Flat 12, Sea View, Andheri West", selected_slot=slot(), customer_confirmed=True)
    return ConversationState(**{**base, **kw})


def test_hinglish_service_and_area_matching(store):
    s = store.services()
    assert match_service("nal se paani tapak raha", s)["name"] == "Tap installation or replacement"
    assert match_service("drain choke ho gaya", s)["name"] == "Drain blockage"
    assert match_service("motor kharab hai", s)["name"] == "Water pump repair"
    assert match_service("AC repair chahiye", s) is None
    assert store.resolve_area("main andheri west mein rehta hoon")["locality_name"] == "Andheri West"
    assert store.resolve_area("lokhandwala")["locality_name"] == "Andheri West"
    assert store.resolve_area("Pune") is None


def test_phone_validation():
    assert ConversationState(customer_phone="+91 98200-12345").customer_phone == "+919820012345"
    assert ConversationState(customer_phone="09820012345").customer_phone == "+919820012345"
    with pytest.raises(ValidationError):
        ConversationState(customer_phone="12345")


def test_happy_path_books_and_assigns(store):
    r = confirm_booking(store, full())
    assert r["outcome"] == "booked" and r["status"] == "assigned" and r["service_name"] == "Pipe leakage repair"
    assert store.public_booking(r["public_token"])["locality"] == "Andheri West"


def test_gates_missing_unconfirmed_uncertain(store):
    assert confirm_booking(store, full(service_address=None))["missing_fields"] == ["service_address"]
    assert confirm_booking(store, full(customer_confirmed=False))["outcome"] == "needs_confirmation"
    assert confirm_booking(store, full(uncertain_fields=["customer_phone"]))["fields"] == ["customer_phone"]


@pytest.mark.parametrize("kw,reason", [
    (dict(service_requested="AC repair", problem_description="AC band hai"), "unsupported_service"),
    (dict(locality="Pune"), "out_of_area"),
    (dict(problem_description="kitchen mein gas ki smell aa rahi hai"), "gas_hazard"),
    (dict(problem_description="pichli baar kharab kaam kiya, complaint hai"), "complaint"),
    (dict(problem_description="mujhe owner se baat karni hai"), "human_request"),
])
def test_escalations(store, kw, reason):
    r = confirm_booking(store, full(**kw))
    assert r["outcome"] == "escalated" and r["reason"] == reason and r["customer_message_hint"]
    assert not any(j["conversation_id"] == r["conversation_id"] for j in store.jobs())


def test_flooding_balanced_escalates_autonomous_books(store):
    st = full(problem_description="pipe burst, ghar mein paani bhar gaya")
    assert confirm_booking(store, st)["reason"] == "urgent"
    store.set_autonomy("autonomous")
    r = confirm_booking(store, st)
    assert r["outcome"] == "booked" and r["urgent"] is True


def test_conservative_needs_owner_approval(store):
    store.set_autonomy("conservative")
    r = confirm_booking(store, full())
    assert r["outcome"] == "pending_review"
    job = next(j for j in store.jobs() if j["id"] == r["job_id"])
    assert job["assigned_technician_id"] is None
    assert store.transition(r["job_id"], "assigned")["ok"]  # owner approves -> technician auto-picked


def test_unavailable_slot_returns_alternatives(store):
    r = confirm_booking(store, full(selected_slot=slot(h=8)))  # before opening
    assert r["outcome"] == "unavailable" and r["alternatives"]


def test_assign_specific_technician(store):
    r = confirm_booking(store, full())
    techs = store.eligible(next(s["id"] for s in store.services() if s["name"] == "Pipe leakage repair"),
                           slot(), slot() + timedelta(hours=1))
    assert store.assign(r["job_id"], techs[0]["id"])["ok"]
    assert store.assign(r["job_id"], "nope")["reason"] == "technician_unavailable"


def test_risk_detection():
    assert detect_risks("LPG cylinder leak") == ["gas_hazard"]
    assert detect_risks("tap leak") == []


# ---- HTTP boundary ---------------------------------------------------------
@pytest.fixture
def client(store, monkeypatch):
    from backend.config import get_settings
    from backend.main import create_app
    app = create_app()
    app.dependency_overrides[get_store] = lambda: store
    monkeypatch.setattr(get_settings(), "kaarya_agent_shared_secret", SecretStr("test-secret"))
    return TestClient(app)


H = {"X-Kaarya-Agent-Secret": "test-secret"}


def test_agent_secret_required(client):
    assert client.get("/api/agent/services").status_code == 401
    assert client.get("/api/agent/services", headers={"X-Kaarya-Agent-Secret": "wrong"}).status_code == 401
    assert len(client.get("/api/agent/services", headers=H).json()) == 5


def test_tools_end_to_end(client):
    day = slot().date().isoformat()
    s = client.post("/api/agent/slots", headers=H, json={"service": "pipe leak", "date": day, "window": "morning"}).json()
    assert s["slots"] and all(9 <= datetime.fromisoformat(x).hour < 12 for x in s["slots"])
    assert client.post("/api/agent/service-area", headers=H, json={"text": "versova"}).json()["locality"] == "Andheri West"
    state = full(selected_slot=datetime.fromisoformat(s["slots"][0])).model_dump(mode="json")
    draft = client.post("/api/agent/conversation", headers=H, json={"state": {**state, "customer_confirmed": False}}).json()
    r = client.post("/api/agent/confirm", headers=H, json={"state": state, "conversation_id": draft["conversation_id"]}).json()
    assert r["outcome"] == "booked"
    j = client.get(f"/api/agent/jobs/{r['job_id']}", headers=H).json()
    assert j["status"] == "assigned" and j["technician_first_name"]
    assert client.post(f"/api/agent/jobs/{r['job_id']}/status", headers=H, json={"status": "in_progress"}).json()["ok"]
    pub = client.get(f"/api/booking/{r['public_token']}").json()
    assert "customer_phone" not in pub and pub["status"] == "in_progress"
    assert client.get("/api/booking/not-a-token").status_code == 404
    assert client.post("/api/agent/confirm", headers=H, json={"state": {**state, "bogus": 1}}).status_code == 422
