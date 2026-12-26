"""What became of each booked re-attempt, asked without anybody pressing a button.

A booking is not a delivery. Once the booked time is over, the shipment is read
again until the TMS names a final status: that is what "Rescued" is counted from.
The reads are few and give way to customers, who share the same 30 requests a minute.
"""

from __future__ import annotations

import logging
import uuid
from datetime import timedelta
from typing import Any

import httpx
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from relay.conversation.engine import Engine
from relay.conversation.policy import is_over
from relay.core import audit
from relay.core.clock import ist_now
from relay.core.tenants import TenantKeyExpired
from relay.db.models import CONFIRMED, LIVE_ACTION_STATUSES, Action, Conversation, Ndr, Tenant, latest_attempt
from relay.integrations.tms.client import TmsError
from relay.integrations.tms.status import END_STATES, is_terminal, normalise

log = logging.getLogger("relay.maintenance")
EVERY = timedelta(hours=6)
GIVE_UP = timedelta(days=5)  # after the booked day; the case then keeps "awaiting outcome"


def keep(session: Session, engine: Engine, conv: Conversation, ndr_pk: uuid.UUID, shipment: dict[str, Any]) -> str:
    """Store a final status the TMS reported. Bookings never count as deliveries."""
    status = normalise(shipment.get("status"))
    # An AWB lookup cannot tell us which attempt won. Recheck after I/O,
    # including when an operator presses Refresh on a historical case.
    conv = session.get(Conversation, conv.id, with_for_update=True)
    ndr = session.scalar(select(Ndr).where(Ndr.id == ndr_pk, Ndr.id == latest_attempt()).with_for_update())
    if not conv or not ndr or conv.ndr_pk != ndr.id or shipment.get("awb") != ndr.awb:
        return status
    ndr.looked_at = engine.clock.now()
    if is_terminal(status) and ndr.tms_status != status:
        ndr.tms_status = status
        conv.followup_due_at = None
        audit.record(session, engine.clock, kind="shipment." + status.lower(), **engine._ctx(conv))
    return status


def _next(engine: Engine) -> tuple[Tenant, Conversation, uuid.UUID, str] | None:
    """Claim the booking whose answer is due the longest. Two passes never ask about the same one."""
    now, today = engine.clock.now(), ist_now(engine.clock)
    known = func.upper(func.trim(func.coalesce(Ndr.tms_status, "")))
    day = Action.payload["date"].as_string()
    returning = select(Action.ndr_pk).where(Action.kind == "rto", Action.status.in_(LIVE_ACTION_STATUSES))
    with engine.sf.begin() as session:
        due = session.execute(
            select(Ndr, Conversation, Tenant, Action.payload)
            .join(Action, Action.ndr_pk == Ndr.id)
            .join(Conversation, Conversation.ndr_pk == Ndr.id)
            .join(Tenant, Tenant.id == Ndr.tenant_id)
            .where(
                Ndr.id == latest_attempt(),
                ~Conversation.opted_out,
                Ndr.id.not_in(returning),
                or_(Tenant.tms_retry_at.is_(None), Tenant.tms_retry_at <= now),
                Action.kind == "reattempt",
                Action.status.in_(CONFIRMED),
                day <= today.date().isoformat(),
                day >= (today - GIVE_UP).date().isoformat(),
                known.not_in(END_STATES),
                ~known.startswith("RTO"),
                or_(Ndr.looked_at.is_(None), Ndr.looked_at <= now - EVERY),
                Tenant.key_expires_at > now,
                Tenant.practice_tag.is_(None),  # no courier ever takes a visitor's test shipment out
            )
            .order_by(Ndr.looked_at.asc().nulls_first(), day)
            .limit(20)
            .with_for_update(of=Ndr, skip_locked=True)
        ).all()
        for ndr, conv, tenant, booked in due:
            if is_over(booked, today):
                ndr.looked_at = now
                session.flush()
                session.expunge(tenant)
                session.expunge(conv)
                return tenant, conv, ndr.id, ndr.awb
    return None


def collect(engine: Engine, limit: int = 1) -> int:
    """Look at up to `limit` bookings. A read that fails is tried again at the next turn."""
    asked = 0
    while asked < limit and (found := _next(engine)):
        tenant, conv, ndr_pk, awb = found
        asked += 1
        try:
            with engine.tms_for_tenant(tenant) as client:
                shipment = client.get_shipment(awb, spare=True)
        except (TmsError, TenantKeyExpired, ValueError, httpx.HTTPError) as exc:
            log.info("delivery result not read: %s", type(exc).__name__)
            continue
        if shipment.get("awb") == awb:
            with engine.sf.begin() as session:
                keep(session, engine, conv, ndr_pk, shipment)
    return asked
