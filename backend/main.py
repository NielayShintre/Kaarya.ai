from __future__ import annotations

import asyncio
import datetime as dt
import json
import logging
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from google import genai
from livekit import api as lkapi

from backend.config import Settings, get_settings
from backend.db import get_store
from backend.owner import owner_router
from backend.tools import public_router, router as agent_router
from backend.schemas import (
    ApiErrorDetail,
    BrandSummary,
    LiveKitTokenRequest,
    LiveKitTokenResponse,
    ProviderStatus,
    SystemStatusResponse,
)

logger = logging.getLogger("kaarya.backend")

DIST_DIR = Path(__file__).resolve().parent.parent / "dist"
TOKEN_TTL_SECONDS = 900  # 15 minutes


def create_app() -> FastAPI:
    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if get_settings().supabase_server_configured:
            async def _warm() -> None:
                try:
                    st = get_store()
                    await asyncio.to_thread(lambda: (st.business(), st.services(), st.areas()))
                except Exception as exc:
                    logger.debug("Supabase warmup skipped: %s", exc)

            asyncio.create_task(_warm())
        yield

    app = FastAPI(
        title="Kaarya.ai Operations API",
        version="0.1.0",
        description="Deterministic booking and LiveKit voice token backend for Kaarya.ai",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:3000",
            "http://127.0.0.1:3000",
        ],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(agent_router)
    app.include_router(public_router)
    app.include_router(owner_router)

    @app.get("/api/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "service": "kaarya-backend"}

    @app.get("/api/status", response_model=SystemStatusResponse)
    async def status(
        probe_gemini: bool = Query(
            default=False,
            description="When true, checks live Gemini/OpenRouter key health",
        ),
    ) -> SystemStatusResponse:
        settings: Settings = get_settings()
        missing_voice = settings.missing_voice_keys()

        # LiveKit status
        lk_missing = [
            k
            for k in ("LIVEKIT_URL", "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET")
            if k in missing_voice
        ]
        if settings.livekit_configured:
            livekit_status = ProviderStatus(
                name="LiveKit Cloud",
                configured=True,
                status="configured",
                message="LiveKit WebRTC server and token signing ready.",
            )
        elif len(lk_missing) < 3:
            livekit_status = ProviderStatus(
                name="LiveKit Cloud",
                configured=False,
                status="partial",
                message=f"Key not set: {', '.join(lk_missing)}",
            )
        else:
            livekit_status = ProviderStatus(
                name="LiveKit Cloud",
                configured=False,
                status="not_set",
                message="Key not set: LIVEKIT_URL, LIVEKIT_API_KEY, LIVEKIT_API_SECRET",
            )

        # Sarvam + FallbackAdapter STT/TTS status
        stt_chain = settings.configured_stt_chain()
        tts_chain = settings.configured_tts_chain()
        if settings.sarvam_configured:
            sarvam_status = ProviderStatus(
                name="Sarvam AI & Voice Fallbacks",
                configured=True,
                status="configured",
                message=(
                    f"Primary STT {settings.sarvam_stt_model} + TTS {settings.sarvam_tts_model} "
                    f"({settings.sarvam_tts_speaker}) · FallbackAdapters armed: "
                    f"STT[{len(stt_chain)}] / TTS[{len(tts_chain)}]."
                ),
            )
        else:
            sarvam_status = ProviderStatus(
                name="Sarvam AI (STT & TTS)",
                configured=False,
                status="not_set",
                message="Key not set: SARVAM_API_KEY",
            )

        # Gemini LLM status (prefer OpenRouter when configured)
        llm_chain = settings.configured_llm_chain()
        if not settings.llm_configured:
            gemini_status = ProviderStatus(
                name="Gemini LLM (OpenRouter / Google)",
                configured=False,
                status="not_set",
                message="Key not set: OPENROUTER_API_KEY / GEMINI_API_KEY",
            )
        elif probe_gemini:
            gemini_status = await _probe_llm_status(settings)
        elif settings.openrouter_configured:
            gemini_status = ProviderStatus(
                name="Gemini LLM (OpenRouter)",
                configured=True,
                status="configured",
                message=(
                    f"{settings.resolved_openrouter_gemini_model} via OpenRouter "
                    f"· FallbackAdapter LLM[{len(llm_chain)}]."
                ),
            )
        else:
            gemini_status = ProviderStatus(
                name="Google Gemini LLM",
                configured=True,
                status="configured",
                message=(
                    f"Configured with model {settings.resolved_direct_gemini_model} "
                    f"· FallbackAdapter LLM[{len(llm_chain)}]."
                ),
            )

        # Supabase status
        if settings.supabase_server_configured:
            supa_status = ProviderStatus(
                name="Supabase",
                configured=True,
                status="configured",
                message="Live Supabase store active (bookings persist to Supabase).",
            )
        elif settings.supabase_client_configured:
            supa_status = ProviderStatus(
                name="Supabase",
                configured=False,
                status="partial",
                message="Publishable URL/key set; SUPABASE_SECRET_KEY not set (local SQLite demo store active).",
            )
        else:
            supa_status = ProviderStatus(
                name="Supabase",
                configured=False,
                status="not_set",
                message="Key not set: VITE_SUPABASE_URL / SUPABASE_SECRET_KEY (local SQLite demo store active).",
            )

        is_live = settings.livekit_configured and settings.sarvam_configured and settings.llm_configured
        return SystemStatusResponse(
            mode="live" if is_live else "demo",
            voice_pipeline_ready=settings.voice_pipeline_ready,
            missing_voice_keys=missing_voice,
            brand=BrandSummary(
                name=settings.brand_name,
                tagline=settings.brand_tagline,
                demo_business_name=settings.demo_business_name,
                timezone=settings.demo_business_timezone,
            ),
            providers={
                "livekit": livekit_status,
                "sarvam": sarvam_status,
                "gemini": gemini_status,
                "supabase": supa_status,
            },
        )

    @app.post(
        "/api/livekit/token",
        response_model=LiveKitTokenResponse,
        responses={503: {"model": ApiErrorDetail}},
    )
    async def create_livekit_token(
        payload: LiveKitTokenRequest,
    ) -> LiveKitTokenResponse | JSONResponse:
        settings: Settings = get_settings()
        missing_lk = [
            k
            for k in ("LIVEKIT_URL", "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET")
            if k in settings.missing_voice_keys()
        ]
        if missing_lk:
            detail = ApiErrorDetail(
                error=f"LiveKit voice session unavailable — key not set: {', '.join(missing_lk)}",
                code="LIVEKIT_KEY_NOT_SET",
                missing_keys=missing_lk,
            )
            return JSONResponse(status_code=503, content=detail.model_dump())

        assert settings.livekit_api_key is not None
        assert settings.livekit_api_secret is not None
        assert settings.livekit_url is not None

        short_id = uuid.uuid4().hex[:10]
        room_name = f"kaarya-booking-{short_id}"
        participant_identity = f"customer-{uuid.uuid4().hex[:8]}"

        token = (
            lkapi.AccessToken(
                settings.livekit_api_key.get_secret_value(),
                settings.livekit_api_secret.get_secret_value(),
            )
            .with_identity(participant_identity)
            .with_name(payload.participant_name)
            .with_ttl(dt.timedelta(seconds=TOKEN_TTL_SECONDS))
            .with_grants(
                lkapi.VideoGrants(
                    room_join=True,
                    room=room_name,
                    can_publish=True,
                    can_subscribe=True,
                    can_publish_data=True,
                )
            )
            .with_room_config(
                lkapi.RoomConfiguration(
                    agents=[
                        lkapi.RoomAgentDispatch(
                            agent_name=settings.livekit_agent_name,
                            metadata=json.dumps(
                                {
                                    "language_hint": payload.language_hint,
                                    "channel": payload.channel,
                                }
                            ),
                        )
                    ]
                )
            )
            .to_jwt()
        )

        return LiveKitTokenResponse(
            room_name=room_name,
            participant_identity=participant_identity,
            token=token,
            server_url=settings.livekit_url,
            agent_name=settings.livekit_agent_name,
            agent_dispatched=True,
            expires_in_seconds=TOKEN_TTL_SECONDS,
        )

    # Serve built Vite SPA on port 3000 when dist/ exists (Docker & production mode)
    if DIST_DIR.exists():
        assets_dir = DIST_DIR / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        async def serve_spa(full_path: str) -> FileResponse:
            if full_path.startswith("api/"):
                raise HTTPException(status_code=404, detail="API endpoint not found")
            dist_root = DIST_DIR.resolve()
            candidate = (DIST_DIR / full_path).resolve()
            if (
                full_path
                and candidate.is_file()
                and candidate.is_relative_to(dist_root)
            ):
                return FileResponse(candidate)
            return FileResponse(DIST_DIR / "index.html")

    return app


async def _probe_llm_status(settings: Settings) -> ProviderStatus:
    if settings.openrouter_configured and settings.openrouter_api_key is not None:
        model = settings.resolved_openrouter_gemini_model
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.post(
                    "https://openrouter.ai/api/v1/chat/completions",
                    headers={
                        "Authorization": f"Bearer {settings.openrouter_api_key.get_secret_value()}",
                        "HTTP-Referer": "https://kaarya.ai",
                        "X-Title": settings.brand_name,
                    },
                    json={
                        "model": model,
                        "messages": [{"role": "user", "content": "OK"}],
                        "max_tokens": 8,
                    },
                )
            if resp.status_code == 200:
                return ProviderStatus(
                    name="Gemini LLM (OpenRouter)",
                    configured=True,
                    status="configured",
                    message=f"{model} active via OpenRouter.",
                )
            return ProviderStatus(
                name="Gemini LLM (OpenRouter)",
                configured=True,
                status="degraded",
                message=(
                    f"OpenRouter returned HTTP {resp.status_code}; "
                    f"Sarvam {settings.sarvam_llm_fallback_model} fallback armed."
                ),
            )
        except Exception as exc:
            return ProviderStatus(
                name="Gemini LLM (OpenRouter)",
                configured=True,
                status="degraded",
                message=f"OpenRouter probe failed ({type(exc).__name__}); Sarvam LLM fallback armed.",
            )

    assert settings.gemini_api_key is not None
    direct_model = settings.resolved_direct_gemini_model
    try:
        client = genai.Client(api_key=settings.gemini_api_key.get_secret_value())
        client.models.generate_content(
            model=direct_model,
            contents="OK",
        )
        return ProviderStatus(
            name="Google Gemini LLM",
            configured=True,
            status="configured",
            message=f"Gemini {direct_model} verified.",
        )
    except Exception as exc:
        msg = str(exc)
        if "402" in msg or "RESOURCE_EXHAUSTED" in msg or "depleted" in msg.lower():
            return ProviderStatus(
                name="Google Gemini LLM",
                configured=True,
                status="degraded",
                message=(
                    "GEMINI_API_KEY credits depleted (HTTP 402 RESOURCE_EXHAUSTED). "
                    f"Automatic fallback to Sarvam {settings.sarvam_llm_fallback_model} is active."
                ),
            )
        return ProviderStatus(
            name="Google Gemini LLM",
            configured=True,
            status="degraded",
            message=f"Gemini probe failed ({type(exc).__name__}); Sarvam LLM fallback armed.",
        )


app = create_app()
