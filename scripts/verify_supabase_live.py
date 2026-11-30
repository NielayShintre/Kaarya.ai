"""Live Supabase check. Reads .env; never prints secrets. Test jobs are cancelled afterwards
(job_events is append-only, so rows can't be deleted)."""
import concurrent.futures as cf
import os
import sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import httpx
from dotenv import dotenv_values

env = {**dotenv_values(".env"), **os.environ}
URL = env["VITE_SUPABASE_URL"].rstrip("/") + "/rest/v1"
SEC = {"apikey": env["SUPABASE_SECRET_KEY"], "Content-Type": "application/json"}
ANON = {"apikey": env["VITE_SUPABASE_PUBLISHABLE_KEY"], "Content-Type": "application/json"}
fails = []


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name, detail)
    if not ok:
        fails.append(name)


def get(path, h=SEC):
    return httpx.get(f"{URL}/{path}", headers=h, timeout=20)


def rpc(fn, body, h=SEC):
    return httpx.post(f"{URL}/rpc/{fn}", headers=h, json=body, timeout=30)

counts = {t: len(get(f"{t}?select=id").json()) for t in
          ["businesses", "services", "service_areas", "technicians", "technician_services", "technician_availability", "jobs", "job_events"]}
print(counts)
check("seed rows", counts["businesses"] >= 1 and counts["services"] >= 5 and counts["technicians"] >= 5 and counts["service_areas"] >= 5)

biz = get("businesses?select=id,name,autonomy_mode&limit=1").json()[0]
svc = {s["name"]: s for s in get(f"services?business_id=eq.{biz['id']}&select=id,name").json()}
pump = svc["Water pump repair"]["id"]  # 3 eligible technicians

# RLS: anon sees nothing
for t in ["jobs", "customers", "conversations", "job_events", "businesses"]:
    r = get(f"{t}?select=id&limit=1", ANON)
    check(f"anon cannot read {t}", r.status_code in (401, 403) or r.json() == [], f"status={r.status_code}")
check("anon cannot call booking RPC", rpc("confirm_and_assign_booking", {}, ANON).status_code in (401, 403, 404))
check("anon bogus token -> null", rpc("get_public_booking_by_token", {"p_token": "nope"}, ANON).json() is None)

# Atomic booking + race
ist = ZoneInfo("Asia/Kolkata")
start = (datetime.now(ist) + timedelta(days=9)).replace(hour=12, minute=0, second=0, microsecond=0)
cust = httpx.post(f"{URL}/customers?on_conflict=business_id,phone", headers={**SEC, "Prefer": "resolution=merge-duplicates,return=representation"},
                  json={"business_id": biz["id"], "name": "LiveTest Customer", "phone": "+91 00000 99999"}, timeout=20).json()[0]["id"]
def book(_):
    return rpc("confirm_and_assign_booking", {"p_business_id": biz["id"], "p_customer_id": cust, "p_service_id": pump,
        "p_conversation_id": None, "p_issue": "LIVE TEST", "p_address": "test", "p_locality": "Juhu",
        "p_start": start.isoformat(), "p_source": "web_voice"}).json()
with cf.ThreadPoolExecutor(6) as ex:
    res = list(ex.map(book, range(6)))
ok = [r for r in res if r.get("ok")]
print(res[:2])
techs = len(get(f"technician_services?service_id=eq.{pump}&select=id").json())
check("race: wins == eligible technicians (never more)", len(ok) == techs, f"{len(ok)} wins / {techs} techs")
check("losers get slot_unavailable", all(r.get("reason") == "slot_unavailable" for r in res if not r.get("ok")))

jobs = get("jobs?conversation_id=is.null&issue_description=eq.LIVE%20TEST&select=id,assigned_technician_id,status,public_token").json()
assigned = [j["assigned_technician_id"] for j in jobs if j["status"] in ("assigned", "confirmed")]
check("no technician double-booked", len(assigned) == len(set(assigned)))

if ok:
    pub = rpc("get_public_booking_by_token", {"p_token": ok[0]["public_token"]}, ANON).json()
    check("anon token lookup returns safe fields only", pub and "technician_first_name" in pub and "customer_id" not in pub and "phone" not in str(pub), str(sorted(pub or {})))
    ev = get(f"job_events?job_id=eq.{ok[0]['job_id']}&select=event_type").json()
    check("job_event written", [e["event_type"] for e in ev] == ["booking_created"])
    d = httpx.delete(f"{URL}/job_events?job_id=eq.{ok[0]['job_id']}", headers=SEC, timeout=20)
    check("job_events append-only (delete blocked)", d.status_code >= 400)

# direct overlapping insert must hit the exclusion constraint
if jobs:
    j = next((x for x in jobs if x["assigned_technician_id"]), None)
    if j:
        full = get(f"jobs?id=eq.{j['id']}&select=*").json()[0]
        dup = {k: full[k] for k in ["business_id", "customer_id", "service_id", "scheduled_start", "scheduled_end", "assigned_technician_id"]}
        r = httpx.post(f"{URL}/jobs", headers=SEC, json={**dup, "status": "assigned", "public_token": "dup-live-test"}, timeout=20)
        check("exclusion constraint blocks overlap", r.json().get("code") == "23P01", f"status={r.status_code}")

# cleanup: cancel test jobs (frees slots)
for j in jobs:
    httpx.patch(f"{URL}/jobs?id=eq.{j['id']}", headers=SEC, json={"status": "cancelled"}, timeout=20)
print("cleanup: cancelled", len(jobs), "test jobs")
print("FAILED:" if fails else "ALL PASSED", fails)
sys.exit(1 if fails else 0)
