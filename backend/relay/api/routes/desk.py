"""Operator queue metrics, synthetic demos and per-conversation chat capabilities."""

import hmac
import logging
import os
import re
from pathlib import Path
from statistics import median
from typing import Literal

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, func, select, text
from sqlalchemy.dialects.postgresql import insert

from relay.api.deps import get_engine, require_ops
from relay.api.schemas import ChatInput, CustomerMessage
from relay.conversation.engine import Engine, NoOpenNdr
from relay.core import audit
from relay.core.tenants import TenantKeyExpired
from relay.db.models import Action, BrandSetting, Conversation, Event, Message, Ndr, Tenant
from relay.integrations.tms.client import TmsError
from relay.integrations.tms.status import is_delivered, is_terminal, normalise

router = APIRouter()
desk = APIRouter(prefix="/api/ops", dependencies=[Depends(require_ops)])
STATIC = Path(__file__).resolve().parents[2] / "web"
log = logging.getLogger("relay.desk")

# Safety events counted on the desk: each is recorded where the guard fires.
SAFETY_EVENTS = {
    "lost_responses_recovered": ("action.reconciled_found",),
    "duplicates_blocked": ("action.duplicate_blocked", "action.already_applied"),
    "stale_writes_blocked": ("action.blocked_stale_state",),
    "messages_held": ("message.suppressed",),
    "reminders_deferred": ("message.deferred",),
    "payment_data_masked": ("privacy.payment_data_masked",),
    "resends_ignored": ("message.duplicate_ignored",),
}
OPEN_WRITES = ("pending", "in_flight", "uncertain", "acknowledged")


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
    engine.handle_customer_message(cid, body.text, channel="voice" if body.dictated else "chat", ref=body.ref)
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
    scope = Conversation.tenant_id == tenant_id if tenant_id else Conversation.channel != "demo"
    with engine.sf() as db:
        kinds = [k for group in SAFETY_EVENTS.values() for k in group]
        events = dict(
            db.execute(
                select(Event.kind, func.count())
                .join(Conversation, Event.conversation_id == Conversation.id)
                .where(scope, Event.kind.in_(kinds))
                .group_by(Event.kind)
            ).all()
        )
        writes = db.execute(
            select(
                Action.status,
                Action.escalated,
                func.count(),
                func.coalesce(func.sum(func.greatest(Action.attempt_count - 1, 0)), 0),
            )
            .join(Conversation, Action.conversation_id == Conversation.id)
            .where(scope)
            .group_by(Action.status, Action.escalated)
        ).all()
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
            .where(scope)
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
        "writes": {
            "verified": sum(n for st, _, n, _ in writes if st == "verified"),
            "confirming": sum(n for st, esc, n, _ in writes if st in OPEN_WRITES and not esc),
            "needs_person": sum(n for st, esc, n, _ in writes if st in OPEN_WRITES and esc),
            "failed": sum(n for st, _, n, _ in writes if st == "failed"),
            "cancelled": sum(n for st, _, n, _ in writes if st == "cancelled"),
            "retries": int(sum(r for *_, r in writes)),
        },
        "safety": {name: sum(events.get(k, 0) for k in group) for name, group in SAFETY_EVENTS.items()},
        "simulator": simulated(engine),
        "tms_mode": engine.settings.tms_mode,
        "demo": demo_enabled(engine),
    }


# ----------------------------------------------------------------------
# brand settings (platform-wide per brand; a tenant's own row still wins)
# ----------------------------------------------------------------------
LANGUAGES = ("en", "hinglish", "hi", "ta")
KINDS = ("reattempt", "address", "prepaid", "rto")
_DISPLAY_NAME = re.compile(r"[^\W_][\w&.,'’ -]{0,59}")


