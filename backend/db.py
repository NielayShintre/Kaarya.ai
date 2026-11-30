"""Booking persistence: one rule set, two backends.

- SqliteStore (stdlib sqlite3): zero-key default so `docker compose up` works with no keys.
- SupabaseStore (httpx -> PostgREST/RPC): used when SUPABASE_SECRET_KEY is set.

Both enforce: no technician overlap on [start, end), append-only job_events,
validated status transitions, scoped public-token lookup.
"""
from __future__ import annotations

import json
import re
import secrets
import sqlite3
import threading
import time as _time
import uuid
from datetime import date, datetime, time, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx

IST = ZoneInfo("Asia/Kolkata")
ACTIVE = ("confirmed", "assigned", "in_progress")
WINDOWS = {"morning": (9, 12), "afternoon": (12, 16), "evening": (16, 19)}
TRANSITIONS = {
    "pending_review": {"confirmed", "assigned", "cancelled"},
    "confirmed": {"assigned", "in_progress", "cancelled"},
    "assigned": {"in_progress", "cancelled"},
    "in_progress": {"completed", "cancelled"},
    "completed": set(),
    "cancelled": set(),
}

SCHEMA = """
create table if not exists businesses(id text primary key, name text not null, timezone text not null,
  operating_hours text not null, autonomy_mode text not null check(autonomy_mode in('conservative','balanced','autonomous')), created_at text not null);
create table if not exists business_users(id text primary key, business_id text not null, user_id text not null, role text not null, created_at text not null, unique(business_id,user_id));
create table if not exists services(id text primary key, business_id text not null, name text not null, description text, duration_minutes int not null, active int not null default 1, created_at text not null);
create table if not exists service_areas(id text primary key, business_id text not null, locality_name text not null, aliases text not null, active int not null default 1);
create table if not exists technicians(id text primary key, business_id text not null, name text not null, phone text, active int not null default 1, created_at text not null);
create table if not exists technician_services(id text primary key, technician_id text not null, service_id text not null, unique(technician_id,service_id));
create table if not exists technician_availability(id text primary key, technician_id text not null, day_of_week int not null check(day_of_week between 0 and 6), start_time text not null, end_time text not null, active int not null default 1);
create table if not exists customers(id text primary key, business_id text not null, name text not null, phone text not null, created_at text not null, unique(business_id,phone));
create table if not exists conversations(id text primary key, business_id text not null, customer_id text, channel text not null, language text not null, status text not null, structured_state text not null, livekit_room_name text, ended_at text, created_at text not null, updated_at text not null);
create table if not exists conversation_messages(id text primary key, conversation_id text not null, speaker text not null, transcript text not null, source text not null check(source in('voice_transcript','text_fallback')), created_at text not null);
create table if not exists jobs(id text primary key, business_id text not null, customer_id text not null, service_id text not null, conversation_id text, issue_description text, service_address text, locality text,
  scheduled_start text not null, scheduled_end text not null,
  status text not null check(status in('pending_review','confirmed','assigned','in_progress','completed','cancelled')),
  assigned_technician_id text, public_token text unique, booking_mode text not null, source text not null, created_at text not null, updated_at text not null);
create table if not exists job_events(id text primary key, job_id text not null, event_type text not null, actor_type text not null, actor_id text, payload text not null, created_at text not null);
create trigger if not exists job_events_no_update before update on job_events begin select raise(abort,'job_events is append-only'); end;
create trigger if not exists job_events_no_delete before delete on job_events begin select raise(abort,'job_events is append-only'); end;
create index if not exists jobs_tech_idx on jobs(assigned_technician_id, scheduled_start);
"""


def _id() -> str:
    return str(uuid.uuid4())


def _iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).isoformat()


def _now() -> str:
    return _iso(datetime.now(timezone.utc))


def _dt(s: str) -> datetime:
    return datetime.fromisoformat(s)


def _first(name: str | None) -> str | None:
    return name.split(" ")[0] if name else None


def _free(data: tuple[list, list, list], start: datetime, end: datetime, exclude_job: str | None = None) -> list[dict]:
    """Technicians (already skill-filtered) whose hours cover [start,end) with no overlapping active job."""
    techs, avail, busy = data
    ls, le = start.astimezone(IST), end.astimezone(IST)
    if ls.date() != le.date():
        return []
    dow, s, e = (ls.weekday() + 1) % 7, ls.strftime("%H:%M"), le.strftime("%H:%M")  # Postgres dow: Sunday=0
    return [
        t for t in techs
        if any(a["technician_id"] == t["id"] and a["day_of_week"] == dow
               and str(a["start_time"])[:5] <= s and str(a["end_time"])[:5] >= e for a in avail)
        and not any(j["assigned_technician_id"] == t["id"] and j["id"] != exclude_job
                    and _dt(j["scheduled_start"]) < end and start < _dt(j["scheduled_end"]) for j in busy)
    ]


