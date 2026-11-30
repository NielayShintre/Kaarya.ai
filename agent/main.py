from __future__ import annotations

import asyncio
import datetime as dt
import json
import logging
import os
import time
import uuid
from typing import Any, Awaitable, Callable, Coroutine, Optional
from zoneinfo import ZoneInfo

import httpx
from dotenv import load_dotenv
from pydantic import ValidationError
from backend.engine import ConversationState
from livekit.agents import (
    Agent,
    AgentServer,
    AgentSession,
    JobContext,
    RunContext,
    cli,
    function_tool,
    llm as lk_llm,
    stt as lk_stt,
    tts as lk_tts,
)
from livekit.plugins import (
    assemblyai,
    cartesia,
    deepgram,
    google,
    inworld,
    openai,
    sarvam,
    silero,
)

from agent.prompts import build_agent_instructions
from backend.config import Settings, get_settings

load_dotenv()

logger = logging.getLogger("kaarya.agent")

OPENING_GREETING = (
    "Namaste! Shree Plumbing Services mein aapka swagat hai. "
    "Bataiye, plumbing mein kya problem aa rahi hai?"
)

VALID_REVIEW_REASONS = {
    "unsupported_service",
    "out_of_area",
    "no_availability",
    "special_appointment",
    "uncertain_details",
    "complaint",
    "dispute",
    "human_request",
    "urgent",
    "gas_hazard",
    "scheduling_conflict",
}

_NULL_TOKENS = {"", "null", "none", "nil", "undefined", "n/a", "na"}
VALID_UNCERTAIN_FIELDS = {
    "service_requested",
    "problem_description",
    "customer_name",
    "customer_phone",
    "locality",
    "service_address",
    "preferred_date",
    "preferred_time_window",
    "selected_slot",
}


def _clean_str(val: Optional[str]) -> Optional[str]:
    if val is None:
        return None
    text = str(val).strip()
    if text.lower() in _NULL_TOKENS:
        return None
    return text


def _format_slot_ist_label(slot_iso: str) -> str:
    try:
        parsed = dt.datetime.fromisoformat(slot_iso)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=ZoneInfo("Asia/Kolkata"))
        return parsed.astimezone(ZoneInfo("Asia/Kolkata")).strftime("%d %b, %I:%M %p IST")
    except Exception:
        return slot_iso


class BackendToolClient:
    """Thin authenticated async client calling the FastAPI /api/agent/* endpoints."""

    def __init__(
        self,
        base_url: str,
        secret: str,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            headers={"X-Kaarya-Agent-Secret": secret},
            timeout=10.0,
            transport=transport,
        )

    async def request(self, method: str, path: str, json_body: dict | None = None) -> tuple[int, Any]:
        try:
            resp = await self._client.request(method, path, json=json_body)
            data = resp.json() if resp.content else {}
            return resp.status_code, data
        except httpx.HTTPError as exc:
            logger.warning("Backend tool HTTP error (%s %s): %s", method, path, exc)
            return 503, {"ok": False, "error": f"Backend unreachable: {type(exc).__name__}"}

    async def aclose(self) -> None:
        await self._client.aclose()


