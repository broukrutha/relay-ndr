"""Practice desks: the real product on test shipments.

Each browser that opens the practice desk gets its own tenant of the TMS
sandbox. Its shipments are created there, its bookings are written there, and
everything runs through the same engine as real cases. The browser's random
key is the only credential; Relay stores its fingerprint, never the key.

The sandbox also seeds each tenant with sample rows. They are never read.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import httpx
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from relay.bootstrap import reserve
from relay.conversation.engine import Engine
from relay.core.tenants import get_or_create_tenant
from relay.db.models import Conversation, Ndr, Tenant
from relay.integrations.tms.sandbox import Sandbox, SandboxKeyRefused

DAY = timedelta(hours=24)
EXAMPLE_COURIER = {"name": "Ravi Kumar", "phone": None, "example": True}
SHIPMENTS_PER_DESK = 40  # per 24 hours
DESKS_IN_ALL = 400  # new ones per 24 hours


class LimitReached(Exception):
    """The text is for the visitor."""


def find(engine: Engine, tag: str) -> str | None:
    """The tenant behind this browser, if it has created a shipment before."""
    with engine.sf() as session:
        return session.scalar(select(Tenant.id).where(Tenant.practice_tag == tag))


def _open(engine: Engine, tag: str, sandbox: Sandbox, now: datetime) -> tuple[str, str]:
    """(tenant id, key) of this browser's tenant, created on first use."""
    with engine.sf.begin() as session:
        tenant = session.scalars(select(Tenant).where(Tenant.practice_tag == tag).with_for_update()).first()
        if tenant is not None:
            # The visitor holds the browser key, so using the desk keeps it alive.
            tenant.key_expires_at = now + timedelta(hours=engine.settings.tenant_key_ttl_hours)
            return tenant.id, engine.vault.decrypt(tenant.tms_key_enc)
        recent = select(func.count()).where(Tenant.practice_tag.is_not(None), Tenant.created_at > now - DAY)
        if session.scalar(recent) >= DESKS_IN_ALL:
            raise LimitReached("Too many practice desks were opened today. Please come back tomorrow.")
    key = sandbox.tenant("Relay practice")
    try:
        with engine.sf.begin() as session:
            tenant = get_or_create_tenant(session, engine.vault, engine.clock, key, engine.settings.tenant_key_ttl_hours)
            tenant.practice_tag = tag
            session.flush()
            return tenant.id, key
    except IntegrityError:  # two first clicks at once: both use the tenant that won
        return _open(engine, tag, sandbox, now)


def create(engine: Engine, tag: str, reason: str, language: str, *, transport: httpx.BaseTransport | None = None) -> str:
    """Create a shipment in the TMS sandbox and open its conversation."""
    now = engine.clock.now()
    with Sandbox(engine.settings.practice_tms_url, transport=transport) as sandbox:
        tenant_id, key = _open(engine, tag, sandbox, now)
        with engine.sf() as session:
            made = session.scalar(
                select(func.count()).where(Conversation.tenant_id == tenant_id, Conversation.created_at > now - DAY)
            )
        if made >= SHIPMENTS_PER_DESK:
            raise LimitReached("This practice desk has had its shipments for today. Please come back tomorrow.")
        reserve(engine.sf, engine.clock, tenant_id, False)  # part of this tenant's 30 requests a minute
        try:
            item = sandbox.shipment(key, reason, language)
        except SandboxKeyRefused:
            # The sandbox was reset. Keep the old cases readable under another tag.
            with engine.sf.begin() as session:
                session.get(Tenant, tenant_id).practice_tag = "retired:" + tenant_id[:48]
            tenant_id, key = _open(engine, tag, sandbox, now)
            item = sandbox.shipment(key, reason, language)
    cid = engine.open_case(tenant_id, item, channel="demo", source="sandbox", language=language)[0]
    with engine.sf.begin() as session:  # the sandbox names nobody, so practice shows an example, labelled as one
        ndr = session.get(Ndr, session.get(Conversation, cid).ndr_pk)
        ndr.courier_enc = ndr.courier_enc or engine.vault.encrypt_json(EXAMPLE_COURIER)
    return cid