class _Rules:
    """Backend-agnostic reads. Subclasses provide business/services/areas/_load."""

    def resolve_area(self, text: str | None) -> dict | None:
        """Longest locality name or alias contained in the text ("andheri west mein" -> Andheri West)."""
        t = " " + " ".join(re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).split()) + " "
        best: tuple[int, dict] | None = None
        for a in self.areas():
            for n in [a["locality_name"].lower(), *a["aliases"]]:
                if f" {n} " in t and (best is None or len(n) > best[0]):
                    best = (len(n), a)
        return best[1] if best else None

    def service(self, service_id: str) -> dict | None:
        return next((s for s in self.services() if s["id"] == service_id), None)

    def _hours(self) -> tuple[int, int]:
        h = self.business()["operating_hours"]
        h = json.loads(h) if isinstance(h, str) else h
        return int(h["start"][:2]), int(h["end"][:2])

    def eligible(self, service_id: str, start: datetime, end: datetime, exclude_job: str | None = None) -> list[dict]:
        return _free(self._load(service_id, start, end), start, end, exclude_job)

    def available_slots(self, service_id: str, day: date, now: datetime | None = None,
                        lead_minutes: int = 60, window: str | None = None) -> list[str]:
        """ISO (IST) start times on `day`, 30-min grid, where >=1 eligible technician is free."""
        svc = self.service(service_id)
        if not svc:
            return []
        now, (o, c) = now or datetime.now(IST), self._hours()
        lo, hi = WINDOWS.get(window or "", (o, c))
        open_, close = datetime.combine(day, time(o), IST), datetime.combine(day, time(c), IST)
        dur, data, out, cur = timedelta(minutes=svc["duration_minutes"]), self._load(service_id, open_, close), [], open_
        while cur + dur <= close:
            if lo <= cur.hour < hi and cur >= now + timedelta(minutes=lead_minutes) and _free(data, cur, cur + dur):
                out.append(cur.isoformat())
            cur += timedelta(minutes=30)
        return out


