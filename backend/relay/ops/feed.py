"""An account's failed deliveries, read from the TMS on request.

The TMS answers 50 at a time and allows 30 requests a minute, so a feed of
2,000 takes more than a minute. The desk asks for one step after the other:
each reads pages until its time or the minute's share is used up, stores them
and says when to go on. Where it stopped is kept with the account, so an import
survives a closed page, and a page read twice stores nothing twice.

Reading contacts nobody. A chat starts when somebody on the desk asks for it.
(With RELAY_POLL_KEY set, the worker reads the feed and starts chats by itself.)
"""

from __future__ import annotations

import math
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, exists, func, null, or_, select, update
from sqlalchemy.orm import Session

from relay.bootstrap import reserve
from relay.conversation.engine import Engine
from relay.core.tenants import TenantKeyExpired
from relay.db.models import Conversation, Event, Ndr, Tenant, TestTms
from relay.ingestion.poller import insert_page
from relay.integrations.tms.client import NdrPage, TmsError, TmsRateLimited, TmsRejected

SOURCE = "import"
PER_PAGE = 50
STEP_S = 1.5  # one request of the desk, so that its progress shows; the next one goes on from there
LEASE_S = 45.0  # a step that died gives way after this
IMPORTS_A_DAY = 40  # accounts that may start one in 24 hours: 2,000 deliveries take about 2.3 MB
KEEP = timedelta(hours=24)  # imported deliveries nobody was contacted about
KEEP_TEST = timedelta(days=45)  # the demo's own test shipments, unused for this long
CHATS_AT_ONCE = 20


class FeedProblem(Exception):
    """The text is for the operator."""


class NoAnswer(FeedProblem):
    """It may work in a moment. The desk goes on by itself."""


def _fresh() -> dict[str, Any]:
    return {"page": 1, "total": None, "requests": 0, "pages": 0, "tail": False, "busy": 0.0}


def _begin(session: Session, tenant: Tenant, now: datetime) -> dict[str, Any]:
    """Claim the next step. The caller commits."""
    state = dict(tenant.feed) if tenant.feed else None
    if state is None:
        started = Tenant.feed["started"].as_float()
        if session.scalar(select(func.count()).where(started > now.timestamp() - 86400)) >= IMPORTS_A_DAY:
            raise FeedProblem("Too many accounts were imported today. Please come back tomorrow.")
        state = {**_fresh(), "started": now.timestamp()}
    elif state["page"] is None:  # finished before: look for what is new
        state |= {"page": 1, "tail": True}
    state["busy"] = now.timestamp() + LEASE_S
    tenant.feed = state
    return state


def _next(state: dict[str, Any], page: NdrPage) -> int | None:
    """The page to read after this one."""
    before, state["total"] = state["total"], page.total
    here = state["page"]
    if not state["tail"] and here > 1 and before and page.total and page.total < before:
        return here - 1  # one was settled meanwhile and the rest moved up: read the seam again
    if state["tail"] and here == 1 and page.next_page and page.total:
        # New ones come last. Page 1 says how many pages there are; then only the end is read.
        return max(page.next_page, math.ceil(page.total / PER_PAGE) - 1)
    return page.next_page


def advance(engine: Engine, tenant_id: str, *, share: int = 24, step_s: float = STEP_S) -> dict[str, Any]:
    """Read on where the last step stopped."""
    now = engine.clock.now()
    with engine.sf.begin() as session:
        tenant = session.get(Tenant, tenant_id, with_for_update={"key_share": True})
        if tenant.feed and tenant.feed["busy"] > now.timestamp():
            return {**view(session, tenant_id), "wait_s": 2}  # another window is on it
        state = _begin(session, tenant, now)
        session.flush()
        session.expunge(tenant)

    def counted(_feed: bool) -> None:
        reserve(engine.sf, engine.clock, tenant_id, True, share)
        state["requests"] += 1

    end = time.monotonic() + step_s
    wait = 0.0
    problem = None
    try:
        with engine.tms_for_tenant(tenant) as client:
            client.reserve = counted
            while state["page"] and time.monotonic() < end:
                page = client.list_ndrs(page=state["page"], per_page=PER_PAGE)
                with engine.sf.begin() as session:
                    insert_page(session, engine.vault, engine.clock, tenant_id, page.items, SOURCE)
                state["pages"] += 1
                state["page"] = _next(state, page)
    except TmsRateLimited as limit:
        wait = max(1.0, limit.retry_after)
    except TenantKeyExpired:
        problem = FeedProblem("Relay no longer holds the key of this account.")
    except TmsRejected:
        problem = FeedProblem("The TMS no longer accepts the key of this account.")
    except TmsError:
        problem = NoAnswer("The TMS did not answer. Try again in a moment.")
    state["busy"] = 0.0
    if not problem:
        state["at"] = engine.clock.now().timestamp()
    with engine.sf.begin() as session:
        session.execute(update(Tenant).where(Tenant.id == tenant_id).values(feed=state))
    if problem:
        raise problem
    with engine.sf() as session:
        return {**view(session, tenant_id), "wait_s": math.ceil(wait)}


