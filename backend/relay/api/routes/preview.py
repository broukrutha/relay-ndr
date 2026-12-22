"""Practice desks. A browser's random key opens only the shipments it created,
all of them in the TMS sandbox (see ops/practice.py)."""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, Header, HTTPException, Request

from relay.api.deps import get_engine
from relay.api.routes.desk import Scenario
from relay.api.routes.ops import Desk, desk_routes, detail
from relay.conversation.engine import Engine
from relay.integrations.tms.client import TmsRateLimited
from relay.integrations.tms.sandbox import SandboxError
from relay.ops import practice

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
        raise HTTPException(429, detail="The TMS sandbox allows 30 requests a minute. Try again in a moment.") from None
    except SandboxError:
        raise HTTPException(503, detail="The TMS sandbox did not answer. Try again in a moment.") from None
    desk = visitor(request.headers["authorization"], desk.engine)
    with desk.engine.sf() as session:
        return {"conversation_id": cid, "case": detail(session, desk, cid)}


router.include_router(desk_routes("/api/preview", visitor))