class KaaryaVoiceAgent(Agent):
    """Conversational voice agent wired to all 11 deterministic backend tools."""

    def __init__(
        self,
        backend: BackendToolClient,
        *,
        business_name: str = "Shree Plumbing Services",
        today_ist: str | None = None,
        conversation_id: str | None = None,
        room_name: str | None = None,
        publish_event: Callable[[dict], Awaitable[None]] | None = None,
    ) -> None:
        super().__init__(
            instructions=build_agent_instructions(business_name=business_name, today_ist=today_ist)
        )
        self.backend = backend
        self.conversation_id = conversation_id or str(uuid.uuid4())
        self.room_name = room_name
        self.terminal_status: str | None = None
        self.publish_event = publish_event
        self._bg_tasks: set[asyncio.Task[Any]] = set()
        self._sync_lock = asyncio.Lock()
        self.state: dict[str, Any] = {
            "intent": "book_service",
            "language": "hinglish",
            "urgency": "normal",
            "customer_confirmed": False,
            "uncertain_fields": [],
        }

    def _spawn(self, coro: Coroutine[Any, Any, Any]) -> asyncio.Task[Any]:
        task = asyncio.create_task(coro)
        self._bg_tasks.add(task)
        task.add_done_callback(self._bg_tasks.discard)
        return task

    async def flush(self) -> None:
        if self._bg_tasks:
            await asyncio.gather(*list(self._bg_tasks), return_exceptions=True)

    async def _emit(self, payload: dict[str, Any]) -> None:
        if self.publish_event is not None:
            await self.publish_event(payload)

    async def _sync_conversation(self, candidate: dict[str, Any], status: str | None = None) -> tuple[int, Any]:
        async with self._sync_lock:
            body: dict[str, Any] = {
                "conversation_id": self.conversation_id,
                "channel": "web_voice",
                "status": status or self.terminal_status or "active",
                "state": candidate,
            }
            if self.room_name:
                body["livekit_room_name"] = self.room_name
            code, data = await self.backend.request("POST", "/api/agent/conversation", body)
            if code == 200 and isinstance(data, dict) and data.get("conversation_id"):
                self.conversation_id = data["conversation_id"]
            return code, data

    async def llm_node(self, chat_ctx, tools, model_settings):
        for attempt in range(2):
            emitted = False
            async for chunk in Agent.default.llm_node(self, chat_ctx, tools, model_settings):
                if isinstance(chunk, str):
                    if chunk:
                        emitted = True
                else:
                    delta = getattr(chunk, "delta", None)
                    if delta and (getattr(delta, "content", None) or getattr(delta, "tool_calls", None)):
                        emitted = True
                yield chunk
            if emitted:
                return
            if attempt == 0:
                logger.warning("Empty LLM stream (0 tokens / 0 tool calls); retrying turn once.")

    @function_tool(description="Get business operating hours, autonomy mode, supported services, covered areas, and today's IST date.")
    async def get_business_configuration(self, context: RunContext) -> str:
        _, data = await self.backend.request("GET", "/api/agent/business")
        return json.dumps(data)

    @function_tool(description="List supported plumbing services and durations.")
    async def get_supported_services(self, context: RunContext) -> str:
        _, data = await self.backend.request("GET", "/api/agent/services")
        return json.dumps(data)

    @function_tool(description="Check if a Mumbai locality/area is covered by the business. Automatically notifies owner if outside coverage.")
    async def check_service_area(
        self,
        context: RunContext,
        locality_text: str,
        service_requested: Optional[str] = None,
        problem_description: Optional[str] = None,
    ) -> str:
        clean_locality = _clean_str(locality_text) or ""
        clean_service = _clean_str(service_requested)
        clean_problem = _clean_str(problem_description)
        code, data = await self.backend.request("POST", "/api/agent/service-area", {"text": clean_locality})
        if code == 200 and isinstance(data, dict):
            extra: dict[str, Any] = {}
            if clean_service:
                extra["service_requested"] = clean_service
            if clean_problem:
                extra["problem_description"] = clean_problem
            if data.get("covered") and data.get("locality"):
                candidate = {**self.state, **extra, "locality": data["locality"]}
                self.state = candidate
                self._spawn(self._sync_conversation(candidate))
                await self._emit({
                    "type": "draft_updated",
                    "conversation_id": self.conversation_id,
                    "state": self.state,
                })
            elif not data.get("covered"):
                self.terminal_status = "escalated"
                esc_state = {**self.state, **extra, "locality": clean_locality or self.state.get("locality")}
                self.state = esc_state
                await self._emit({
                    "type": "booking_outcome",
                    "outcome": "escalated",
                    "reason": "out_of_area",
                    "conversation_id": self.conversation_id,
                })
                self._spawn(self.backend.request("POST", "/api/agent/review", {
                    "conversation_id": self.conversation_id,
                    "channel": "web_voice",
                    "reason": "out_of_area",
                    "state": esc_state,
                }))
                return json.dumps({
                    "covered": False,
                    "escalated": True,
                    "covered_areas": data.get("covered_areas"),
                })
        return json.dumps(data)

    @function_tool(description="Get real available appointment slots for a plumbing service on date YYYY-MM-DD and optional window (morning, afternoon, evening, any).")
    async def get_available_slots(
        self,
        context: RunContext,
        service: str,
        date_yyyy_mm_dd: str,
        window: str = "any",
    ) -> str:
        clean_service = _clean_str(service) or self.state.get("service_requested") or ""
        clean_date = _clean_str(date_yyyy_mm_dd) or ""
        clean_window = (_clean_str(window) or "any").lower()
        win = clean_window if clean_window in ("morning", "afternoon", "evening", "any") else "any"
        code, data = await self.backend.request(
            "POST",
            "/api/agent/slots",
            {"service": clean_service, "date": clean_date, "window": win},
        )
        if code == 200 and isinstance(data, dict):
            candidate = {
                **self.state,
                "service_requested": data.get("service", clean_service),
                "preferred_date": data.get("date", clean_date) or self.state.get("preferred_date"),
                "preferred_time_window": win,
            }
            try:
                candidate = ConversationState(**candidate).model_dump(mode="json")
            except ValidationError:
                candidate = {**self.state, "service_requested": data.get("service", clean_service)}
            self.state = candidate
            self._spawn(self._sync_conversation(candidate))
            await self._emit({
                "type": "draft_updated",
                "conversation_id": self.conversation_id,
                "state": self.state,
            })
            await self._emit({
                "type": "slots_available",
                "service": data.get("service", clean_service),
                "date": data.get("date", clean_date),
                "slots": data.get("slots", []),
            })
        return json.dumps(data)

    @function_tool(description="Check which technicians are eligible and free for a service at an ISO start time.")
    async def find_eligible_technicians(self, context: RunContext, service: str, slot_iso: str) -> str:
        _, data = await self.backend.request(
            "POST",
            "/api/agent/technicians",
            {"service": _clean_str(service) or "", "start": _clean_str(slot_iso) or ""},
        )
        return json.dumps(data)

    def _merge_validated_fields(
        self,
        base_state: dict[str, Any],
        raw_updates: dict[str, Optional[str]],
        *,
        uncertain_fields_csv: Optional[str] = None,
    ) -> tuple[dict[str, Any], dict[str, str], bool]:
        working = dict(base_state)
        rejected: dict[str, str] = {}
        critical_changed = False

        for k, raw_val in raw_updates.items():
            val = _clean_str(raw_val)
            if val is None:
                continue
            try:
                validated_step = ConversationState(**{**working, k: val})
                normalized = validated_step.model_dump(mode="json")
                if k in ("service_requested", "locality", "service_address", "customer_phone", "selected_slot") and base_state.get(k) != normalized.get(k):
                    critical_changed = True
                working[k] = normalized.get(k)
            except ValidationError as exc:
                rejected[k] = str(exc.errors()[0]["msg"])

        if uncertain_fields_csv is not None:
            cleaned_csv = _clean_str(uncertain_fields_csv)
            if cleaned_csv is None:
                working["uncertain_fields"] = []
            else:
                working["uncertain_fields"] = [
                    x.strip() for x in cleaned_csv.split(",") if x.strip() in VALID_UNCERTAIN_FIELDS
                ]

        if critical_changed:
            working["customer_confirmed"] = False

        return working, rejected, critical_changed

    @function_tool(description="Save or update collected customer and booking draft fields in conversation state. Omit unknown optional parameters instead of passing strings.")
    async def create_or_update_pending_job(
        self,
        context: RunContext,
        service_requested: Optional[str] = None,
        problem_description: Optional[str] = None,
        locality: Optional[str] = None,
        service_address: Optional[str] = None,
        customer_name: Optional[str] = None,
        customer_phone: Optional[str] = None,
        preferred_date: Optional[str] = None,
        preferred_time_window: Optional[str] = None,
        selected_slot: Optional[str] = None,
        urgency: Optional[str] = None,
        uncertain_fields_csv: Optional[str] = None,
    ) -> str:
        updates = {
            "service_requested": service_requested,
            "problem_description": problem_description,
            "locality": locality,
            "service_address": service_address,
            "customer_name": customer_name,
            "customer_phone": customer_phone,
            "preferred_date": preferred_date,
            "preferred_time_window": preferred_time_window,
            "selected_slot": selected_slot,
            "urgency": urgency,
        }
        working, rejected, _ = self._merge_validated_fields(
            self.state,
            updates,
            uncertain_fields_csv=uncertain_fields_csv,
        )

        validated = ConversationState(**working)
        self.state = validated.model_dump(mode="json")
        self._spawn(self._sync_conversation(self.state))
        await self._emit({
            "type": "draft_updated",
            "conversation_id": self.conversation_id,
            "state": self.state,
            "missing_fields": validated.missing_fields,
        })

        if rejected:
            return json.dumps({
                "ok": False,
                "validation_error": next(iter(rejected.values())),
                "rejected_fields": rejected,
                "saved_state": self.state,
                "missing_fields": validated.missing_fields,
            })

        return json.dumps({"conversation_id": self.conversation_id, "missing_fields": validated.missing_fields})

    @function_tool(description="Confirm and reserve the appointment atomically ONLY after the customer explicitly confirms the read-back summary.")
    async def confirm_booking(
        self,
        context: RunContext,
        customer_confirmed: bool,
        selected_slot: Optional[str] = None,
        customer_name: Optional[str] = None,
        customer_phone: Optional[str] = None,
        service_address: Optional[str] = None,
        locality: Optional[str] = None,
        service_requested: Optional[str] = None,
    ) -> str:
        await self.flush()
        working, rejected, _ = self._merge_validated_fields(
            self.state,
            {
                "selected_slot": selected_slot,
                "customer_name": customer_name,
                "customer_phone": customer_phone,
                "service_address": service_address,
                "locality": locality,
                "service_requested": service_requested,
            },
        )
        candidate = {**working, "customer_confirmed": bool(customer_confirmed)}
        try:
            validated = ConversationState(**candidate)
            candidate = validated.model_dump(mode="json")
        except ValidationError as exc:
            return json.dumps({
                "outcome": "needs_info",
                "validation_error": str(exc.errors()[0]["msg"]),
                "rejected_fields": rejected,
            })

        if candidate != self.state:
            self.state = candidate
            self._spawn(self._sync_conversation(self.state))
            await self._emit({
                "type": "draft_updated",
                "conversation_id": self.conversation_id,
                "state": self.state,
                "missing_fields": validated.missing_fields,
            })

        code, data = await self.backend.request(
            "POST",
            "/api/agent/confirm",
            {"conversation_id": self.conversation_id, "channel": "web_voice", "state": candidate},
        )
        if code == 422:
            return json.dumps({"outcome": "needs_info", "validation_error": data.get("detail", "Invalid booking details")})
        if isinstance(data, dict):
            self.state = candidate
            if data.get("conversation_id"):
                self.conversation_id = data["conversation_id"]
            outcome = data.get("outcome")
            if outcome in ("booked", "pending_review"):
                self.terminal_status = "completed"
                await self._emit({"type": "booking_outcome", **data})
            elif outcome == "escalated":
                self.terminal_status = "escalated"
                await self._emit({"type": "booking_outcome", **data})
            elif outcome == "unavailable" and data.get("alternatives"):
                await self._emit({
                    "type": "slots_available",
                    "service": self.state.get("service_requested"),
                    "slots": data["alternatives"],
                })
        return json.dumps(data)

    @function_tool(description="Assign or reassign a specific technician to an existing job.")
    async def assign_technician(self, context: RunContext, job_id: str, technician_id: str) -> str:
        _, data = await self.backend.request("POST", "/api/agent/assign", {"job_id": job_id, "technician_id": technician_id})
        return json.dumps(data)

    @function_tool(description="Escalate the request to the business owner for review or urgent handling.")
    async def request_owner_review(
        self,
        context: RunContext,
        reason: str,
        notes: Optional[str] = None,
    ) -> str:
        raw_reason = _clean_str(reason) or "human_request"
        clean_reason = raw_reason if raw_reason in VALID_REVIEW_REASONS else "human_request"
        clean_notes = _clean_str(notes)
        candidate = dict(self.state)
        if clean_notes:
            prev = candidate.get("problem_description")
            candidate["problem_description"] = f"{prev} ({clean_notes})" if prev else clean_notes
        code, data = await self.backend.request(
            "POST",
            "/api/agent/review",
            {"conversation_id": self.conversation_id, "channel": "web_voice", "reason": clean_reason, "state": candidate},
        )
        if code == 200 and isinstance(data, dict):
            self.state = candidate
            self.terminal_status = "escalated"
            if data.get("conversation_id"):
                self.conversation_id = data["conversation_id"]
            await self._emit({"type": "booking_outcome", **data})
        return json.dumps(data)

    @function_tool(description="Look up current status and assigned technician first name for a job ID.")
    async def get_job_status(self, context: RunContext, job_id: str) -> str:
        _, data = await self.backend.request("GET", f"/api/agent/jobs/{job_id}")
        return json.dumps(data)

    @function_tool(description="Transition an existing job status (confirmed, assigned, in_progress, completed, cancelled).")
    async def update_job_status(self, context: RunContext, job_id: str, status: str) -> str:
        _, data = await self.backend.request("POST", f"/api/agent/jobs/{job_id}/status", {"status": status})
        return json.dumps(data)


