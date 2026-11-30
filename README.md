# Kaarya.ai

> **Every request, in good hands.**  
> A voice-first AI operations companion built for small Indian home-service businesses (demo business: **Shree Plumbing Services**, Mumbai · `Asia/Kolkata`).

---

## 1. Product Overview

Customers speak naturally in **Hindi, Hinglish, or Indian English** inside the browser (`/book`), while deterministic server-side business rules validate plumbing scope, Mumbai coverage areas, real `Asia/Kolkata` technician schedules, explicit booking read-back confirmation, atomic slot locking, and owner escalation (`/dashboard`).

### Key Application Routes
- **`/`** — Interactive product walkthrough, 4-stage workflow explorer, and autonomy mode simulator (`Conservative` · `Balanced` · `Autonomous`).
- **`/book`** — Customer WebRTC voice desk (Aparna) with live listening/thinking/speaking states, mute & hang-up, live Hinglish transcript, clickable IST slots, confirmation read-back card, and unified text fallback.
- **`/booking/:token`** — Scoped public confirmation page backed by an opaque token (`get_public_booking_by_token`), exposing only first names, service, locality, IST slot window, and status.
- **`/dashboard`** — Owner Operations Desk: Overview KPIs, `Needs Your Attention` escalation/approval queue, Today's Schedule, Incoming Requests + transcripts, Technician Availability, Job Dispatch + Reassignment + Status Transitions, append-only Event History, Part 19 Product Metrics, Part 17 Business Settings, and an optional **Split Demo View** embedding `/book`.

---

## 2. Architecture

```mermaid
flowchart LR
  Browser["Browser SPA (React 19 + LiveKit Client)"] -->|WebRTC Audio + Data| LiveKit["LiveKit Cloud Room"]
  Browser -->|HTTP JSON| FastAPI["FastAPI Backend (:3000 / :8000)"]
  LiveKit <--> Agent["Python 3.12 LiveKit Agent (agent/main.py)"]
  Agent -->|STT FallbackAdapter| STT["Sarvam Saaras v4 -> Deepgram -> AssemblyAI"]
  Agent -->|LLM FallbackAdapter| LLM["Gemini 2.5 Flash (OpenRouter / Google) -> Sarvam 105B"]
  Agent -->|TTS FallbackAdapter| TTS["Sarvam Bulbul v4 (Aparna 24kHz) -> v3 -> Cartesia"]
  Agent -->|X-Kaarya-Agent-Secret| FastAPI
  FastAPI -->|Deterministic Rules & Locks| Store["Supabase Postgres (RLS + RPC + btree_gist) OR SQLite Zero-Key Store"]
```

### Core Architectural Guarantees
- **LLM proposes, backend disposes:** Gemini handles natural Hinglish conversation and invokes protected `@function_tool` endpoints (`X-Kaarya-Agent-Secret`). All availability, area validation, confirmation gating, and slot locking run deterministically in Python (`backend/engine.py`) and Postgres (`confirm_and_assign_booking`).
- **Atomic anti-double-booking:** Postgres enforces `jobs_no_overlapping_technician_slots` (`EXCLUDE USING gist`) paired with `FOR UPDATE OF t SKIP LOCKED`; the zero-key `SqliteStore` mirrors the rule inside serialized `BEGIN IMMEDIATE` transactions.
- **No silent fake confirmations:** Failed backend tool calls, depleted keys, or missing credentials return honest diagnostics and never emit confirmation UI events.

---

## 3. Tech Stack

- **Frontend:** React 19, TypeScript, Vite 6, Tailwind CSS v4, `@livekit/components-react`, `livekit-client`, `@supabase/supabase-js`, `lucide-react`
- **Voice Agent:** Python 3.12 (`uv`), `livekit-agents` (`AgentServer`), `silero` VAD, Sarvam AI (`saaras:v4` STT, `bulbul:v4-flash` TTS), OpenRouter / Google Gemini, Deepgram / AssemblyAI / Cartesia fallbacks
- **Backend API:** FastAPI, Pydantic v2, `pydantic-settings`, `httpx`
- **Database:** Supabase Postgres (12 tables, RLS, `btree_gist`, Realtime) + Zero-Key stdlib `sqlite3` demo store
- **Verification & Linting:** `pytest`, `vitest`, Testing Library, `tsc`, `ruff`, `eslint`

---

## 4. Zero-Key Demo Mode vs. Live Mode

| Capability | Zero-Key Demo Mode (no `.env`) | Live Mode (`.env` keys set) |
| :--- | :--- | :--- |
| App boot (`docker compose up`) | Starts immediately on `http://localhost:3000` | Starts immediately on `http://localhost:3000` |
| Persistence | Local `.data/kaarya.sqlite3` with dynamic `Asia/Kolkata` seed | Live Supabase Postgres + Realtime |
| Booking Engine, Slots, Locks, `/booking/:token`, `/dashboard` | Full real execution via `SqliteStore` | Full real execution via `SupabaseStore` |
| `/book` Voice WebRTC Session | Shows honest `"Key not set"` banner; unified text fallback works | Real browser microphone -> LiveKit -> Sarvam -> Gemini -> Sarvam TTS |
| `/book` Text Fallback | Deterministic Hinglish parser + booking engine | Gemini structured extraction + deterministic booking engine |

