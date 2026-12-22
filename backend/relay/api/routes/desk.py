"""Operator queue metrics, synthetic demos and per-conversation chat capabilities."""

import hmac
import os
from pathlib import Path
from statistics import median
from typing import Literal

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel
from sqlalchemy import func, select

from relay.api.deps import get_engine, require_ops
from relay.api.schemas import ChatInput, CustomerMessage
from relay.conversation.engine import Engine, NoOpenNdr
from relay.core import audit
from relay.core.tenants import TenantKeyExpired
from relay.db.models import Conversation, Event, Message, Ndr, Tenant
from relay.integrations.tms.client import TmsError
from relay.integrations.tms.status import is_delivered, is_terminal, normalise

router = APIRouter()
desk = APIRouter(prefix="/api/ops", dependencies=[Depends(require_ops)])
STATIC = Path(__file__).resolve().parents[2] / "web"


@router.get("/speech.js")
def speech_controls():
    return FileResponse(STATIC / "speech.js", media_type="application/javascript")


@router.get("/ops")
@router.get("/")
@router.get("/chat")
def home(request: Request):
    if getattr(request.app.state, "public_demo", False) and (
        request.url.path == "/" or request.url.query == "practice"
    ):
        html = (STATIC / "index.html").read_text(encoding="utf-8")
        return HTMLResponse(
            html.replace("const preview = false", "const preview = true"),
            headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
        )
    return FileResponse(
        STATIC / "index.html", headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}
    )


def chat_key(engine, cid):
    return engine.vault.fingerprint("customer-view:" + cid)


@desk.get("/conversations/{cid}/link")
def link(cid: str, engine: Engine = Depends(get_engine)):
    with engine.sf() as db:
        conv = db.get(Conversation, cid)
        if not conv or conv.opted_out:
            raise HTTPException(404)
    return {"link": f"/chat#{cid}.{chat_key(engine, cid)}"}


def require_chat(cid: str, authorization: str = Header(default=""), engine: Engine = Depends(get_engine)):
    if not hmac.compare_digest(authorization.encode(), ("Bearer " + chat_key(engine, cid)).encode()):
        raise HTTPException(403)


@router.get("/api/chat/{cid}", dependencies=[Depends(require_chat)])
def read_chat(cid: str, engine: Engine = Depends(get_engine)):
    from relay.api.routes.calling_agent import enabled, sarvam_enabled

    with engine.sf() as db:
        conv = db.get(Conversation, cid)
        if not conv:
            raise HTTPException(404)
        messages = db.scalars(select(Message).where(Message.conversation_id == cid).order_by(Message.id))
        return {
            "opted_out": conv.opted_out,
            "language": conv.language,
            "calling_agent": enabled(engine)
            and conv.channel == "chat"
            and not (conv.opted_out or conv.human_takeover),
            "server_voice": sarvam_enabled(engine) and conv.channel == "chat" and not conv.opted_out,
            "reminded": bool(conv.reminder_count and not conv.last_customer_at),
            "human_takeover": conv.human_takeover,
            "messages": [{"actor": m.actor, "channel": m.channel, "text": m.text, "at": m.created_at} for m in messages],
        }


@router.post("/api/chat/{cid}", dependencies=[Depends(require_chat)])
def send_chat(cid: str, body: ChatInput, engine: Engine = Depends(get_engine)):
    if not body.text.strip():
        raise HTTPException(422)
    engine.handle_customer_message(cid, body.text, channel="voice" if body.dictated else "chat")
    return read_chat(cid, engine)


@desk.post("/conversations/{cid}/reply")
def reply(cid: str, body: CustomerMessage, engine: Engine = Depends(get_engine)):
    if not body.text.strip():
        raise HTTPException(422)
    with engine.sf.begin() as db:
        conv = db.get(Conversation, cid, with_for_update=True)
        if not conv or conv.opted_out or not conv.human_takeover:
            raise HTTPException(409, detail="Take over an active conversation before replying.")
        now = engine.clock.now()
        db.add(
            Message(
                conversation_id=cid,
                actor="agent",
                text=body.text,
                language=conv.language,
                channel=conv.channel,
                created_at=now,
            )
        )
        conv.updated_at = now
        audit.record(
            db,
            engine.clock,
            kind="agent.replied",
            actor="agent",
            conversation_id=cid,
            ndr_pk=conv.ndr_pk,
            tenant_id=conv.tenant_id,
        )
    return {"ok": True}


def simulated(engine):
    return engine.settings.tms_mode == "simulator"


def demo_enabled(engine) -> bool:
    """Synthetic demo shipments: always against the local simulator; against
    the challenge's TMS sandbox only when RELAY_SANDBOX_DEMO allows it. Never
    against a custom (production) TMS."""
    mode = engine.settings.tms_mode
    return mode == "simulator" or (mode == "sandbox" and engine.settings.sandbox_demo)