def _build_stt(settings: Settings, sarvam_key: str, vad: silero.VAD) -> lk_stt.STT:
    stt_list: list[lk_stt.STT] = []

    if settings.sarvam_stt_mode != "standard":
        stt_list.append(
            sarvam.STTRealtime(
                language="hi-IN",
                model=settings.sarvam_stt_model,
                mode="codemix",
                api_key=sarvam_key,
            )
        )

    stt_list.append(
        sarvam.STT(
            language="hi-IN",
            model=settings.sarvam_stt_model,
            mode="codemix",
            api_key=sarvam_key,
        )
    )

    if settings.deepgram_configured and settings.deepgram_api_key is not None:
        stt_list.append(
            deepgram.STT(
                model="nova-3",
                language="hi",
                api_key=settings.deepgram_api_key.get_secret_value(),
            )
        )

    if settings.assemblyai_configured and settings.assemblyai_api_key is not None:
        stt_list.append(
            assemblyai.STT(
                model="universal-streaming-multilingual",
                api_key=settings.assemblyai_api_key.get_secret_value(),
            )
        )

    logger.info("STT chain armed: %s", settings.configured_stt_chain())
    if len(stt_list) == 1:
        return stt_list[0]
    return lk_stt.FallbackAdapter(stt=stt_list, vad=vad, attempt_timeout=10.0, max_retry_per_stt=1)


