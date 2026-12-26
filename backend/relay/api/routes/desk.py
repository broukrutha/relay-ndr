"""Signing in, brand settings and test shipments on the company desk."""

import logging
import re
import time
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import AfterValidator, BaseModel, Field, field_validator
from sqlalchemy import delete, func, select, text
from sqlalchemy.dialects.postgresql import insert

from relay.api.deps import DESK_COOKIE, DESK_SESSION_S, desk_session, get_engine, require_ops
from relay.api.routes.ops import Desk, detail
from relay.conversation import languages
from relay.conversation.engine import Engine, NoOpenNdr
from relay.core.tenants import TenantKeyExpired
from relay.db.models import BrandSetting, Conversation, Ndr
from relay.integrations.tms.client import TmsError
from relay.integrations.tms.sandbox import Sandbox, SandboxError
from relay.ops.parcel import photo_address

router = APIRouter()
desk = APIRouter(prefix="/api/ops", dependencies=[Depends(require_ops)])
log = logging.getLogger("relay.desk")


@desk.post("/session", status_code=204)
def sign_in(request: Request, response: Response, engine: Engine = Depends(get_engine)) -> None:
    """Swap the operations token for a cookie scripts cannot read, so a reload
    or a tapped notification does not ask for the token again."""
    response.set_cookie(
        DESK_COOKIE,
        desk_session(request, int(time.time()) + DESK_SESSION_S),
        max_age=DESK_SESSION_S,
        path="/api/ops",
        httponly=True,
        samesite="strict",
        secure=engine.settings.public_url.startswith("https://"),
    )


@router.post("/api/ops/session/end", status_code=204)
def sign_out(response: Response) -> None:
    response.delete_cookie(DESK_COOKIE, path="/api/ops")

# ----------------------------------------------------------------------
# brand settings (platform-wide per brand; a tenant's own row still wins)
# ----------------------------------------------------------------------
LANGUAGES = tuple(languages.supported())
KINDS = ("reattempt", "address", "prepaid", "rto")
_DISPLAY_NAME = re.compile(r"[^\W_][\w&.,'’ -]{0,59}")


def _spoken(code: str) -> str:
    if code not in LANGUAGES:
        raise ValueError("unsupported language")
    return code


Spoken = Annotated[str, AfterValidator(_spoken)]


class BrandUpdate(BaseModel):
    tone: Literal["friendly", "concise"] = "friendly"
    display_name: str | None = Field(default=None, max_length=60)
    # At least one: to send every case to the team, turn the actions off instead.
    languages: list[Spoken] = Field(min_length=1)
    actions_enabled: list[Literal["reattempt", "address", "prepaid", "rto"]]
    reminder_minutes: int = Field(ge=5, le=1440)
    remind_by: Literal["message", "call"] = "call"  # a call inside the company's app
    quiet_start_hour: int = Field(ge=0, le=23)
    quiet_end_hour: int = Field(ge=0, le=23)
    photos: str | None = Field(default=None, max_length=300)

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
            "tone": "friendly",
            "display_name": None,
            "languages": list(LANGUAGES),
            "actions_enabled": list(KINDS),
            "reminder_minutes": engine.settings.reminder_after_minutes,
            "remind_by": "call",
            "quiet_start_hour": 0,
            "quiet_end_hour": 0,
            "photos": None,
        }
    return {
        "tone": row.tone,
        "display_name": row.display_name or None,
        "languages": [x for x in LANGUAGES if x in row.languages] if row.languages else list(LANGUAGES),
        "actions_enabled": [x for x in KINDS if x in row.actions_enabled],
        "reminder_minutes": row.reminder_minutes,
        "remind_by": "call" if row.voice_enabled else "message",
        "quiet_start_hour": row.quiet_start_hour,
        "quiet_end_hour": row.quiet_end_hour,
        "photos": row.photos,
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
    values = brand_values(body, now)
    with engine.sf.begin() as db:
        db.execute(
            insert(BrandSetting)
            .values(brand=brand, tenant_id=None, created_at=now, **values)
            .on_conflict_do_update(
                index_elements=["brand"], index_where=text("tenant_id IS NULL"), set_=values
            )
        )
    log.info("brand settings saved for %s", brand)
    return brands(engine)


def brand_values(body: BrandUpdate, now) -> dict:
    try:
        photos = photo_address(body.photos)
    except ValueError as why:
        raise HTTPException(422, f"Product pictures: {why}") from None
    return {
        "photos": photos,
        "tone": body.tone,
        "display_name": plain_name(body.display_name) or "",
        "languages": body.languages,
        "actions_enabled": body.actions_enabled,
        "reminder_minutes": body.reminder_minutes,
        "voice_enabled": body.remind_by == "call",
        "quiet_start_hour": body.quiet_start_hour,
        "quiet_end_hour": body.quiet_end_hour,
        "updated_at": now,
    }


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
    language: Spoken
    lose_reply: bool = False


@desk.post("/demo")
def demo(body: Scenario, request: Request, engine: Engine = Depends(get_engine)):
    if not engine.settings.offers_test_shipments:
        raise HTTPException(404)
    try:
        # A tenant of its own: its shipments share one phone number, so a STOP
        # in one test would otherwise silence the next.
        with Sandbox(engine.settings.tms_base_url, transport=request.app.state.tms_transport) as sandbox:
            key = sandbox.tenant("Relay demo")
            awb = sandbox.shipment(key, body.reason, body.language)["awb"]
        cid, _ = engine.start_conversation(key, awb, channel="chat", language=body.language)
    except (SandboxError, TmsError, TenantKeyExpired, NoOpenNdr, KeyError, ValueError):
        raise HTTPException(503, detail="The TMS sandbox did not answer. Try again in a moment.") from None
    with engine.sf() as session:
        return {"conversation_id": cid, "case": detail(session, Desk(engine), cid)}


router.include_router(desk)
