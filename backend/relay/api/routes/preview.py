"""Practice desks. A browser's random key opens only the account it created in
the TMS sandbox. A sandbox key opens the account it belongs to (see ops/practice.py)."""

from __future__ import annotations

import re
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert

from relay.api.deps import get_engine
from relay.api.routes.desk import KINDS, LANGUAGES, BrandUpdate, Scenario, brand_values, brand_view
from relay.api.routes.ops import Desk, desk_routes, detail
from relay.api.routes.orders import order_routes
from relay.conversation.engine import Engine
from relay.core.tenants import TenantKeyExpired
from relay.db.models import BrandSetting, Conversation, Ndr
from relay.integrations.tms.client import TmsError, TmsRateLimited, TmsRejected
from relay.integrations.tms.sandbox import SandboxError
from relay.live.updates import MAX_WAIT_S, follow
from relay.ops import feed, orders, practice

_KEY = re.compile(r"Bearer demo_[a-f0-9]{32}")
_PASS = re.compile(r"Bearer (acct_ten_[a-f0-9]{32}\.\d{10}\.[a-f0-9]{64})")


def visitor(authorization: str = Header(default=""), engine: Engine = Depends(get_engine)) -> Desk:
    if account := _PASS.fullmatch(authorization):
        tenant_id = practice.holder(engine, account[1])
        if not tenant_id:
            raise HTTPException(401)
        return Desk(engine, practice=True, tenant_id=tenant_id, connected=True)
    if not _KEY.fullmatch(authorization):
        raise HTTPException(401)
    tag = engine.vault.fingerprint("practice-desk:" + authorization)
    return Desk(engine, practice=True, tenant_id=practice.find(engine, tag), tag=tag)


router = APIRouter()


@router.post("/api/preview/demo")
def create(body: Scenario, request: Request, desk: Desk = Depends(visitor)) -> dict:
    try:
        cid = practice.create(
            desk.engine,
            desk.tag,
            body.reason,
            body.language,
            account=desk.tenant_id if desk.connected else None,
            lose_reply=body.lose_reply,
            transport=request.app.state.tms_transport,
        )
    except practice.LimitReached as why:
        raise HTTPException(429, detail=str(why)) from None
    except TmsRateLimited:
        raise HTTPException(
            429, detail="The TMS sandbox allows 30 requests a minute. Try again in a moment."
        ) from None
    except (SandboxError, TenantKeyExpired):
        raise HTTPException(503, detail="The TMS sandbox did not answer. Try again in a moment.") from None
    desk = visitor(request.headers["authorization"], desk.engine)
    with desk.engine.sf() as session:
        return {"conversation_id": cid, "case": detail(session, desk, cid)}


class AccountKey(BaseModel):
    tms_api_key: str = Field(min_length=8, max_length=200, pattern=r"^[!-~]+$")


@router.post("/api/preview/account")
def open_account(body: AccountKey, request: Request, engine: Engine = Depends(get_engine)) -> dict:
    """Open the desk of a TMS sandbox account with its key. The browser gets a
    pass for 12 hours; the key itself never goes back to it."""
    if not engine.settings.enable_eval_endpoints:  # a key may open cases only while the evaluator may, too
        raise HTTPException(404)
    try:
        tenant_id = practice.connect(engine, body.tms_api_key, transport=request.app.state.tms_transport)
    except TmsRejected:
        raise HTTPException(422, detail="The TMS does not know this key. Check it and try again.") from None
    except TmsRateLimited:
        raise HTTPException(429, detail="This key has used its 30 requests for this minute. Try again in a moment.") from None
    except TmsError:
        raise HTTPException(503, detail="The TMS sandbox did not answer. Try again in a moment.") from None
    return {"account": practice.pass_for(engine, tenant_id)}


def _account(desk: Desk) -> str:
    if not desk.tenant_id:
        raise HTTPException(404, detail="Create a test shipment first.")
    return desk.tenant_id


@router.post("/api/preview/feed")
def read_feed(desk: Desk = Depends(visitor)) -> dict:
    """Read on in the account's failed deliveries. `wait_s` says when to ask again."""
    try:
        # Somebody may be testing the evaluator routes with the same key: leave them half of the requests.
        return feed.advance(desk.engine, _account(desk), share=15 if desk.connected else 24)
    except feed.FeedProblem as why:
        raise HTTPException(503 if isinstance(why, feed.NoAnswer) else 409, detail=str(why)) from None


