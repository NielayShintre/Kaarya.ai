from __future__ import annotations

import os
from unittest.mock import patch

import jwt
from fastapi.testclient import TestClient

from backend.config import Settings, get_settings
from backend.main import create_app


def _build_client_with_env(env_overrides: dict[str, str]) -> TestClient:
    get_settings.cache_clear()
    with patch.dict(os.environ, env_overrides, clear=True):
        with patch("backend.config.Settings.model_config", {"extra": "ignore", "populate_by_name": True}):
            app = create_app()
            return TestClient(app)


def test_health_endpoint() -> None:
    client = _build_client_with_env({})
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok", "service": "kaarya-backend"}


def test_zero_key_startup_reports_demo_mode_and_missing_keys() -> None:
    get_settings.cache_clear()
    with patch.dict(os.environ, {}, clear=True):
        settings = Settings(_env_file=None)
        with patch("backend.main.get_settings", return_value=settings):
            app = create_app()
            client = TestClient(app)

            status_res = client.get("/api/status")
            assert status_res.status_code == 200
            body = status_res.json()
            assert body["mode"] == "demo"
            assert body["voice_pipeline_ready"] is False
            assert "LIVEKIT_API_KEY" in body["missing_voice_keys"]
            assert "SARVAM_API_KEY" in body["missing_voice_keys"]
            assert any("OPENROUTER_API_KEY" in k for k in body["missing_voice_keys"])
            assert "Key not set" in body["providers"]["livekit"]["message"]

            tok_res = client.post(
                "/api/livekit/token",
                json={"participant_name": "Rahul", "language_hint": "codemix"},
            )
            assert tok_res.status_code == 503
            tok_err = tok_res.json()
            assert tok_err["code"] == "LIVEKIT_KEY_NOT_SET"
            assert "LIVEKIT_API_KEY" in tok_err["missing_keys"]


def test_latest_gemini_default_and_fallback_chains() -> None:
    s_default = Settings(_env_file=None)
    assert s_default.gemini_model == "google/gemini-2.5-flash"
    assert s_default.gemini_reasoning_effort is None
    assert "google/gemini-3-flash-preview" in s_default.openrouter_fallback_models

    s_full = Settings(
        _env_file=None,
        SARVAM_API_KEY="sarvam-k",
        OPENROUTER_API_KEY="sk-or-k",
        DEEPGRAM_API_KEY="dg-k",
        ASSEMBLYAI_API_KEY="aa-k",
        CARTESIA_API_KEY="ct-k",
        INWORLD_API_KEY="iw-k",
        ENABLE_INWORLD_TTS=True,
    )
    assert s_full.configured_stt_chain() == [
        "Sarvam STTRealtime (saaras:v4)",
        "Sarvam STT (saaras:v4)",
        "Deepgram STT (nova-3 · hi)",
        "AssemblyAI STT (universal-streaming-multilingual)",
    ]
    assert s_full.configured_llm_chain() == [
        "OpenRouter (google/gemini-2.5-flash)",
        "Sarvam LLM (sarvam-105b)",
    ]
    assert s_full.configured_tts_chain() == [
        "Sarvam TTS (bulbul:v4-flash · aparna_hi_customer)",
        "Sarvam TTS (bulbul:v3 · ritu)",
        "Cartesia TTS (sonic-3 · hi)",
        "Inworld TTS",
    ]


def test_sarvam_bulbul_v4_and_aparna_normalization() -> None:
    s1 = Settings(
        _env_file=None,
        SARVAM_TTS_MODEL="bulbul:v4",
        SARVAM_TTS_SPEAKER="Aparna",
    )
    assert s1.sarvam_tts_model == "bulbul:v4-flash"
    assert s1.sarvam_tts_speaker == "aparna_hi_customer"

    s2 = Settings(
        _env_file=None,
        SARVAM_TTS_MODEL="bulbul:v4-flash",
        SARVAM_TTS_SPEAKER="aparna_hi_kyc",
    )
    assert s2.sarvam_tts_model == "bulbul:v4-flash"
    assert s2.sarvam_tts_speaker == "aparna_hi_kyc"


