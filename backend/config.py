from __future__ import annotations

from functools import lru_cache
from typing import Literal, Optional

from pydantic import AliasChoices, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


_PLACEHOLDER_TOKENS = (
    "your_",
    "your-",
    "replace-with-",
    "example.com",
    "placeholder",
)


class Settings(BaseSettings):
    """Central runtime configuration with zero-key safe defaults."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    # Brand & Demo Business Configuration (centrally configurable)
    brand_name: str = "Kaarya.ai"
    brand_tagline: str = "Every request, in good hands."
    demo_business_name: str = "Shree Plumbing Services"
    demo_business_timezone: str = "Asia/Kolkata"

    # LiveKit
    livekit_url: Optional[str] = Field(
        default=None, validation_alias=AliasChoices("LIVEKIT_URL", "VITE_LIVEKIT_URL")
    )
    livekit_api_key: Optional[SecretStr] = Field(
        default=None, validation_alias=AliasChoices("LIVEKIT_API_KEY")
    )
    livekit_api_secret: Optional[SecretStr] = Field(
        default=None, validation_alias=AliasChoices("LIVEKIT_API_SECRET")
    )
    livekit_agent_name: str = "kaarya-voice-agent"

    # Sarvam AI (latest Saaras v4 STT + Bulbul v4 TTS with Aparna)
    sarvam_api_key: Optional[SecretStr] = Field(
        default=None, validation_alias=AliasChoices("SARVAM_API_KEY")
    )
    sarvam_stt_mode: Literal["auto", "realtime", "standard"] = Field(
        default="auto", validation_alias=AliasChoices("SARVAM_STT_MODE")
    )
    sarvam_stt_model: str = "saaras:v4"
    sarvam_tts_model: str = Field(
        default="bulbul:v4-flash",
        validation_alias=AliasChoices("SARVAM_TTS_MODEL"),
    )
    sarvam_tts_speaker: str = Field(
        default="aparna_hi_customer",
        validation_alias=AliasChoices("SARVAM_TTS_SPEAKER"),
    )
    sarvam_tts_language: str = "hi-IN"
    sarvam_llm_fallback_model: str = "sarvam-105b"

    # Gemini LLM via OpenRouter (primary when OPENROUTER_API_KEY is set) or Google AI Studio
    openrouter_api_key: Optional[SecretStr] = Field(
        default=None, validation_alias=AliasChoices("OPENROUTER_API_KEY")
    )
    gemini_api_key: Optional[SecretStr] = Field(
        default=None, validation_alias=AliasChoices("GEMINI_API_KEY", "GOOGLE_API_KEY")
    )
    gemini_model: str = Field(
        default="google/gemini-2.5-flash",
        validation_alias=AliasChoices("GEMINI_MODEL"),
    )
    gemini_reasoning_effort: Optional[Literal["minimal", "low", "medium", "high"]] = Field(
        default=None,
        validation_alias=AliasChoices("GEMINI_REASONING_EFFORT"),
    )
    openrouter_fallback_models: list[str] = [
        "google/gemini-3-flash-preview",
        "google/gemini-2.5-flash-lite",
    ]

    # Backup STT / TTS providers for LiveKit FallbackAdapter chains
    deepgram_api_key: Optional[SecretStr] = Field(
        default=None, validation_alias=AliasChoices("DEEPGRAM_API_KEY")
    )
    assemblyai_api_key: Optional[SecretStr] = Field(
        default=None, validation_alias=AliasChoices("ASSEMBLYAI_API_KEY")
    )
    cartesia_api_key: Optional[SecretStr] = Field(
        default=None, validation_alias=AliasChoices("CARTESIA_API_KEY")
    )
    inworld_api_key: Optional[SecretStr] = Field(
        default=None, validation_alias=AliasChoices("INWORLD_API_KEY")
    )
    enable_inworld_tts: bool = Field(
        default=False, validation_alias=AliasChoices("ENABLE_INWORLD_TTS")
    )

    # Supabase
    supabase_url: Optional[str] = Field(
        default=None, validation_alias=AliasChoices("SUPABASE_URL", "VITE_SUPABASE_URL")
    )
    supabase_publishable_key: Optional[str] = Field(
        default=None,
        validation_alias=AliasChoices(
            "SUPABASE_PUBLISHABLE_KEY", "VITE_SUPABASE_PUBLISHABLE_KEY"
        ),
    )
    supabase_service_role_key: Optional[SecretStr] = Field(
        default=None, validation_alias=AliasChoices("SUPABASE_SECRET_KEY", "SUPABASE_SERVICE_ROLE_KEY")
    )

    kaarya_sqlite_path: str = Field(
        default=".data/kaarya.sqlite3", validation_alias=AliasChoices("KAARYA_SQLITE_PATH")
    )

    # Internal Agent <-> Backend Security
    kaarya_backend_url: str = Field(
        default="http://127.0.0.1:8000",
        validation_alias=AliasChoices("KAARYA_BACKEND_URL"),
    )
    kaarya_agent_shared_secret: Optional[SecretStr] = Field(
        default=None, validation_alias=AliasChoices("KAARYA_AGENT_SHARED_SECRET")
    )

    @field_validator("gemini_reasoning_effort", mode="before")
    @classmethod
    def _empty_reasoning_effort(cls, value: object) -> object:
        return None if value is None or str(value).strip() == "" else str(value).strip().lower()

    @field_validator("sarvam_tts_model", mode="before")
    @classmethod
    def _normalize_tts_model(cls, value: object) -> str:
        raw = str(value or "bulbul:v4-flash").strip().lower()
        if raw in ("bulbul:v4", "v4", "bulbul-v4"):
            return "bulbul:v4-flash"
        return str(value or "bulbul:v4-flash").strip()

    @model_validator(mode="after")
    def _normalize_tts_speaker(self) -> "Settings":
        speaker = self.sarvam_tts_speaker.strip()
        if speaker.lower() == "aparna":
            if self.sarvam_tts_language.lower().startswith("en"):
                self.sarvam_tts_speaker = "aparna_en_companion"
            else:
                self.sarvam_tts_speaker = "aparna_hi_customer"
        return self

    @staticmethod
    def _is_real_str(value: Optional[str]) -> bool:
        if not value:
            return False
        cleaned = value.strip()
        if not cleaned:
            return False
        lowered = cleaned.lower()
        return not any(tok in lowered for tok in _PLACEHOLDER_TOKENS)

    @staticmethod
    def _has_secret(value: Optional[SecretStr]) -> bool:
        return bool(value and Settings._is_real_str(value.get_secret_value()))

    @property
    def livekit_configured(self) -> bool:
        return bool(
            self._is_real_str(self.livekit_url)
            and self._has_secret(self.livekit_api_key)
            and self._has_secret(self.livekit_api_secret)
        )

    @property
    def sarvam_configured(self) -> bool:
        return self._has_secret(self.sarvam_api_key)

    @property
    def openrouter_configured(self) -> bool:
        return self._has_secret(self.openrouter_api_key)

    @property
    def gemini_configured(self) -> bool:
        return self._has_secret(self.gemini_api_key)

    @property
    def llm_configured(self) -> bool:
        return self.openrouter_configured or self.gemini_configured

    @property
    def deepgram_configured(self) -> bool:
        return self._has_secret(self.deepgram_api_key)

    @property
    def assemblyai_configured(self) -> bool:
        return self._has_secret(self.assemblyai_api_key)

    @property
    def cartesia_configured(self) -> bool:
        return self._has_secret(self.cartesia_api_key)

    @property
    def inworld_configured(self) -> bool:
        return self._has_secret(self.inworld_api_key)

    @property
    def resolved_openrouter_gemini_model(self) -> str:
        model = self.gemini_model.strip()
        full = model if "/" in model else f"google/{model}"
        if full in ("google/gemini-3.8-flash", "google/gemini-4-hydrogen"):
            return "google/gemini-2.5-flash"
        return full

    @property
    def resolved_direct_gemini_model(self) -> str:
        model = self.gemini_model.strip()
        short = model.split("/", 1)[1] if model.startswith("google/") else model
        if short in ("gemini-3.8-flash", "gemini-4-hydrogen"):
            return "gemini-2.5-flash"
        return short

    @property
    def supabase_client_configured(self) -> bool:
        return bool(
            self._is_real_str(self.supabase_url)
            and self._is_real_str(self.supabase_publishable_key)
        )

    @property
    def supabase_server_configured(self) -> bool:
        return bool(
            self._is_real_str(self.supabase_url)
            and self._has_secret(self.supabase_service_role_key)
        )

    @property
    def voice_pipeline_ready(self) -> bool:
        return (
            self.livekit_configured
            and self.sarvam_configured
            and (self.llm_configured or self.sarvam_configured)
        )

    def configured_stt_chain(self) -> list[str]:
        chain: list[str] = []
        if self.sarvam_configured:
            if self.sarvam_stt_mode != "standard":
                chain.append(f"Sarvam STTRealtime ({self.sarvam_stt_model})")
            chain.append(f"Sarvam STT ({self.sarvam_stt_model})")
        if self.deepgram_configured:
            chain.append("Deepgram STT (nova-3 · hi)")
        if self.assemblyai_configured:
            chain.append("AssemblyAI STT (universal-streaming-multilingual)")
        return chain

    def configured_llm_chain(self) -> list[str]:
        chain: list[str] = []
        if self.openrouter_configured:
            chain.append(f"OpenRouter ({self.resolved_openrouter_gemini_model})")
        elif self.gemini_configured:
            chain.append(f"Google Gemini ({self.resolved_direct_gemini_model})")
        if self.sarvam_configured:
            chain.append(f"Sarvam LLM ({self.sarvam_llm_fallback_model})")
        return chain

    def configured_tts_chain(self) -> list[str]:
        chain: list[str] = []
        if self.sarvam_configured:
            chain.append(f"Sarvam TTS ({self.sarvam_tts_model} · {self.sarvam_tts_speaker})")
            if self.sarvam_tts_model != "bulbul:v3":
                chain.append("Sarvam TTS (bulbul:v3 · ritu)")
        if self.cartesia_configured:
            chain.append("Cartesia TTS (sonic-3 · hi)")
        if self.inworld_configured and self.enable_inworld_tts:
            chain.append("Inworld TTS")
        return chain

    def missing_voice_keys(self) -> list[str]:
        missing: list[str] = []
        if not self._is_real_str(self.livekit_url):
            missing.append("LIVEKIT_URL")
        if not self._has_secret(self.livekit_api_key):
            missing.append("LIVEKIT_API_KEY")
        if not self._has_secret(self.livekit_api_secret):
            missing.append("LIVEKIT_API_SECRET")
        if not self.sarvam_configured:
            missing.append("SARVAM_API_KEY")
        if not self.llm_configured:
            missing.append("OPENROUTER_API_KEY / GEMINI_API_KEY")
        return missing


@lru_cache
def get_settings() -> Settings:
    return Settings()