def _build_llm(settings: Settings, sarvam_key: str) -> lk_llm.LLM:
    llm_list: list[lk_llm.LLM] = []

    if settings.openrouter_configured and settings.openrouter_api_key is not None:
        or_key = settings.openrouter_api_key.get_secret_value()
        or_model = settings.resolved_openrouter_gemini_model
        fallback_models = [m for m in settings.openrouter_fallback_models if m != or_model]
        or_kwargs: dict[str, Any] = {
            "model": or_model,
            "api_key": or_key,
            "site_url": "https://kaarya.ai",
            "app_name": settings.brand_name,
            "fallback_models": fallback_models or None,
            "temperature": 0.3,
        }
        if settings.gemini_reasoning_effort is not None:
            or_kwargs["reasoning_effort"] = settings.gemini_reasoning_effort
        llm_list.append(openai.LLM.with_openrouter(**or_kwargs))

        if or_model != "google/gemini-3-flash-preview":
            sec_kwargs: dict[str, Any] = {
                "model": "google/gemini-3-flash-preview",
                "api_key": or_key,
                "site_url": "https://kaarya.ai",
                "app_name": settings.brand_name,
                "temperature": 0.3,
            }
            if settings.gemini_reasoning_effort is not None:
                sec_kwargs["reasoning_effort"] = settings.gemini_reasoning_effort
            llm_list.append(openai.LLM.with_openrouter(**sec_kwargs))

    if settings.gemini_configured and settings.gemini_api_key is not None:
        gemini_key = settings.gemini_api_key.get_secret_value()
        if "GOOGLE_API_KEY" not in os.environ and "GEMINI_API_KEY" not in os.environ:
            os.environ["GOOGLE_API_KEY"] = gemini_key
        llm_list.append(google.LLM(model="gemini-2.5-flash", api_key=gemini_key))

    llm_list.append(sarvam.LLM(model=settings.sarvam_llm_fallback_model, api_key=sarvam_key))

    logger.info("LLM chain armed: %s", settings.configured_llm_chain())
    if len(llm_list) == 1:
        return llm_list[0]
    return lk_llm.FallbackAdapter(llm=llm_list, attempt_timeout=15.0, max_retry_per_llm=1, sticky=False)