# ---------------------------------------------------------------------------
class SqliteStore(_Rules):
    backend = "sqlite"

    def __init__(self, path: str = ":memory:") -> None:
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        self._db.executescript(SCHEMA)
        if not self._db.execute("select 1 from businesses").fetchone():
            self.seed()

    def _all(self, sql: str, *a) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self._db.execute(sql, a).fetchall()]

    def _one(self, sql: str, *a) -> dict | None:
        with self._lock:
            r = self._db.execute(sql, a).fetchone()
        return dict(r) if r else None

    def _event(self, job_id: str, event_type: str, actor: str, payload: dict) -> None:
        self._db.execute("insert into job_events values(?,?,?,?,?,?,?)",
                         (_id(), job_id, event_type, actor, None, json.dumps(payload), _now()))

    def _tx(self, fn):
        """Run fn inside BEGIN IMMEDIATE under the process lock; fn returns (commit: bool, result)."""
        with self._lock:
            self._db.execute("begin immediate")
            try:
                commit, result = fn()
                self._db.execute("commit" if commit else "rollback")
                return result
            except Exception:
                if self._db.in_transaction:
                    self._db.execute("rollback")
                raise

    # ---- seed (relative to today in IST) -------------------------------
    def seed(self, today: date | None = None) -> None:
        today, now = today or datetime.now(IST).date(), _now()

        def run():
            bid = _id()
            self._db.execute("insert into businesses values(?,?,?,?,?,?)",
                (bid, "Shree Plumbing Services", "Asia/Kolkata", json.dumps({"start": "09:00", "end": "19:00"}), "balanced", now))
            svc = {}
            for name, mins in [("Pipe leakage repair", 60), ("Tap installation or replacement", 45),
                               ("Drain blockage", 60), ("Water pump repair", 90), ("Bathroom fittings installation", 90)]:
                svc[name] = _id()
                self._db.execute("insert into services values(?,?,?,?,?,1,?)", (svc[name], bid, name, None, mins, now))
            for loc, al in [("Andheri West", ["andheri w", "lokhandwala", "versova"]),
                            ("Andheri East", ["andheri e", "marol", "chakala"]),
                            ("Bandra West", ["bandra w", "pali hill", "carter road"]),
                            ("Juhu", ["juhu tara", "vile parle w"]),
                            ("Goregaon West", ["goregaon w", "bangur nagar", "motilal nagar"])]:
                self._db.execute("insert into service_areas values(?,?,?,?,1)", (_id(), bid, loc, json.dumps(al)))
            n = list(svc)
            techs = {}
            skills = {"Vikram Kamble": n, "Rajesh Sharma": n[:3], "Imran Shaikh": [n[0], n[1], n[3]],
                      "Sunil Pawar": [n[2], n[3], n[4]], "Pradeep More": [n[1], n[4], n[0]]}
            for i, (tn, sk) in enumerate(skills.items()):
                tid = techs[tn] = _id()
                self._db.execute("insert into technicians values(?,?,?,?,1,?)", (tid, bid, tn, f"+91 90000 0000{i}", now))
                for s in sk:
                    self._db.execute("insert into technician_services values(?,?,?)", (_id(), tid, svc[s]))
                for dow in range(7):
                    self._db.execute("insert into technician_availability values(?,?,?,?,?,1)", (_id(), tid, dow, "09:00", "19:00"))
            sample = [("Demo Customer A", "Pipe leakage repair", "Andheri West", "Vikram Kamble", 0, 10, "assigned"),
                      ("Demo Customer B", "Drain blockage", "Juhu", "Rajesh Sharma", 0, 14, "in_progress"),
                      ("Demo Customer C", "Water pump repair", "Bandra West", "Imran Shaikh", 1, 11, "assigned"),
                      ("Demo Customer D", "Tap installation or replacement", "Goregaon West", None, 1, 15, "pending_review")]
            for i, (cn, sv, loc, tn, dd, hh, st) in enumerate(sample):
                cid = _id()
                self._db.execute("insert into customers values(?,?,?,?,?)", (cid, bid, cn, f"+91 98000 0000{i}", now))
                start = datetime.combine(today + timedelta(days=dd), time(hh), IST)
                dur = self._db.execute("select duration_minutes from services where id=?", (svc[sv],)).fetchone()[0]
                jid = _id()
                self._db.execute("insert into jobs values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (jid, bid, cid, svc[sv], None, "Sample (fictional) job", "Demo address", loc,
                     _iso(start), _iso(start + timedelta(minutes=dur)), st, techs.get(tn),
                     secrets.token_urlsafe(18), "balanced", "web_voice", now, now))
                self._event(jid, "seeded_demo_job", "system", {"fictional": True})
            return True, None

        self._tx(run)

    # ---- reads ---------------------------------------------------------
    def business(self) -> dict:
        return self._one("select * from businesses limit 1")  # type: ignore[return-value]

    def all_services(self) -> list[dict]:
        rows = self._all(
            "select id, name, description, duration_minutes, active from services where business_id=? order by name",
            self.business()["id"],
        )
        return [{**r, "active": bool(r["active"])} for r in rows]

    def services(self) -> list[dict]:
        return self._all(
            "select id, name, description, duration_minutes from services where business_id=? and active=1 order by name",
            self.business()["id"],
        )

    def all_areas(self) -> list[dict]:
        rows = self._all(
            "select id, locality_name, aliases, active from service_areas where business_id=? order by locality_name",
            self.business()["id"],
        )
        return [{**r, "aliases": json.loads(r["aliases"]), "active": bool(r["active"])} for r in rows]

    def areas(self) -> list[dict]:
        return [
            {**a, "aliases": json.loads(a["aliases"])}
            for a in self._all(
                "select locality_name, aliases from service_areas where business_id=? and active=1 order by locality_name",
                self.business()["id"],
            )
        ]

    def technicians_roster(self) -> list[dict]:
        biz_id = self.business()["id"]
        techs = self._all("select id, name, phone, active from technicians where business_id=? order by name", biz_id)
        if not techs:
            return []
        ids = [t["id"] for t in techs]
        q = ",".join("?" * len(ids))
        ts_rows = self._all(
            f"select ts.technician_id, s.id service_id, s.name service_name "
            f"from technician_services ts join services s on s.id=ts.service_id "
            f"where ts.technician_id in ({q}) order by s.name",
            *ids,
        )
        av_rows = self._all(
            f"select technician_id, day_of_week, start_time, end_time, active "
            f"from technician_availability where technician_id in ({q}) order by day_of_week",
            *ids,
        )
        out = []
        for t in techs:
            tid = t["id"]
            skills = [r for r in ts_rows if r["technician_id"] == tid]
            av = next((a for a in av_rows if a["technician_id"] == tid and a["active"]), None)
            out.append({
                "id": tid,
                "name": t["name"],
                "phone": t["phone"],
                "active": bool(t["active"]),
                "service_ids": [r["service_id"] for r in skills],
                "specialties": [r["service_name"] for r in skills],
                "start_time": str(av["start_time"])[:5] if av else "09:00",
                "end_time": str(av["end_time"])[:5] if av else "19:00",
            })
        return out

    def jobs(self) -> list[dict]:
        return self._all(
            "select * from jobs where business_id=? order by scheduled_start",
            self.business()["id"],
        )

    def jobs_detailed(self) -> list[dict]:
        return self._all(
            "select j.*, c.name customer_name, c.phone customer_phone, "
            "s.name service_name, s.duration_minutes, t.name technician_name, t.phone technician_phone "
            "from jobs j join customers c on c.id=j.customer_id "
            "join services s on s.id=j.service_id "
            "left join technicians t on t.id=j.assigned_technician_id "
            "where j.business_id=? order by j.scheduled_start",
            self.business()["id"],
        )

    def conversations_list(self, limit: int = 100) -> list[dict]:
        rows = self._all(
            "select id, channel, language, status, structured_state, livekit_room_name, ended_at, created_at, updated_at "
            "from conversations where business_id=? order by created_at desc limit ?",
            self.business()["id"],
            limit,
        )
        for r in rows:
            raw = r.get("structured_state")
            r["structured_state"] = json.loads(raw) if isinstance(raw, str) else (raw or {})
        return rows

    def recent_events(self, limit: int = 30) -> list[dict]:
        rows = self._all(
            "select je.id, je.job_id, je.event_type, je.actor_type, je.payload, je.created_at, "
            "s.name service_name, c.name customer_name, j.locality "
            "from job_events je join jobs j on j.id=je.job_id "
            "join services s on s.id=j.service_id join customers c on c.id=j.customer_id "
            "where j.business_id=? order by je.created_at desc limit ?",
            self.business()["id"],
            limit,
        )
        for r in rows:
            raw = r.get("payload")
            r["payload"] = json.loads(raw) if isinstance(raw, str) else (raw or {})
        return rows

    def events(self, job_id: str) -> list[dict]:
        rows = self._all("select * from job_events where job_id=? order by created_at", job_id)
        for r in rows:
            raw = r.get("payload")
            if isinstance(raw, str):
                r["payload"] = json.loads(raw) if raw else {}
        return rows

    def _load(self, service_id: str, start: datetime, end: datetime):
        techs = self._all("select t.id, t.name from technicians t join technician_services ts on ts.technician_id=t.id "
                          "where ts.service_id=? and t.active=1 order by t.name", service_id)
        ids = [t["id"] for t in techs]
        if not ids:
            return [], [], []
        q = ",".join("?" * len(ids))
        avail = self._all(f"select * from technician_availability where active=1 and technician_id in ({q})", *ids)
        busy = self._all(f"select id, assigned_technician_id, scheduled_start, scheduled_end from jobs "
                         f"where status in ('confirmed','assigned','in_progress') and assigned_technician_id in ({q}) "
                         f"and scheduled_start < ? and scheduled_end > ?", *ids, _iso(end), _iso(start))
        return techs, avail, busy

    def job_status(self, job_id: str) -> dict | None:
        return self._one(
            "select j.id job_id, j.status, j.scheduled_start, j.scheduled_end, j.locality, j.public_token, "
            "s.name service_name, t.name technician_name from jobs j join services s on s.id=j.service_id "
            "left join technicians t on t.id=j.assigned_technician_id where j.id=?", job_id)

    def public_booking(self, token: str | None) -> dict | None:
        """Exact-token lookup; safe columns only (mirrors get_public_booking_by_token)."""
        if not token:
            return None
        r = self._one(
            "select j.public_token, c.name cn, s.name service_name, j.locality, j.scheduled_start, j.scheduled_end, "
            "t.name tn, j.status from jobs j join customers c on c.id=j.customer_id join services s on s.id=j.service_id "
            "left join technicians t on t.id=j.assigned_technician_id where j.public_token=?", token)
        if not r:
            return None
        return {"public_token": r["public_token"], "customer_first_name": _first(r["cn"]),
                "service_name": r["service_name"], "locality": r["locality"],
                "scheduled_start": r["scheduled_start"], "scheduled_end": r["scheduled_end"],
                "technician_first_name": _first(r["tn"]), "status": r["status"]}

    # ---- writes --------------------------------------------------------
    def set_autonomy(self, mode: str) -> None:
        with self._lock:
            self._db.execute("update businesses set autonomy_mode=?", (mode,))

    def save_conversation(self, conversation_id: str | None, state: dict, status: str = "active",
                          channel: str = "web_voice", livekit_room_name: str | None = None,
                          ended_at: str | None = None) -> str:
        now, cid = _now(), conversation_id or _id()
        with self._lock:
            existing = self._one("select livekit_room_name, ended_at from conversations where id=?", cid)
            if existing:
                room = livekit_room_name if livekit_room_name is not None else existing["livekit_room_name"]
                end = ended_at if ended_at is not None else existing["ended_at"]
                self._db.execute(
                    "update conversations set structured_state=?, status=?, livekit_room_name=?, ended_at=?, updated_at=? where id=?",
                    (json.dumps(state), status, room, end, now, cid),
                )
            else:
                self._db.execute("insert into conversations values(?,?,?,?,?,?,?,?,?,?,?)",
                                 (cid, self.business()["id"], None, channel, state.get("language", "hinglish"),
                                  status, json.dumps(state), livekit_room_name, ended_at, now, now))
        return cid

    def get_conversation(self, conversation_id: str | None) -> dict | None:
        if not conversation_id:
            return None
        r = self._one(
            "select id, business_id, channel, language, status, structured_state, livekit_room_name, ended_at "
            "from conversations where id=?", conversation_id)
        if not r:
            return None
        raw = r["structured_state"]
        r["structured_state"] = json.loads(raw) if isinstance(raw, str) else (raw or {})
        return r

    def add_message(self, conversation_id: str, speaker: str, transcript: str,
                    source: str = "voice_transcript") -> None:
        text = transcript.strip()
        if not text:
            return
        if speaker not in ("customer", "agent", "system"):
            raise ValueError(f"Invalid speaker: {speaker}")
        if source not in ("voice_transcript", "text_fallback"):
            raise ValueError(f"Invalid source: {source}")
        with self._lock:
            self._db.execute("insert into conversation_messages values(?,?,?,?,?,?)",
                             (_id(), conversation_id, speaker, text, source, _now()))

    def messages(self, conversation_id: str) -> list[dict]:
        return self._all(
            "select speaker, transcript, source, created_at from conversation_messages "
            "where conversation_id=? order by created_at", conversation_id)

    def create_booking(self, *, service_id: str, start: datetime, customer_name: str, customer_phone: str,
                       locality: str, address: str = "", issue: str = "", source: str = "web_voice",
                       conversation_id: str | None = None) -> dict:
        """Atomic reserve+assign. Returns {ok, ...} or {ok:False, reason, alternatives}."""
        if start.tzinfo is None:
            raise ValueError("start must be timezone-aware")

        def run():
            biz, svc = self.business(), self.service(service_id)
            if not svc or not self.resolve_area(locality):
                return False, {"ok": False, "reason": "invalid_service_or_area", "alternatives": []}
            end = start + timedelta(minutes=svc["duration_minutes"])
            techs = self.eligible(service_id, start, end)
            if not techs:
                return False, {"ok": False, "reason": "slot_unavailable"}
            now = _now()
            cust = self._one("select id from customers where business_id=? and phone=?", biz["id"], customer_phone)
            cid = cust["id"] if cust else _id()
            if not cust:
                self._db.execute("insert into customers values(?,?,?,?,?)", (cid, biz["id"], customer_name, customer_phone, now))
            mode = biz["autonomy_mode"]
            status = "pending_review" if mode == "conservative" else "assigned"
            tech = techs[0]["id"] if status == "assigned" else None
            jid, token = _id(), secrets.token_urlsafe(18)
            self._db.execute("insert into jobs values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (jid, biz["id"], cid, service_id, conversation_id, issue, address, locality,
                 _iso(start), _iso(end), status, tech, token, mode, source, now, now))
            self._event(jid, "booking_created", "agent", {"status": status, "technician_id": tech, "mode": mode})
            return True, {"ok": True, "job_id": jid, "status": status, "public_token": token}

        r = self._tx(run)
        if not r["ok"] and r["reason"] == "slot_unavailable":
            r["alternatives"] = self.available_slots(service_id, start.astimezone(IST).date())[:3]
        return r

    def _set_job(self, job_id: str, new_status: str | None, tech_id: str | None, actor: str, event: str) -> dict:
        def run():
            job = self._one("select * from jobs where id=?", job_id)
            if not job:
                return False, {"ok": False, "reason": "not_found"}
            target = new_status or ("assigned" if job["status"] in ("pending_review", "confirmed") else job["status"])
            if new_status and new_status not in TRANSITIONS[job["status"]]:
                return False, {"ok": False, "reason": "invalid_transition", "from": job["status"], "to": new_status}
            if job["status"] in ("completed", "cancelled"):
                return False, {"ok": False, "reason": "job_closed"}
            tech = tech_id or job["assigned_technician_id"]
            if target in ACTIVE and (tech_id or not tech):
                free = self.eligible(job["service_id"], _dt(job["scheduled_start"]), _dt(job["scheduled_end"]), job_id)
                pick = [t for t in free if t["id"] == tech_id] if tech_id else free
                if not pick:
                    return False, {"ok": False, "reason": "technician_unavailable" if tech_id else "slot_unavailable"}
                tech = pick[0]["id"]
            self._db.execute("update jobs set status=?, assigned_technician_id=?, updated_at=? where id=?",
                             (target, tech, _now(), job_id))
            self._event(job_id, event, actor, {"from": job["status"], "to": target, "technician_id": tech})
            return True, {"ok": True, "status": target, "technician_id": tech}

        return self._tx(run)

    def transition(self, job_id: str, new_status: str, actor: str = "owner") -> dict:
        return self._set_job(job_id, new_status, None, actor, "status_changed")

    def assign(self, job_id: str, technician_id: str, actor: str = "owner") -> dict:
        return self._set_job(job_id, None, technician_id, actor, "technician_assigned")

    def resolve_conversation(self, conversation_id: str, notes: str = "") -> dict:
        conv = self.get_conversation(conversation_id)
        if not conv:
            return {"ok": False, "reason": "not_found"}
        state = {**(conv.get("structured_state") or {}), "owner_resolved": True}
        if notes.strip():
            state["owner_notes"] = notes.strip()
        self.save_conversation(conversation_id, state, status="completed", channel=conv["channel"])
        return {"ok": True, "conversation_id": conversation_id, "status": "completed"}

    def update_business(
        self,
        *,
        name: str | None = None,
        start_hour: str | None = None,
        end_hour: str | None = None,
        autonomy_mode: str | None = None,
    ) -> dict:
        biz = self.business()
        hours = json.loads(biz["operating_hours"]) if isinstance(biz["operating_hours"], str) else dict(biz["operating_hours"])
        if start_hour:
            hours["start"] = start_hour
        if end_hour:
            hours["end"] = end_hour
        new_name = name.strip() if name and name.strip() else biz["name"]
        new_mode = autonomy_mode or biz["autonomy_mode"]
        with self._lock:
            self._db.execute(
                "update businesses set name=?, operating_hours=?, autonomy_mode=? where id=?",
                (new_name, json.dumps(hours), new_mode, biz["id"]),
            )
        return self.business()

    def update_service(self, service_id: str, *, active: bool | None = None, duration_minutes: int | None = None) -> dict:
        biz_id = self.business()["id"]
        row = self._one("select * from services where id=? and business_id=?", service_id, biz_id)
        if not row:
            return {"ok": False, "reason": "not_found"}
        new_active = int(active) if active is not None else row["active"]
        new_dur = duration_minutes if duration_minutes is not None else row["duration_minutes"]
        with self._lock:
            self._db.execute("update services set active=?, duration_minutes=? where id=?", (new_active, new_dur, service_id))
        updated = self._one("select id, name, description, duration_minutes, active from services where id=?", service_id)
        assert updated is not None
        return {"ok": True, "service": {**updated, "active": bool(updated["active"])}}

    def update_area(self, area_id: str, *, active: bool) -> dict:
        biz_id = self.business()["id"]
        row = self._one("select * from service_areas where id=? and business_id=?", area_id, biz_id)
        if not row:
            return {"ok": False, "reason": "not_found"}
        with self._lock:
            self._db.execute("update service_areas set active=? where id=?", (int(active), area_id))
        updated = self._one("select id, locality_name, aliases, active from service_areas where id=?", area_id)
        assert updated is not None
        return {"ok": True, "area": {**updated, "aliases": json.loads(updated["aliases"]), "active": bool(updated["active"])}}

    def add_area(self, locality_name: str, aliases: list[str]) -> dict:
        biz_id, aid = self.business()["id"], _id()
        clean_aliases = [a.strip().lower() for a in aliases if a.strip()]
        with self._lock:
            self._db.execute(
                "insert into service_areas values(?,?,?,?,1)",
                (aid, biz_id, locality_name.strip(), json.dumps(clean_aliases)),
            )
        return {"ok": True, "area": {"id": aid, "locality_name": locality_name.strip(), "aliases": clean_aliases, "active": True}}

    def update_technician(
        self,
        tech_id: str,
        *,
        active: bool | None = None,
        start_time: str | None = None,
        end_time: str | None = None,
        service_ids: list[str] | None = None,
    ) -> dict:
        biz_id = self.business()["id"]
        row = self._one("select * from technicians where id=? and business_id=?", tech_id, biz_id)
        if not row:
            return {"ok": False, "reason": "not_found"}
        def run():
            if active is not None:
                self._db.execute("update technicians set active=? where id=?", (int(active), tech_id))
            if start_time and end_time:
                self._db.execute(
                    "update technician_availability set start_time=?, end_time=? where technician_id=?",
                    (start_time, end_time, tech_id),
                )
            if service_ids is not None:
                self._db.execute("delete from technician_services where technician_id=?", (tech_id,))
                for sid in dict.fromkeys(service_ids):
                    self._db.execute("insert into technician_services values(?,?,?)", (_id(), tech_id, sid))
            return True, None
        self._tx(run)
        tech = next(t for t in self.technicians_roster() if t["id"] == tech_id)
        return {"ok": True, "technician": tech}