class BrandUpdate(BaseModel):
    display_name: str | None = Field(default=None, max_length=60)
    # At least one: to send every case to the team, turn the actions off instead.
    languages: list[Literal["en", "hinglish", "hi", "ta"]] = Field(min_length=1)
    actions_enabled: list[Literal["reattempt", "address", "prepaid", "rto"]]
    reminder_minutes: int = Field(ge=5, le=1440)
    quiet_start_hour: int = Field(ge=0, le=23)
    quiet_end_hour: int = Field(ge=0, le=23)

    @field_validator("languages", "actions_enabled")
    @classmethod
    def unique(cls, value):
        return list(dict.fromkeys(value))


def plain_name(value: str | None) -> str | None:
    """Shown to customers inside fixed templates: letters, digits and simple
    punctuation only, so it can never carry a link or markup."""
    value = " ".join((value or "").split())
    if not value:
        return None
    if not _DISPLAY_NAME.fullmatch(value) or re.search(r"(?i)https?|www\.|\.(com|in|io|net|org)\b", value):
        raise HTTPException(422, "Use letters, digits, spaces and & . , ' - only in the name (no links).")
    return value


def brand_view(row: BrandSetting | None, engine: Engine) -> dict:
    if row is None:  # built-in behaviour
        return {
            "display_name": None,
            "languages": list(LANGUAGES),
            "actions_enabled": list(KINDS),
            "reminder_minutes": engine.settings.reminder_after_minutes,
            "quiet_start_hour": 0,
            "quiet_end_hour": 0,
        }
    return {
        "display_name": row.display_name or None,
        "languages": [x for x in LANGUAGES if x in row.languages] if row.languages else list(LANGUAGES),
        "actions_enabled": [x for x in KINDS if x in row.actions_enabled],
        "reminder_minutes": row.reminder_minutes,
        "quiet_start_hour": row.quiet_start_hour,
        "quiet_end_hour": row.quiet_end_hour,
    }


@desk.get("/brands")
def brands(engine: Engine = Depends(get_engine)):
    with engine.sf() as db:
        seen = dict(
            db.execute(
                select(Ndr.brand, func.count(Conversation.id))
                .join(Conversation, Conversation.ndr_pk == Ndr.id)
                .where(Conversation.channel != "demo", Ndr.brand.is_not(None))
                .group_by(Ndr.brand)
            ).all()
        )
        rows = {r.brand: r for r in db.scalars(select(BrandSetting).where(BrandSetting.tenant_id.is_(None)))}
        items = [
            {
                "brand": brand,
                "conversations": seen.get(brand, 0),
                "custom": brand in rows,
                "settings": brand_view(rows.get(brand), engine),
            }
            for brand in sorted(set(seen) | set(rows))
        ]
    return {"items": items, "languages": list(LANGUAGES), "actions": list(KINDS)}


@desk.put("/brands/{brand}")
def save_brand(brand: str, body: BrandUpdate, engine: Engine = Depends(get_engine)):
    brand = brand.strip()
    if not brand or len(brand) > 120:
        raise HTTPException(422, "Unknown brand")
    now = engine.clock.now()
    values = {
        "display_name": plain_name(body.display_name) or "",
        "languages": body.languages,
        "actions_enabled": body.actions_enabled,
        "reminder_minutes": body.reminder_minutes,
        "quiet_start_hour": body.quiet_start_hour,
        "quiet_end_hour": body.quiet_end_hour,
        "updated_at": now,
    }
    with engine.sf.begin() as db:
        db.execute(
            insert(BrandSetting)
            .values(brand=brand, tenant_id=None, tone="friendly", voice_enabled=False, created_at=now, **values)
            .on_conflict_do_update(
                index_elements=["brand"], index_where=text("tenant_id IS NULL"), set_=values
            )
        )
    log.info("brand settings saved for %s", brand)
    return brands(engine)


@desk.delete("/brands/{brand}")
def reset_brand(brand: str, engine: Engine = Depends(get_engine)):
    with engine.sf.begin() as db:
        db.execute(delete(BrandSetting).where(BrandSetting.brand == brand.strip(), BrandSetting.tenant_id.is_(None)))
    log.info("brand settings reset for %s", brand.strip())
    return brands(engine)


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
