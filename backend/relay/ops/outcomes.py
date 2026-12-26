"""Low-priority, read-only TMS checks for verified bookings."""

from __future__ import annotations

import time
from datetime import timedelta

import httpx
from sqlalchemy import func, or_, select
from sqlalchemy.orm import aliased

from relay.bootstrap import reserve
from relay.core import audit
from relay.core.clock import IST
from relay.core.tenants import TenantKeyExpired
from relay.db.models import LIVE_ACTION_STATUSES, Action, Conversation, Ndr, Tenant, latest_attempt
from relay.integrations.tms.client import TmsError
from relay.integrations.tms.status import END_STATES, is_terminal, normalise

INTERVAL = timedelta(minutes=30)


def record(engine, cid: str, shipment: dict, *, manual: bool = False) -> bool:
    """Share attribution and deduplication between manual and automatic checks."""
    status = normalise(shipment.get("status"))
    if not is_terminal(status):
        return False
    with engine.sf.begin() as session:
        conv = session.get(Conversation, cid, with_for_update=True)
        if not conv:
            return False
        ndr = session.scalar(
            select(Ndr).where(
                Ndr.id == conv.ndr_pk, Ndr.id == latest_attempt(),
                Ndr.tenant_id == conv.tenant_id, Ndr.awb == shipment.get("awb"),
            ).with_for_update()
        )
        # An operator can explicitly refresh a correction from the TMS.
        # A slower background response cannot overwrite a newer final result.
        if not ndr or (not manual and is_terminal(ndr.tms_status)):
            return False
        status = status if status in END_STATES or status in {"RTO_CONFIRMED", "RTO_INITIATED"} else "RTO"
        if status == ndr.tms_status:
            return False
        ndr.tms_status = status
        ndr.updated_at = engine.clock.now()
        conv.followup_due_at = None
        audit.record(session, engine.clock, kind="shipment." + ndr.tms_status.lower(), **engine._ctx(conv))
        return True


def _claim(engine):
    now = engine.clock.now()
    status = func.upper(func.trim(func.coalesce(Ndr.tms_status, "")))
    other = aliased(Action)
    blocked = select(other.id).where(
        other.ndr_pk == Ndr.id, other.kind.in_(("opt_out", "rto")), other.status.in_(LIVE_ACTION_STATUSES)
    ).exists()
    with engine.sf.begin() as session:
        row = session.execute(
            select(Ndr, Tenant, Conversation.id)
            .join(Tenant, Tenant.id == Ndr.tenant_id)
            .join(Conversation, Conversation.ndr_pk == Ndr.id)
            .join(Action, Action.ndr_pk == Ndr.id)
            .where(
                Action.kind == "reattempt", Action.status == "verified", ~blocked,
                Action.updated_at <= now - INTERVAL, Action.updated_at >= now - timedelta(days=7),
                Action.payload["date"].as_string() <= now.astimezone(IST).date().isoformat(),
                ~Conversation.opted_out, Ndr.updated_at <= now - INTERVAL, Ndr.id == latest_attempt(),
                status.not_in(END_STATES), ~status.startswith("RTO"),
                or_(Tenant.key_expires_at > now, Tenant.practice_tag.is_not(None)),
                or_(Tenant.tms_retry_at.is_(None), Tenant.tms_retry_at <= now),
            )
            .order_by(Ndr.updated_at, Ndr.id)
            .limit(1)
            .with_for_update(of=Ndr, skip_locked=True)
        ).first()
        if not row:
            return None
        ndr, tenant, cid = row
        # A crash or an unavailable TMS defers this check for just one interval.
        ndr.updated_at = now
        return tenant, cid, ndr.awb


def sweep(engine, *, limit: int = 3, deadline: float | None = None) -> int:
    """Yield to customer traffic. Never hold a database transaction over HTTP."""
    changed = 0
    for _ in range(limit):
        if deadline is not None and time.monotonic() + engine.settings.tms_timeout_s >= deadline:
            break
        work = _claim(engine)
        if not work:
            break
        tenant, cid, awb = work
        try:
            with engine.tms_for_tenant(tenant) as client:
                client.reserve = lambda _, tid=tenant.id: reserve(engine.sf, engine.clock, tid, True, share=18)
                shipment = client.get_shipment(awb)
        except (TmsError, TenantKeyExpired, ValueError, httpx.HTTPError):
            continue
        changed += record(engine, cid, shipment)
    return changed