def _build_tts(settings: Settings, sarvam_key: str) -> lk_tts.TTS:
    tts_list: list[lk_tts.TTS] = [
        sarvam.TTS(
            target_language_code=settings.sarvam_tts_language,
            model=settings.sarvam_tts_model,
            speaker=settings.sarvam_tts_speaker,
            speech_sample_rate=24000,
            pace=1.0,
            api_key=sarvam_key,
        )
    ]

    if settings.sarvam_tts_model != "bulbul:v3":
        tts_list.append(
            sarvam.TTS(
                target_language_code=settings.sarvam_tts_language,
                model="bulbul:v3",
                speaker="ritu",
                speech_sample_rate=24000,
                pace=1.0,
                api_key=sarvam_key,
            )
        )

    if settings.cartesia_configured and settings.cartesia_api_key is not None:
        tts_list.append(
            cartesia.TTS(
                model="sonic-3",
                language="hi",
                word_timestamps=False,
                api_key=settings.cartesia_api_key.get_secret_value(),
            )
        )

    if settings.enable_inworld_tts and settings.inworld_configured and settings.inworld_api_key is not None:
        tts_list.append(inworld.TTS(api_key=settings.inworld_api_key.get_secret_value()))

    logger.info("TTS chain armed: %s", settings.configured_tts_chain())
    if len(tts_list) == 1:
        return tts_list[0]
    return lk_tts.FallbackAdapter(tts=tts_list, max_retry_per_tts=1)