@desk.post("/conversations/{cid}/refresh")
def refresh_status(cid: str, engine: Engine = Depends(get_engine)):
    """Read final delivery from the TMS. No inferred deliveries from bookings."""
    with engine.sf() as db:
        conv = db.get(Conversation, cid)
        if not conv:
            raise HTTPException(404)
        awb = db.get(Ndr, conv.ndr_pk).awb
        tenant = db.get(Tenant, conv.tenant_id)
        db.expunge(tenant)
    try:
        with engine.tms_for_tenant(tenant) as client:
            record = client.get_shipment(awb)
    except (TmsError, ValueError, TenantKeyExpired):
        raise HTTPException(503, detail="Shipment check unavailable") from None
    if record.get("awb") != awb:
        raise HTTPException(502, detail="Shipment mismatch")
    status = normalise(record.get("status"))
    if is_terminal(status):
        with engine.sf.begin() as db:
            ndr = db.get(Ndr, conv.ndr_pk, with_for_update=True)
            if ndr.tms_status != status:
                ndr.tms_status = status
                audit.record(
                    db,
                    engine.clock,
                    kind="shipment." + status.lower(),
                    tenant_id=ndr.tenant_id,
                    ndr_pk=ndr.id,
                    conversation_id=cid,
                )
    return {"status": status}


@desk.get("/metrics")
def metrics(request: Request, engine: Engine = Depends(get_engine)):
    piggyback = getattr(request.app.state, "piggyback", None)
    if piggyback is not None:
        piggyback.maybe_run(engine)
    return scoped_metrics(engine)


def scoped_metrics(engine, tenant_id=None):
    with engine.sf() as db:
        resolved = (
            select(Event.conversation_id, func.min(Event.created_at).label("resolved_at"))
            .where(Event.kind == "conversation.resolved")
            .group_by(Event.conversation_id)
            .subquery()
        )
        rows = db.execute(
            select(
                Conversation.state,
                Conversation.last_bot_at,
                Conversation.last_customer_at,
                Conversation.created_at,
                resolved.c.resolved_at,
                Conversation.workflow,
                Ndr.attempted_at,
                Ndr.tenant_id,
                Ndr.awb,
                Ndr.tms_status,
            )
            .join(Ndr, Conversation.ndr_pk == Ndr.id)
            .outerjoin(resolved, Conversation.id == resolved.c.conversation_id)
            .where(Conversation.tenant_id == tenant_id if tenant_id else Conversation.channel != "demo")
        ).all()
    done = [r for r in rows if r.resolved_at]
    times = [max(0, (r.resolved_at - (r.attempted_at or r.created_at)).total_seconds()) for r in done]
    final = {
        (r.tenant_id, r.awb)
        for r in rows
        if is_terminal(r.tms_status)  # live returns are RTO_CONFIRMED: every RTO stage counts
    }
    rescued = {(r.tenant_id, r.awb) for r in rows if is_delivered(r.tms_status)}
    cost = os.getenv("RELAY_TOTAL_COST_INR", "")
    per_rescue = (
        round(float(cost) / len(rescued), 2) if rescued and cost.replace(".", "", 1).isdigit() else None
    )
    return {
        "cost_per_rescue_inr": per_rescue,
        "contacted": sum(bool(r.last_bot_at) for r in rows),
        "replied": sum(bool(r.last_customer_at) for r in rows),
        "resolved": len(done),
        "total": len(rows),
        "escalated": sum(r.state == "escalated" for r in rows),
        "scheduled": sum(r.workflow == "reattempt" for r in done),
        "median_seconds": round(median(times)) if times else None,
        "rescued_pct": round(100 * len(rescued) / len(final), 1) if final else None,
        "final_shipments": len(final),
        "delivered": len(rescued),
        "simulator": simulated(engine),
        "tms_mode": engine.settings.tms_mode,
        "demo": demo_enabled(engine),
    }


class Scenario(BaseModel):
    reason: Literal[
        "CUSTOMER_NOT_REACHABLE",
        "FUTURE_DELIVERY_REQUESTED",
        "ADDRESS_ISSUE",
        "COD_NOT_READY",
        "CUSTOMER_REFUSED",
    ]
    language: Literal["en", "hinglish", "hi", "ta"]


@desk.post("/demo")
def demo(body: Scenario, request: Request, engine: Engine = Depends(get_engine)):
    if not demo_enabled(engine):
        raise HTTPException(404)
    transport = getattr(request.app.state, "tms_transport", None)
    try:
        with httpx.Client(base_url=engine.settings.tms_base_url, timeout=10, transport=transport) as tms:
            key = (
                tms.post("/v1/sandbox/tenants", json={"name": "Relay demo"})
                .raise_for_status()
                .json()["api_key"]
            )
            item = (
                tms.post(
                    "/v1/sandbox/ndr",
                    headers={"Authorization": "Bearer " + key},
                    json={"reason_code": body.reason, "language": body.language},
                )
                .raise_for_status()
                .json()
            )
        cid, _ = engine.start_conversation(key, item["awb"], channel="chat")
        return {"conversation_id": cid}
    except (httpx.HTTPError, TmsError, TenantKeyExpired, NoOpenNdr, KeyError, ValueError):
        raise HTTPException(503, detail="Demo TMS unavailable") from None


router.include_router(desk)
