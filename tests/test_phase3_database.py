import re
import sqlite3
import threading
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from backend.db import IST, Store

MIG = Path(__file__).parent.parent / "supabase" / "migrations"
TABLES = ["businesses", "business_users", "services", "service_areas", "technicians", "technician_services",
          "technician_availability", "customers", "conversations", "conversation_messages", "jobs", "job_events"]


@pytest.fixture
def store():
    return Store(":memory:")


def svc(store, name):
    return next(s["id"] for s in store.services() if s["name"] == name)


def tomorrow_at(h, m=0):
    return datetime.combine((datetime.now(IST) + timedelta(days=2)).date(), datetime.min.time(), IST).replace(hour=h, minute=m)


def book(store, name, start, phone, loc="Juhu"):
    return store.create_booking(service_id=svc(store, name), start=start, customer_name="Test Person",
                                customer_phone=phone, locality=loc)


def test_seed_and_slots_respect_hours(store):
    assert store.business()["timezone"] == "Asia/Kolkata"
    assert len(store.services()) == 5 and len(store.jobs()) == 4
    day = (datetime.now(IST) + timedelta(days=2)).date()
    slots = store.available_slots(svc(store, "Water pump repair"), day)
    assert slots and all(9 <= datetime.fromisoformat(s).hour < 19 for s in slots)
    assert datetime.fromisoformat(slots[-1]) + timedelta(minutes=90) <= datetime.combine(day, datetime.min.time(), IST).replace(hour=19)


def test_concurrent_last_technician_only_one_wins(store):
    # Only Vikram, Imran, Sunil can do water pump repair; block two, race for the last.
    name = "Water pump repair"
    start = tomorrow_at(12)
    assert book(store, name, start, "1")["ok"] and book(store, name, start, "2")["ok"]
    results = []
    def go(p):
        results.append(book(store, name, start, p))
    threads = [threading.Thread(target=go, args=(f"9{i}",)) for i in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sum(r["ok"] for r in results) == 1
    loser = next(r for r in results if not r["ok"])
    assert loser["reason"] == "slot_unavailable" and loser["alternatives"]
    # No technician has overlapping active jobs
    by = {}
    for j in store.jobs():
        if j["assigned_technician_id"] and j["status"] in ("assigned", "confirmed", "in_progress"):
            by.setdefault(j["assigned_technician_id"], []).append((j["scheduled_start"], j["scheduled_end"]))
    for iv in by.values():
        iv.sort()
        assert all(a[1] <= b[0] for a, b in zip(iv, iv[1:], strict=False))


def test_transitions_and_append_only_events(store):
    r = book(store, "Pipe leakage repair", tomorrow_at(11), "55")
    jid = r["job_id"]
    assert store.transition(jid, "completed")["reason"] == "invalid_transition"
    assert store.transition(jid, "in_progress")["ok"]
    assert store.transition(jid, "completed")["ok"]
    assert store.transition(jid, "cancelled")["ok"] is False
    assert [e["event_type"] for e in store.events(jid)] == ["booking_created", "status_changed", "status_changed"]
    with pytest.raises(sqlite3.DatabaseError):
        store._db.execute("delete from job_events")


def test_public_token_scoped(store):
    r = book(store, "Drain blockage", tomorrow_at(15), "77")
    pub = store.public_booking(r["public_token"])
    assert set(pub) == {"public_token", "customer_first_name", "service_name", "locality", "scheduled_start",
                        "scheduled_end", "technician_first_name", "status"}
    assert store.public_booking("nope") is None and store.public_booking(None) is None


def test_rejects_out_of_area(store):
    assert book(store, "Drain blockage", tomorrow_at(15), "78", loc="Pune")["reason"] == "invalid_service_or_area"


def test_sql_migrations_security():
    sql = (MIG / "20261130000001_initial_schema.sql").read_text() + (MIG / "20261130000002_rls_and_rpcs.sql").read_text()
    for t in TABLES:
        assert f"alter table public.{t} enable row level security" in sql
        assert re.search(rf"create table public\.{t}\b", sql)
    assert "auth.role()" not in sql and "user_metadata" not in sql
    assert "jobs_no_overlapping_technician_slots" in sql and "btree_gist" in sql
    assert "for update of t" in sql