@router.get("/api/preview/feed")
def not_contacted(
    desk: Desk = Depends(visitor),
    q: str = Query(default="", max_length=100),
    language: str = Query(default="", max_length=20),
    reason: str = Query(default="", max_length=60),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=100_000),
) -> dict:
    with desk.engine.sf() as session:
        return feed.waiting(
            session, _account(desk), q=q, language=language, reason=reason, limit=limit, offset=offset
        )


class Chosen(BaseModel):
    ids: list[UUID] = Field(min_length=1, max_length=feed.CHATS_AT_ONCE)


@router.post("/api/preview/feed/contact")
def start_chats(body: Chosen, desk: Desk = Depends(visitor)) -> dict:
    engine, tenant_id = desk.engine, _account(desk)
    with engine.sf() as session:
        today = select(func.count()).where(
            Conversation.tenant_id == tenant_id, Conversation.created_at > engine.clock.now() - practice.DAY
        )
        if session.scalar(today) + len(body.ids) > practice.CHATS_PER_DESK:
            raise HTTPException(429, detail="This account has had its chats for today. Please come back tomorrow.")
    return {"opened": feed.contact(engine, tenant_id, body.ids)}


router.include_router(desk_routes("/api/preview", visitor))
router.include_router(order_routes("/api/preview", visitor))


@router.get("/api/preview/orders")
async def my_orders(
    request: Request,
    desk: Desk = Depends(visitor),
    since: str = Query(default="", max_length=200),
    wait: float = Query(default=0, ge=0, le=MAX_WAIT_S),
):
    """The demo account in the app: this browser's shipments, and a few examples."""

    def build() -> dict:
        with desk.engine.sf() as session:
            mine = orders.orders(session, desk.engine, desk.scope) if desk.tenant_id else []
        return {"orders": mine, "samples": orders.samples(desk.engine)}

    return await follow(request, build, desk.concerns, since=since, wait=wait)


def _seen_brands(desk: Desk):
    return (
        select(Ndr.brand, func.count(Conversation.id))
        .outerjoin(Conversation, Conversation.ndr_pk == Ndr.id)
        .where(Ndr.tenant_id == desk.tenant_id, Ndr.brand.is_not(None))
        .group_by(Ndr.brand)
    )


@router.get("/api/preview/brands")
def demo_brands(desk: Desk = Depends(visitor)):
    items = []
    if desk.tenant_id:
        with desk.engine.sf() as db:
            for brand, count in db.execute(_seen_brands(desk).order_by(Ndr.brand)):
                row = db.scalar(
                    select(BrandSetting).where(
                        BrandSetting.tenant_id == desk.tenant_id, BrandSetting.brand == brand
                    )
                )
                items.append(
                    {
                        "brand": brand,
                        "conversations": count,
                        "custom": row is not None,
                        "settings": brand_view(row, desk.engine),
                    }
                )
    return {"items": items, "languages": list(LANGUAGES), "actions": list(KINDS)}


def _change_brand(desk: Desk, brand: str, body: BrandUpdate | None):
    # NULL is a platform-wide setting. A brand cannot be edited until this
    # browser has a tenant and a sample shipment from that brand.
    with desk.engine.sf.begin() as db:
        if not desk.tenant_id or not db.scalar(_seen_brands(desk).where(Ndr.brand == brand)):
            raise HTTPException(404, detail="Create a sample shipment for this brand first.")
        if body is None:
            db.execute(
                delete(BrandSetting).where(
                    BrandSetting.tenant_id == desk.tenant_id, BrandSetting.brand == brand
                )
            )
        else:
            now = desk.engine.clock.now()
            values = brand_values(body, now)
            db.execute(
                insert(BrandSetting)
                .values(brand=brand, tenant_id=desk.tenant_id, created_at=now, **values)
                .on_conflict_do_update(constraint="uq_brand_settings_tenant_brand", set_=values)
            )
    return demo_brands(desk)


@router.put("/api/preview/brands/{brand}")
def save_demo_brand(brand: str, body: BrandUpdate, desk: Desk = Depends(visitor)):
    return _change_brand(desk, brand, body)


@router.delete("/api/preview/brands/{brand}")
def reset_demo_brand(brand: str, desk: Desk = Depends(visitor)):
    return _change_brand(desk, brand, None)