Store = SqliteStore  # back-compat name


# ---------------------------------------------------------------------------
class SupabaseStore(_Rules):
    """PostgREST/RPC client using the server-only secret key (bypasses RLS; never sent to the browser).
    Atomicity comes from the confirm_and_assign_booking RPC and the jobs exclusion constraint."""

    backend = "supabase"

    def __init__(self, url: str, secret_key: str) -> None:
        self._c = httpx.Client(base_url=url.rstrip("/") + "/rest/v1", timeout=15,
                               headers={"apikey": secret_key, "Content-Type": "application/json"})
        self._biz: dict | None = None
        self._services_cache: tuple[float, list[dict]] | None = None
        self._areas_cache: tuple[float, list[dict]] | None = None

    def _get(self, path: str, **params) -> list[dict]:
        r = self._c.get(path, params=params)
        r.raise_for_status()
        return r.json()

    def _write(self, method: str, path: str, body, **params) -> httpx.Response:
        return self._c.request(method, path, json=body, params=params, headers={"Prefer": "return=representation"})

    def _rpc(self, fn: str, body: dict):
        r = self._c.post(f"/rpc/{fn}", json=body)
        r.raise_for_status()
        return r.json()

    def business(self) -> dict:
        if self._biz is None:
            self._biz = self._get("businesses", select="*", limit=1)[0]
        return self._biz

    def all_services(self) -> list[dict]:
        return self._get(
            "services",
            select="id,name,description,duration_minutes,active",
            business_id=f"eq.{self.business()['id']}",
            order="name",
        )

    def services(self) -> list[dict]:
        now = _time.monotonic()
        if self._services_cache and now - self._services_cache[0] < 60.0:
            return self._services_cache[1]
        rows = self._get("services", select="id,name,description,duration_minutes",
                         business_id=f"eq.{self.business()['id']}", active="eq.true", order="name")
        self._services_cache = (now, rows)
        return rows

    def all_areas(self) -> list[dict]:
        return self._get(
            "service_areas",
            select="id,locality_name,aliases,active",
            business_id=f"eq.{self.business()['id']}",
            order="locality_name",
        )

    def areas(self) -> list[dict]:
        now = _time.monotonic()
        if self._areas_cache and now - self._areas_cache[0] < 60.0:
            return self._areas_cache[1]
        rows = self._get("service_areas", select="locality_name,aliases",
                         business_id=f"eq.{self.business()['id']}", active="eq.true", order="locality_name")
        self._areas_cache = (now, rows)
        return rows

    def technicians_roster(self) -> list[dict]:
        rows = self._get(
            "technicians",
            select="id,name,phone,active,technician_services(service_id,services(name)),technician_availability(day_of_week,start_time,end_time,active)",
            business_id=f"eq.{self.business()['id']}",
            order="name",
        )
        out = []
        for t in rows:
            ts = sorted(
                t.get("technician_services") or [],
                key=lambda x: ((x.get("services") or {}).get("name") or ""),
            )
            av = next((a for a in (t.get("technician_availability") or []) if a.get("active")), None)
            out.append({
                "id": t["id"],
                "name": t["name"],
                "phone": t.get("phone"),
                "active": bool(t.get("active", True)),
                "service_ids": [x["service_id"] for x in ts],
                "specialties": [(x.get("services") or {}).get("name", "") for x in ts if x.get("services")],
                "start_time": str(av["start_time"])[:5] if av else "09:00",
                "end_time": str(av["end_time"])[:5] if av else "19:00",
            })
        return out

    def jobs(self) -> list[dict]:
        return self._get("jobs", select="*", business_id=f"eq.{self.business()['id']}", order="scheduled_start")

    def jobs_detailed(self) -> list[dict]:
        rows = self._get(
            "jobs",
            select="*,customers(name,phone),services(name,duration_minutes),technicians(name,phone)",
            business_id=f"eq.{self.business()['id']}",
            order="scheduled_start",
        )
        out = []
        for r in rows:
            cust = r.get("customers") or {}
            svc = r.get("services") or {}
            tech = r.get("technicians") or {}
            out.append({
                **{k: v for k, v in r.items() if k not in ("customers", "services", "technicians")},
                "customer_name": cust.get("name"),
                "customer_phone": cust.get("phone"),
                "service_name": svc.get("name"),
                "duration_minutes": svc.get("duration_minutes"),
                "technician_name": tech.get("name"),
                "technician_phone": tech.get("phone"),
            })
        return out

    def conversations_list(self, limit: int = 100) -> list[dict]:
        rows = self._get(
            "conversations",
            select="id,channel,language,status,structured_state,livekit_room_name,ended_at,created_at,updated_at",
            business_id=f"eq.{self.business()['id']}",
            order="created_at.desc",
            limit=str(limit),
        )
        for r in rows:
            raw = r.get("structured_state")
            if not isinstance(raw, dict):
                r["structured_state"] = json.loads(raw) if raw else {}
        return rows

    def recent_events(self, limit: int = 30) -> list[dict]:
        rows = self._get(
            "job_events",
            select="id,job_id,event_type,actor_type,payload,created_at,jobs!inner(business_id,locality,services(name),customers(name))",
            **{"jobs.business_id": f"eq.{self.business()['id']}"},
            order="created_at.desc",
            limit=str(limit),
        )
        out = []
        for r in rows:
            job_meta = r.get("jobs") or {}
            raw = r.get("payload")
            payload = json.loads(raw) if isinstance(raw, str) else (raw or {})
            out.append({
                "id": r["id"],
                "job_id": r["job_id"],
                "event_type": r["event_type"],
                "actor_type": r["actor_type"],
                "payload": payload,
                "created_at": r["created_at"],
                "locality": job_meta.get("locality"),
                "service_name": (job_meta.get("services") or {}).get("name"),
                "customer_name": (job_meta.get("customers") or {}).get("name"),
            })
        return out

    def events(self, job_id: str) -> list[dict]:
        return self._get("job_events", select="*", job_id=f"eq.{job_id}", order="created_at")

    def _load(self, service_id: str, start: datetime, end: datetime):
        links = self._get("technician_services", select="technicians(id,name,active)", service_id=f"eq.{service_id}")
        techs = sorted((link["technicians"] for link in links if link["technicians"]["active"]), key=lambda t: t["name"])
        if not techs:
            return [], [], []
        ids = f"in.({','.join(t['id'] for t in techs)})"
        avail = self._get("technician_availability", select="*", technician_id=ids, active="eq.true")
        busy = self._c.get("jobs", params=[("select", "id,assigned_technician_id,scheduled_start,scheduled_end"),
                                           ("assigned_technician_id", ids), ("status", "in.(confirmed,assigned,in_progress)"),
                                           ("scheduled_start", f"lt.{_iso(end)}"), ("scheduled_end", f"gt.{_iso(start)}")])
        busy.raise_for_status()
        return techs, avail, busy.json()

    def job_status(self, job_id: str) -> dict | None:
        rows = self._get("jobs", id=f"eq.{job_id}",
                         select="job_id:id,status,scheduled_start,scheduled_end,locality,public_token,"
                                "services(name),technicians(name)")
        if not rows:
            return None
        r = rows[0]
        return {**{k: v for k, v in r.items() if k not in ("services", "technicians")},
                "service_name": r["services"]["name"], "technician_name": (r["technicians"] or {}).get("name")}

    def public_booking(self, token: str | None) -> dict | None:
        return self._rpc("get_public_booking_by_token", {"p_token": token}) if token else None

    def set_autonomy(self, mode: str) -> None:
        self._write("PATCH", "businesses", {"autonomy_mode": mode}, id=f"eq.{self.business()['id']}").raise_for_status()
        self._biz = None

    def save_conversation(self, conversation_id: str | None, state: dict, status: str = "active",
                          channel: str = "web_voice", livekit_room_name: str | None = None,
                          ended_at: str | None = None) -> str:
        patch: dict = {"structured_state": state, "status": status, "updated_at": _now()}
        if livekit_room_name is not None:
            patch["livekit_room_name"] = livekit_room_name
        if ended_at is not None:
            patch["ended_at"] = ended_at
        if conversation_id:
            r = self._write("PATCH", "conversations", patch, id=f"eq.{conversation_id}")
            r.raise_for_status()
            if r.json():
                return conversation_id
        body = {"id": conversation_id or _id(), "business_id": self.business()["id"], "channel": channel,
                "language": state.get("language", "hinglish"), "status": status, "structured_state": state}
        if livekit_room_name is not None:
            body["livekit_room_name"] = livekit_room_name
        if ended_at is not None:
            body["ended_at"] = ended_at
        r = self._write("POST", "conversations", body)
        r.raise_for_status()
        return r.json()[0]["id"]

    def get_conversation(self, conversation_id: str | None) -> dict | None:
        if not conversation_id:
            return None
        rows = self._get(
            "conversations",
            select="id,business_id,channel,language,status,structured_state,livekit_room_name,ended_at",
            id=f"eq.{conversation_id}",
        )
        if not rows:
            return None
        r = rows[0]
        if not isinstance(r.get("structured_state"), dict):
            r["structured_state"] = json.loads(r["structured_state"]) if r.get("structured_state") else {}
        return r

    def add_message(self, conversation_id: str, speaker: str, transcript: str,
                    source: str = "voice_transcript") -> None:
        text = transcript.strip()
        if not text:
            return
        if speaker not in ("customer", "agent", "system"):
            raise ValueError(f"Invalid speaker: {speaker}")
        if source not in ("voice_transcript", "text_fallback"):
            raise ValueError(f"Invalid source: {source}")
        self._write("POST", "conversation_messages",
                    {"conversation_id": conversation_id, "speaker": speaker, "transcript": text, "source": source}).raise_for_status()

    def messages(self, conversation_id: str) -> list[dict]:
        return self._get("conversation_messages", select="speaker,transcript,source,created_at",
                         conversation_id=f"eq.{conversation_id}", order="created_at")

    def create_booking(self, *, service_id: str, start: datetime, customer_name: str, customer_phone: str,
                       locality: str, address: str = "", issue: str = "", source: str = "web_voice",
                       conversation_id: str | None = None) -> dict:
        if start.tzinfo is None:
            raise ValueError("start must be timezone-aware")
        if not self.service(service_id) or not self.resolve_area(locality):
            return {"ok": False, "reason": "invalid_service_or_area", "alternatives": []}
        biz = self.business()["id"]
        c = self._c.post("customers", params={"on_conflict": "business_id,phone"},
                         headers={"Prefer": "resolution=merge-duplicates,return=representation"},
                         json={"business_id": biz, "name": customer_name, "phone": customer_phone})
        c.raise_for_status()
        r = self._rpc("confirm_and_assign_booking", {
            "p_business_id": biz, "p_customer_id": c.json()[0]["id"], "p_service_id": service_id,
            "p_conversation_id": conversation_id, "p_issue": issue, "p_address": address, "p_locality": locality,
            "p_start": start.isoformat(), "p_source": source})
        if not r.get("ok") and r.get("reason") == "slot_unavailable":
            r["alternatives"] = self.available_slots(service_id, start.astimezone(IST).date())[:3]
        return r

    def _set_job(self, job_id: str, new_status: str | None, tech_id: str | None, actor: str, event: str) -> dict:
        rows = self._get("jobs", select="*", id=f"eq.{job_id}")
        if not rows:
            return {"ok": False, "reason": "not_found"}
        job = rows[0]
        if job["status"] in ("completed", "cancelled"):
            return {"ok": False, "reason": "job_closed"}
        target = new_status or ("assigned" if job["status"] in ("pending_review", "confirmed") else job["status"])
        if new_status and new_status not in TRANSITIONS[job["status"]]:
            return {"ok": False, "reason": "invalid_transition", "from": job["status"], "to": new_status}
        tech = tech_id or job["assigned_technician_id"]
        if target in ACTIVE and (tech_id or not tech):
            free = self.eligible(job["service_id"], _dt(job["scheduled_start"]), _dt(job["scheduled_end"]), job_id)
            pick = [t for t in free if t["id"] == tech_id] if tech_id else free
            if not pick:
                return {"ok": False, "reason": "technician_unavailable" if tech_id else "slot_unavailable"}
            tech = pick[0]["id"]
        # Optimistic: only update if status unchanged; the exclusion constraint blocks any overlap race.
        r = self._write("PATCH", "jobs", {"status": target, "assigned_technician_id": tech, "updated_at": _now()},
                        id=f"eq.{job_id}", status=f"eq.{job['status']}")
        if r.status_code >= 400:
            if r.json().get("code") == "23P01":
                return {"ok": False, "reason": "slot_unavailable"}
            r.raise_for_status()
        if not r.json():
            return {"ok": False, "reason": "conflict_retry"}
        self._write("POST", "job_events", {"job_id": job_id, "event_type": event, "actor_type": actor,
                    "payload": {"from": job["status"], "to": target, "technician_id": tech}}).raise_for_status()
        return {"ok": True, "status": target, "technician_id": tech}

    def transition(self, job_id: str, new_status: str, actor: str = "owner") -> dict:
        return self._set_job(job_id, new_status, None, actor, "status_changed")

    def assign(self, job_id: str, technician_id: str, actor: str = "owner") -> dict:
        return self._set_job(job_id, None, technician_id, actor, "technician_assigned")

    def resolve_conversation(self, conversation_id: str, notes: str = "") -> dict:
        conv = self.get_conversation(conversation_id)
        if not conv:
            return {"ok": False, "reason": "not_found"}
        state = {**(conv.get("structured_state") or {}), "owner_resolved": True}
        if notes.strip():
            state["owner_notes"] = notes.strip()
        self.save_conversation(conversation_id, state, status="completed", channel=conv["channel"])
        return {"ok": True, "conversation_id": conversation_id, "status": "completed"}

    def update_business(
        self,
        *,
        name: str | None = None,
        start_hour: str | None = None,
        end_hour: str | None = None,
        autonomy_mode: str | None = None,
    ) -> dict:
        biz = self.business()
        hours = json.loads(biz["operating_hours"]) if isinstance(biz["operating_hours"], str) else dict(biz["operating_hours"])
        if start_hour:
            hours["start"] = start_hour
        if end_hour:
            hours["end"] = end_hour
        patch: dict = {"operating_hours": hours}
        if name and name.strip():
            patch["name"] = name.strip()
        if autonomy_mode:
            patch["autonomy_mode"] = autonomy_mode
        self._write("PATCH", "businesses", patch, id=f"eq.{biz['id']}").raise_for_status()
        self._biz = None
        return self.business()

    def update_service(self, service_id: str, *, active: bool | None = None, duration_minutes: int | None = None) -> dict:
        biz_id = self.business()["id"]
        patch: dict = {}
        if active is not None:
            patch["active"] = active
        if duration_minutes is not None:
            patch["duration_minutes"] = duration_minutes
        r = self._write("PATCH", "services", patch, id=f"eq.{service_id}", business_id=f"eq.{biz_id}")
        r.raise_for_status()
        rows = r.json()
        if not rows:
            return {"ok": False, "reason": "not_found"}
        self._services_cache = None
        row = rows[0]
        return {"ok": True, "service": {"id": row["id"], "name": row["name"], "description": row.get("description"),
                                        "duration_minutes": row["duration_minutes"], "active": bool(row["active"])}}

    def update_area(self, area_id: str, *, active: bool) -> dict:
        biz_id = self.business()["id"]
        r = self._write("PATCH", "service_areas", {"active": active}, id=f"eq.{area_id}", business_id=f"eq.{biz_id}")
        r.raise_for_status()
        rows = r.json()
        if not rows:
            return {"ok": False, "reason": "not_found"}
        self._areas_cache = None
        row = rows[0]
        return {"ok": True, "area": {"id": row["id"], "locality_name": row["locality_name"],
                                     "aliases": row["aliases"], "active": bool(row["active"])}}

    def add_area(self, locality_name: str, aliases: list[str]) -> dict:
        biz_id = self.business()["id"]
        clean_aliases = [a.strip().lower() for a in aliases if a.strip()]
        r = self._write("POST", "service_areas", {
            "business_id": biz_id,
            "locality_name": locality_name.strip(),
            "aliases": clean_aliases,
            "active": True,
        })
        r.raise_for_status()
        self._areas_cache = None
        row = r.json()[0]
        return {"ok": True, "area": {"id": row["id"], "locality_name": row["locality_name"],
                                     "aliases": row["aliases"], "active": bool(row["active"])}}

    def update_technician(
        self,
        tech_id: str,
        *,
        active: bool | None = None,
        start_time: str | None = None,
        end_time: str | None = None,
        service_ids: list[str] | None = None,
    ) -> dict:
        biz_id = self.business()["id"]
        existing = self._get("technicians", select="id", id=f"eq.{tech_id}", business_id=f"eq.{biz_id}")
        if not existing:
            return {"ok": False, "reason": "not_found"}
        if active is not None:
            self._write("PATCH", "technicians", {"active": active}, id=f"eq.{tech_id}").raise_for_status()
        if start_time and end_time:
            self._write(
                "PATCH",
                "technician_availability",
                {"start_time": start_time, "end_time": end_time},
                technician_id=f"eq.{tech_id}",
            ).raise_for_status()
        if service_ids is not None:
            self._c.delete("technician_services", params={"technician_id": f"eq.{tech_id}"}).raise_for_status()
            unique_ids = list(dict.fromkeys(service_ids))
            if unique_ids:
                self._write(
                    "POST",
                    "technician_services",
                    [{"technician_id": tech_id, "service_id": sid} for sid in unique_ids],
                ).raise_for_status()
        tech = next(t for t in self.technicians_roster() if t["id"] == tech_id)
        return {"ok": True, "technician": tech}


@lru_cache
def get_store() -> SqliteStore | SupabaseStore:
    from backend.config import get_settings

    s = get_settings()
    if s.supabase_server_configured:
        return SupabaseStore(s.supabase_url, s.supabase_service_role_key.get_secret_value())  # type: ignore[arg-type,union-attr]
    return SqliteStore(s.kaarya_sqlite_path)