---

## 5. Running the Application

### Option A: One-Command Docker Compose (Zero-Key Ready)
Runs even with **no `.env` file and zero secrets**:
```bash
docker compose up --build
```
Open **`http://localhost:3000`**.

### Option B: Local Development
Install dependencies:
```bash
npm install
uv sync --dev
```
Copy `.env.example` to `.env` if enabling Live Mode integrations, then start the 3 services:
```bash
# 1. FastAPI Backend (:8000)
uv run uvicorn backend.main:app --reload --port 8000

# 2. LiveKit Voice Agent Worker (optional in Demo Mode)
uv run python -m agent.main dev

# 3. Vite Frontend Dev Server (:5173)
npm run dev
```
Open **`http://localhost:5173`**.

---

## 6. Provider Setup (Live Mode)

1. **Supabase**
   - Apply the SQL migrations in order in the Supabase SQL Editor (or via Supabase CLI):
     1. `supabase/migrations/20261130000001_initial_schema.sql` (12 tables, `btree_gist`, append-only `job_events` trigger)
     2. `supabase/migrations/20261130000002_rls_and_rpcs.sql` (RLS on all 12 tables, `confirm_and_assign_booking`, `get_public_booking_by_token`, Realtime publication)
     3. `supabase/migrations/20261130000003_fix_pgcrypto_schema.sql` (`extensions.gen_random_bytes(18)`)
   - Seed fictional **Shree Plumbing Services** data dynamically relative to current IST date: run `supabase/seed.sql`.
   - Set `VITE_SUPABASE_URL`, `VITE_SUPABASE_PUBLISHABLE_KEY`, and server-only `SUPABASE_SECRET_KEY`.
2. **Sarvam AI**
   - Set `SARVAM_API_KEY`. Defaults: `SARVAM_STT_MODE=auto` (`saaras:v4` `codemix`), `SARVAM_TTS_MODEL=bulbul:v4-flash`, `SARVAM_TTS_SPEAKER=aparna_hi_customer` at `24000 Hz`.
3. **Gemini LLM (OpenRouter / Google AI Studio)**
   - Set `OPENROUTER_API_KEY` (and/or `GEMINI_API_KEY`). Defaults to `GEMINI_MODEL=google/gemini-2.5-flash` with fallback chain `google/gemini-3-flash-preview` -> direct `gemini-2.5-flash` -> `sarvam-105b`.
4. **LiveKit Cloud**
   - Set `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`. Tokens are minted server-side at `/api/livekit/token` with 15-minute TTL and explicit dispatch to `kaarya-voice-agent`.

---

## 7. Environment Variables

See `.env.example` for placeholders. Real `.env` files are gitignored and never committed.

| Scope | Variables | Browser Exposed? |
| :--- | :--- | :--- |
| Frontend (Vite) | `VITE_SUPABASE_URL`, `VITE_SUPABASE_PUBLISHABLE_KEY`, optional `VITE_LIVEKIT_URL` | Yes (public keys only) |
| LiveKit & Voice | `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`, `SARVAM_API_KEY`, `OPENROUTER_API_KEY`, `GEMINI_API_KEY`, `GEMINI_MODEL` | **Never** |
| Optional Fallbacks | `DEEPGRAM_API_KEY`, `ASSEMBLYAI_API_KEY`, `CARTESIA_API_KEY`, `INWORLD_API_KEY`, `ENABLE_INWORLD_TTS` | **Never** |
| Backend & DB Secrets | `KAARYA_BACKEND_URL`, `KAARYA_AGENT_SHARED_SECRET`, `SUPABASE_SECRET_KEY`, `KAARYA_SQLITE_PATH` | **Never** |

---

## 8. Tests, Linting & Typechecking

```bash
# Backend unit, concurrency, resilience & acceptance suite (pytest)
uv run pytest tests -q

# Frontend UI, booking lock & accessibility suite (vitest)
npm test

# Python linting (ruff) & TypeScript/React linting (eslint)
npm run lint:py
npm run lint

# TypeScript strict check & production Vite build
npm run typecheck && npm run build
```

Optional live verification scripts (require populated `.env`):
- `uv run python scripts/verify_supabase_live.py`
- `uv run python scripts/verify_voice_stack.py`

---

## 9. Known Limitations & Out-of-Scope Notes

- **No PSTN / Telephony / SIP numbers:** Calls run directly over browser WebRTC (`LiveKit`). Missed-call PSTN metrics are excluded by design; SIP trunking path is documented in `docs/integration-notes.md`.
- **Single-tenant demo `/dashboard`:** `/api/owner/*` endpoints operate against the configured single business without an owner login gate so hackathon judges can inspect Demo & Live modes immediately; add Supabase Auth JWT verification on `/api/owner/*` before multi-business production deployment.
- **No WhatsApp Business API, live GPS, payments, or technician app** (explicitly out of MVP scope).
- **Fictional demo seed:** Seeded business (**Shree Plumbing Services**), technicians, and sample jobs are fictional and computed relative to the current date in `Asia/Kolkata`.
