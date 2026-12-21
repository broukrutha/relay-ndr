"""Wiring: builds the engine, runner and TMS client factory from settings."""

from __future__ import annotations

import httpx
from sqlalchemy.orm import sessionmaker

from relay.clock import Clock
from relay.config import Settings
from relay.crypto import Vault
from relay.dialogue.engine import Engine
from relay.models import Tenant
from relay.tenants import tenant_api_key
from relay.tms.client import TmsClient


def tms_factory(settings: Settings, vault: Vault, clock: Clock, transport: httpx.BaseTransport | None = None):
    def make(tenant: Tenant) -> TmsClient:
        return TmsClient(
            settings.tms_base_url,
            tenant_api_key(vault, clock, tenant),
            transport=transport,
            timeout=settings.tms_timeout_s,
        )

    return make


def build_engine(
    settings: Settings,
    sf: sessionmaker,
    clock: Clock,
    *,
    transport: httpx.BaseTransport | None = None,
    worker_id: str | None = None,
) -> Engine:
    vault = Vault(settings.secret_key)
    return Engine(sf, vault, clock, settings, tms_factory(settings, vault, clock, transport), worker_id=worker_id)