_VAD: silero.VAD | None = None


def _get_vad() -> silero.VAD:
    global _VAD
    if _VAD is None:
        _VAD = silero.VAD.load()
    return _VAD


def _prewarm(proc) -> None:
    _get_vad()


server = AgentServer(num_idle_processes=2, setup_fnc=_prewarm)


@server.rtc_session(agent_name="kaarya-voice-agent")
async def entrypoint(ctx: JobContext) -> None:
    settings = get_settings()
    if not settings.sarvam_configured or settings.sarvam_api_key is None:
        raise RuntimeError("SARVAM_API_KEY is required to run the Kaarya voice agent.")

    sarvam_key = settings.sarvam_api_key.get_secret_value()
    agent_secret = settings.kaarya_agent_shared_secret.get_secret_value() if settings.kaarya_agent_shared_secret else ""
    backend = BackendToolClient(settings.kaarya_backend_url, agent_secret)

    await ctx.connect()
    logger.info("Agent connected to room: %s", ctx.room.name)

    async def _publish(topic: str, payload: dict[str, Any]) -> None:
        try:
            await ctx.room.local_participant.publish_data(
                json.dumps(payload).encode("utf-8"),
                reliable=True,
                topic=topic,
            )
        except Exception as exc:
            logger.debug("Could not publish %s packet: %s", topic, exc)

    today_ist = dt.datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%Y-%m-%d (%A)")
    agent = KaaryaVoiceAgent(
        backend,
        business_name=settings.demo_business_name,
        today_ist=today_ist,
        room_name=ctx.room.name,
        publish_event=lambda p: _publish("kaarya.booking", p),
    )

    if agent_secret:
        agent._spawn(agent._sync_conversation(dict(agent.state)))

    vad = _get_vad()
    stt_plugin = _build_stt(settings, sarvam_key, vad)
    llm_plugin = _build_llm(settings, sarvam_key)
    tts_plugin = _build_tts(settings, sarvam_key)

    if isinstance(stt_plugin, lk_stt.FallbackAdapter):
        @stt_plugin.on("stt_availability_changed")
        def _on_stt_availability(ev) -> None:
            if not getattr(ev, "available", True):
                logger.warning("STT provider degraded; fallback STT active.")

    if isinstance(llm_plugin, lk_llm.FallbackAdapter):
        @llm_plugin.on("llm_availability_changed")
        def _on_llm_availability(ev) -> None:
            if not getattr(ev, "available", True):
                logger.warning("LLM provider degraded; trying next LLM in fallback chain.")

    if isinstance(tts_plugin, lk_tts.FallbackAdapter):
        @tts_plugin.on("fallback_activated")
        def _on_tts_fallback(ev) -> None:
            logger.warning("TTS fallback activated: %s", ev)

    session = AgentSession(
        vad=vad,
        stt=stt_plugin,
        llm=llm_plugin,
        tts=tts_plugin,
        turn_handling={
            "endpointing": {"min_delay": 0.3, "max_delay": 1.0},
            "interruption": {"enabled": True},
            "preemptive_generation": {"enabled": False},
        },
    )

    @session.on("error")
    def _on_session_error(ev) -> None:
        logger.error("AgentSession error: %s", ev)
        asyncio.create_task(_publish("kaarya.status", {
            "type": "session_error",
            "message": "Voice pipeline encountered a temporary issue. Please repeat or switch to text.",
        }))

    @session.on("conversation_item_added")
    def _on_item_added(ev) -> None:
        item = getattr(ev, "item", None)
        role = getattr(item, "role", None)
        text = getattr(item, "text_content", None)
        if not agent_secret or not agent.conversation_id or role not in ("user", "assistant") or not text:
            return
        speaker = "customer" if role == "user" else "agent"
        agent._spawn(backend.request("POST", "/api/agent/messages", {
            "conversation_id": agent.conversation_id,
            "speaker": speaker,
            "transcript": text,
            "source": "voice_transcript",
        }))

    last_slot_ts: tuple[str, float] = ("", 0.0)
    confirm_inflight: float = 0.0

    @ctx.room.on("data_received")
    def _on_data_received(packet) -> None:
        nonlocal last_slot_ts, confirm_inflight
        if getattr(packet, "topic", None) != "kaarya.client":
            return
        try:
            msg = json.loads(packet.data.decode("utf-8"))
        except Exception:
            return
        now = time.monotonic()
        if msg.get("type") == "select_slot":
            slot = _clean_str(msg.get("slot"))
            if not slot:
                return
            if slot == last_slot_ts[0] and now - last_slot_ts[1] < 6.0:
                return
            last_slot_ts = (slot, now)
            agent.state["selected_slot"] = slot
            agent.state["customer_confirmed"] = False
            agent._spawn(agent._sync_conversation(dict(agent.state)))
            asyncio.create_task(_publish("kaarya.booking", {
                "type": "draft_updated",
                "conversation_id": agent.conversation_id,
                "state": agent.state,
            }))
            slot_label = _format_slot_ist_label(slot)
            session.generate_reply(user_input=f"Mujhe {slot_label} wala slot chahiye.")
        elif msg.get("type") == "confirm_booking":
            if now - confirm_inflight < 6.0:
                return
            confirm_inflight = now
            session.generate_reply(user_input="Haan, yeh booking confirm kar dijiye.")

    async def _on_shutdown() -> None:
        try:
            await agent.flush()
            if agent_secret and agent.conversation_id:
                final_status = agent.terminal_status or "abandoned"
                await backend.request("POST", "/api/agent/conversation", {
                    "conversation_id": agent.conversation_id,
                    "channel": "web_voice",
                    "status": final_status,
                    "livekit_room_name": ctx.room.name,
                    "ended_at": dt.datetime.now(dt.timezone.utc).isoformat(),
                    "state": agent.state,
                })
        finally:
            await backend.aclose()

    ctx.add_shutdown_callback(_on_shutdown)

    await session.start(agent=agent, room=ctx.room)
    await session.say(OPENING_GREETING, allow_interruptions=True)


if __name__ == "__main__":
    cli.run_app(server)
