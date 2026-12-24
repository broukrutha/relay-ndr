"""Practice desks. A browser's random key opens only the shipments it created,
all of them in the TMS sandbox (see ops/practice.py)."""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert

from relay.api.deps import get_engine
from relay.api.routes.desk import KINDS, LANGUAGES, BrandUpdate, Scenario, brand_values, brand_view
from relay.api.routes.ops import Desk, desk_routes, detail
from relay.api.routes.orders import order_routes
from relay.conversation.engine import Engine
from relay.db.models import BrandSetting, Conversation, Ndr
from relay.integrations.tms.client import TmsRateLimited
from relay.integrations.tms.sandbox import SandboxError
from relay.live.updates import MAX_WAIT_S, follow
from relay.ops import orders, practice

_KEY = re.compile(r"Bearer demo_[a-f0-9]{32}")


def visitor(authorization: str = Header(default=""), engine: Engine = Depends(get_engine)) -> Desk:
    if not _KEY.fullmatch(authorization):
        raise HTTPException(401)
    tag = engine.vault.fingerprint("practice-desk:" + authorization)
    return Desk(engine, practice=True, tenant_id=practice.find(engine, tag), tag=tag)


router = APIRouter()


@router.post("/api/preview/demo")
def create(body: Scenario, request: Request, desk: Desk = Depends(visitor)) -> dict:
    try:
        cid = practice.create(
            desk.engine, desk.tag, body.reason, body.language, transport=request.app.state.tms_transport
        )
    except practice.LimitReached as why:
        raise HTTPException(429, detail=str(why)) from None
    except TmsRateLimited:
        raise HTTPException(
            429, detail="The TMS sandbox allows 30 requests a minute. Try again in a moment."
        ) from None
    except SandboxError:
        raise HTTPException(503, detail="The TMS sandbox did not answer. Try again in a moment.") from None
    desk = visitor(request.headers["authorization"], desk.engine)
    with desk.engine.sf() as session:
        return {"conversation_id": cid, "case": detail(session, desk, cid)}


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
        .join(Conversation, Conversation.ndr_pk == Ndr.id)
        .where(desk.scope, Conversation.channel == "demo", Ndr.brand.is_not(None))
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
                .values(brand=brand, tenant_id=desk.tenant_id, voice_enabled=False, created_at=now, **values)
                .on_conflict_do_update(constraint="uq_brand_settings_tenant_brand", set_=values)
            )
    return demo_brands(desk)


@router.put("/api/preview/brands/{brand}")
def save_demo_brand(brand: str, body: BrandUpdate, desk: Desk = Depends(visitor)):
    return _change_brand(desk, brand, body)


@router.delete("/api/preview/brands/{brand}")
def reset_demo_brand(brand: str, desk: Desk = Depends(visitor)):
    return _change_brand(desk, brand, None)
