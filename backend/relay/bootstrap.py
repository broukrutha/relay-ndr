"""Wiring: builds the engine, runner and TMS client factory from settings."""

from __future__ import annotations

from http.cookiejar import CookieJar, DefaultCookiePolicy

import httpx
from sqlalchemy.orm import sessionmaker

from relay.conversation.engine import Engine
from relay.core.clock import Clock
from relay.core.config import Settings
from relay.core.crypto import Vault
from relay.core.tenants import tenant_api_key
from relay.db.models import Tenant
from relay.integrations.tms.client import TmsClient, TmsRateLimited
from relay.simulators.faketms.stored import StoredTms


def reserve(sf, clock, tenant_id, spare, share=24):
    """One request of the tenant's 30 a minute. What can wait (the feed, a second
    look at a booking) may use `share` of them, so that a customer who is writing
    never waits for it."""
    # Lock just the small window update, never the outgoing HTTP request.
    with sf.begin() as session:
        row = session.get(Tenant, tenant_id, with_for_update={"key_share": True})
        now = clock.now().timestamp()
        hits = [t for t in row.request_times if t > now - 60]
        limit = share if spare else 30
        if len(hits) >= limit:
            raise TmsRateLimited(max(0.1, hits[-limit] + 60 - now))
        row.request_times = [*hits, now]


def hold_back(sf, clock, tenant_id, seconds):
    """The TMS said "too many requests": it also counts what others send with this
    key. Every customer of the key waits that long, not only the one who was told."""
    with sf.begin() as session:
        row = session.get(Tenant, tenant_id, with_for_update={"key_share": True})
        row.request_times = [clock.now().timestamp() + seconds - 60] * 30


def tms_factory(
    settings: Settings, vault: Vault, clock: Clock, transport: httpx.BaseTransport | None = None, *, sf
):
    # One connection pool per process: a turn makes several TMS calls and only
    # the first pays for the TLS handshake. It keeps no cookies, and each
    # request carries its own tenant's key.
    no_cookies = CookieJar(policy=DefaultCookiePolicy(allowed_domains=[]))
    http = httpx.Client(timeout=settings.tms_timeout_s, transport=transport, cookies=no_cookies)

    def make(tenant: Tenant) -> TmsClient:
        return TmsClient(
            settings.practice_tms_url if tenant.practice_tag else settings.tms_base_url,
            tenant_api_key(vault, clock, tenant),
            http=http,
            test_tms=StoredTms(sf, clock, tenant.id) if tenant.practice_tag else None,  # for the demo only
            reserve=lambda spare: reserve(sf, clock, tenant.id, spare),
            hold_back=lambda seconds: hold_back(sf, clock, tenant.id, seconds),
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
    return Engine(
        sf, vault, clock, settings, tms_factory(settings, vault, clock, transport, sf=sf), worker_id=worker_id
    )