def _not_contacted(tenant_id: str):
    return (
        Ndr.tenant_id == tenant_id,
        Ndr.source == SOURCE,
        ~exists().where(Conversation.ndr_pk == Ndr.id),
    )


def view(session: Session, tenant_id: str | None) -> dict[str, Any]:
    """What the desk says about the feed."""
    state = session.scalar(select(Tenant.feed).where(Tenant.id == tenant_id)) if tenant_id else None
    if not state:
        return {"state": "none"}
    page, total = state["page"], state["total"]
    return {
        "state": "done" if page is None else "reading",
        "read": total if page is None or state["tail"] else min((page - 1) * PER_PAGE, total or 0),
        "total": total,
        "repeated": state["requests"] - state["pages"],
        "read_at": datetime.fromtimestamp(state["at"], UTC).isoformat() if state.get("at") else None,
        "waiting": session.scalar(select(func.count()).select_from(Ndr).where(*_not_contacted(tenant_id))),
    }


def waiting(session: Session, tenant_id: str, *, q: str = "", language: str = "", reason: str = "",
            limit: int = 20, offset: int = 0) -> dict[str, Any]:
    """Failed deliveries whose customer has not been contacted, the newest first."""
    where = [*_not_contacted(tenant_id)]
    if language:
        where.append(Ndr.preferred_language == language)
    if reason:
        where.append(Ndr.reason_code == reason)
    if words := q.strip().replace("\x00", ""):
        where.append(or_(Ndr.awb.icontains(words, autoescape=True), Ndr.brand.icontains(words, autoescape=True)))
    rows = session.scalars(
        select(Ndr).where(*where).order_by(Ndr.attempted_at.desc().nulls_last(), Ndr.id).offset(offset).limit(limit)
    )
    return {
        "items": [
            {
                "id": str(ndr.id),
                "awb": ndr.awb,
                "brand": ndr.brand,
                "reason_code": ndr.reason_code,
                "attempt_no": ndr.attempt_no,
                "attempted_at": ndr.attempted_at.isoformat() if ndr.attempted_at else None,
                "payment_mode": ndr.payment_mode,
                "cod_amount": ndr.cod_amount,
                "language": ndr.preferred_language,
            }
            for ndr in rows
        ],
        "found": session.scalar(select(func.count()).select_from(Ndr).where(*where)),
    }


def contact(engine: Engine, tenant_id: str, ids: list[uuid.UUID]) -> list[str]:
    """Start the chat of each of these deliveries. One that has a chat already is left as it is."""
    opened = []
    for ndr_id in ids[:CHATS_AT_ONCE]:
        with engine.sf.begin() as session:
            ndr = session.scalars(
                select(Ndr).where(Ndr.id == ndr_id, Ndr.tenant_id == tenant_id).with_for_update()
            ).first()
            if ndr is None or session.scalar(select(Conversation.id).where(Conversation.ndr_pk == ndr.id)):
                continue
            # Its record begins when Relay learned of it, not when somebody pressed the button.
            session.add(
                Event(
                    tenant_id=tenant_id,
                    ndr_pk=ndr.id,
                    kind="ndr.ingested",
                    actor="system",
                    detail={"source": SOURCE, "reason_code": ndr.reason_code, "attempt_no": ndr.attempt_no},
                    created_at=ndr.first_seen_at,
                )
            )
            session.flush()
            opened.append(engine._create_conversation(session, ndr, channel="demo"))
    return opened


def forget(engine: Engine) -> int:
    """Imported deliveries nobody was contacted about are not kept, nor old test shipments."""
    old = engine.clock.now() - KEEP
    with engine.sf.begin() as session:
        gone = session.execute(
            delete(Ndr).where(
                Ndr.source == SOURCE, Ndr.first_seen_at < old, ~exists().where(Conversation.ndr_pk == Ndr.id),
                ~exists().where(Event.ndr_pk == Ndr.id),
            )
        ).rowcount
        session.execute(delete(TestTms).where(TestTms.updated_at < engine.clock.now() - KEEP_TEST))
        session.execute(
            update(Tenant)
            .where(Tenant.feed["started"].as_float() < old.timestamp(), Tenant.feed["busy"].as_float() < engine.clock.now().timestamp())
            .values(feed=null())
        )
    return gone
