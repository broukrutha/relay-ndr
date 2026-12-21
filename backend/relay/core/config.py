"""Runtime settings, read once from the environment."""

from __future__ import annotations

import os
from dataclasses import dataclass


def _bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    database_url: str
    secret_key: str
    tms_base_url: str
    enable_eval_endpoints: bool = False
    ops_token: str | None = None
    tms_timeout_s: float = 10.0
    lease_seconds: int = 30
    action_max_attempts: int = 8
    eval_write_deadline_s: float = 20.0
    tenant_key_ttl_hours: int = 72
    # Language understanding: "offline-rules" (deterministic, no network) or
    # "sarvam" (Sarvam models with PII placeholders, offline rules as fallback).
    model_mode: str = "offline-rules"
    sarvam_api_key: str | None = None
    sarvam_base_url: str = "https://api.sarvam.ai"
    sarvam_timeout_s: float = 8.0
    # Voice channel (browser demo and telephony gateway). Off unless enabled.
    enable_voice: bool = False
    voice_gateway_token: str | None = None


def load_settings() -> Settings:
    return Settings(
        database_url=os.environ.get("DATABASE_URL", "postgresql+psycopg://postgres@/relay?host=/tmp"),
        secret_key=os.environ["RELAY_SECRET_KEY"],
        tms_base_url=os.environ.get("TMS_BASE_URL", "http://127.0.0.1:8100"),
        enable_eval_endpoints=_bool("ENABLE_EVAL_ENDPOINTS"),
        ops_token=os.environ.get("OPS_TOKEN") or None,
        tms_timeout_s=float(os.environ.get("TMS_TIMEOUT_S", "10")),
        lease_seconds=int(os.environ.get("ACTION_LEASE_SECONDS", "30")),
        action_max_attempts=int(os.environ.get("ACTION_MAX_ATTEMPTS", "8")),
        eval_write_deadline_s=float(os.environ.get("EVAL_WRITE_DEADLINE_S", "20")),
        tenant_key_ttl_hours=int(os.environ.get("TENANT_KEY_TTL_HOURS", "72")),
        model_mode=os.environ.get("MODEL_MODE", "offline-rules"),
        sarvam_api_key=os.environ.get("SARVAM_API_KEY") or None,
        sarvam_base_url=os.environ.get("SARVAM_BASE_URL", "https://api.sarvam.ai"),
        sarvam_timeout_s=float(os.environ.get("SARVAM_TIMEOUT_S", "8")),
        enable_voice=_bool("ENABLE_VOICE"),
        voice_gateway_token=os.environ.get("VOICE_GATEWAY_TOKEN") or None,
    )