def test_openrouter_satisfies_llm_without_direct_gemini_key_and_no_secret_leak() -> None:
    get_settings.cache_clear()
    settings = Settings(
        _env_file=None,
        LIVEKIT_URL="wss://example.livekit.cloud",
        LIVEKIT_API_KEY="devkey123",
        LIVEKIT_API_SECRET="super-secret-value-never-leak-to-browser-999",
        SARVAM_API_KEY="sarvam-secret",
        OPENROUTER_API_KEY="sk-or-v1-never-leak-openrouter-secret-123",
        DEEPGRAM_API_KEY="dg-secret-never-leak",
        CARTESIA_API_KEY="ct-secret-never-leak",
    )
    with patch("backend.main.get_settings", return_value=settings):
        app = create_app()
        client = TestClient(app)

        status_res = client.get("/api/status")
        assert status_res.status_code == 200
        status_body = status_res.json()
        assert status_body["mode"] == "live"
        assert status_body["voice_pipeline_ready"] is True
        assert status_body["missing_voice_keys"] == []
        assert "google/gemini-2.5-flash" in status_body["providers"]["gemini"]["message"]
        assert "FallbackAdapters armed" in status_body["providers"]["sarvam"]["message"]
        assert "sk-or-v1" not in status_res.text
        assert "dg-secret" not in status_res.text
        assert "ct-secret" not in status_res.text

        res = client.post(
            "/api/livekit/token",
            json={"participant_name": "Rahul", "language_hint": "codemix"},
        )
        assert res.status_code == 200
        data = res.json()
        assert data["room_name"].startswith("kaarya-booking-")
        assert data["participant_identity"].startswith("customer-")
        assert data["agent_name"] == "kaarya-voice-agent"
        assert data["agent_dispatched"] is True
        assert data["expires_in_seconds"] == 900
        assert "super-secret-value" not in res.text

        claims = jwt.decode(
            data["token"],
            "super-secret-value-never-leak-to-browser-999",
            algorithms=["HS256"],
        )
        assert claims["sub"] == data["participant_identity"]
        assert claims["video"]["room"] == data["room_name"]
        assert claims["video"]["roomJoin"] is True
        assert claims["exp"] - claims["nbf"] == 900


def test_env_example_placeholders_treated_as_zero_key_demo_mode(tmp_path) -> None:
    get_settings.cache_clear()
    with patch.dict(os.environ, {}, clear=True):
        settings = Settings(
            _env_file=".env.example",
            KAARYA_SQLITE_PATH=str(tmp_path / "env_example_demo.sqlite3"),
        )
        assert settings.livekit_configured is False
        assert settings.sarvam_configured is False
        assert settings.openrouter_configured is False
        assert settings.gemini_configured is False
        assert settings.supabase_client_configured is False
        assert settings.supabase_server_configured is False
        assert settings.voice_pipeline_ready is False

        with (
            patch("backend.config.get_settings", return_value=settings),
            patch("backend.main.get_settings", return_value=settings),
            patch("backend.tools.get_settings", return_value=settings),
        ):
            from backend.db import get_store

            get_store.cache_clear()
            app = create_app()
            client = TestClient(app)

            status_res = client.get("/api/status")
            assert status_res.status_code == 200
            assert status_res.json()["mode"] == "demo"
            assert status_res.json()["voice_pipeline_ready"] is False

            snap_res = client.get("/api/owner/snapshot")
            assert snap_res.status_code == 200
            assert snap_res.json()["business"]["name"] == "Shree Plumbing Services"

            turn_res = client.post(
                "/api/conversation/text-turn",
                json={"message": "Bathroom mein pipe leak ho raha hai Andheri West mein"},
            )
            assert turn_res.status_code == 200
            assert turn_res.json()["state"]["locality"] == "Andheri West"
            get_store.cache_clear()
