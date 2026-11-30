# Kaarya.ai — UX Flows

## 1. Customer Voice Booking (`/book`)
1. Customer lands on `/book` (or enters via `/` Welcome screen).
2. Left panel shows Shree Plumbing Services' hours (`9 AM – 7 PM IST`), 5 covered Mumbai localities, and 5 services with durations.
3. Right **Aparna · Voice Reception Desk** displays the 4-step call flow, opening Hinglish greeting, **Talk to Kaarya.ai** button, and clickable Hinglish conversation starter chips.
4. On tapping **Talk to Kaarya.ai**, the browser requests microphone permission, fetches a short-lived LiveKit JWT from `POST /api/livekit/token`, and connects WebRTC (`connecting` → `listening` → `thinking` → `speaking`).
5. Customer speaks naturally in Hindi/Hinglish and can interrupt mid-turn, mute/unmute, or end call cleanly.
6. If microphone access is denied or LiveKit fails, the **Text Fallback** drawer opens using the same conversation state (backend tools wired in Phases 4–5).

## 2. Escalation & Safety Flow
- Unsupported areas, unsupported services, unavailable slots, urgent flooding, or suspected gas/electrical hazards stop automated booking, advise immediate safety steps if hazardous, and surface in the owner's `AttentionQueue`.

## 3. Public Customer Confirmation (`/booking/:token`)
- Uses `ConfirmationScreen` (`bookingConfirmed` animation + `BookingSummary` + assigned `TechnicianCard`) scoped strictly to opaque public tokens.

## 4. Owner Operations Dashboard (`/dashboard`)
- Shows daily workload metrics, Today's Schedule, `AttentionQueue` for exceptions, `TechnicianCard` availability, and Job Detail with `JobTimeline` and manual reassignment.
