from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProviderStatus(StrictModel):
    name: str
    configured: bool
    status: Literal["configured", "partial", "degraded", "not_set"]
    message: str


class BrandSummary(StrictModel):
    name: str
    tagline: str
    demo_business_name: str
    timezone: str


class SystemStatusResponse(StrictModel):
    mode: Literal["live", "demo"]
    voice_pipeline_ready: bool
    missing_voice_keys: list[str]
    brand: BrandSummary
    providers: dict[str, ProviderStatus]


class LiveKitTokenRequest(StrictModel):
    participant_name: str = Field(default="Customer", min_length=1, max_length=80)
    channel: Literal["web_voice"] = "web_voice"
    language_hint: Literal["hi-IN", "en-IN", "codemix"] = "codemix"


class LiveKitTokenResponse(StrictModel):
    room_name: str
    participant_identity: str
    token: str
    server_url: str
    agent_name: str
    agent_dispatched: bool
    expires_in_seconds: int


class ApiErrorDetail(StrictModel):
    error: str
    code: str
    missing_keys: list[str] = Field(default_factory=list)
