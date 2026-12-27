"""The delivery desk, for the company's operators and for practice desks.

Both use these routes. What a caller may see is decided once, in `Desk`:
operators (OPS_TOKEN) see every real case, a practice visitor only the test
shipments of their own browser, or of the TMS sandbox account whose key they gave.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import and_, case, exists, false, or_, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from relay.api.deps import get_engine, require_ops
from relay.api.schemas import (
    CourierInput,
    CustomerMessage,
    DeskReply,
    DoneRequest,
    PhoneCall,
    PinQuestion,
    PresenceInput,
    PutDown,
    SolveRequest,
    TakeoverRequest,
    Where,
)
from relay.conversation import languages
from relay.conversation.calls import OPEN as OPEN_CALL
from relay.conversation.calls import PERSON, NoCall
from relay.conversation.calls import view as call_view
from relay.conversation.engine import TEST_CHANNELS, ConversationNotFound, Engine
from relay.core import audit
from relay.core.capability import chat_path
from relay.core.tenants import TenantKeyExpired
from relay.db.models import Action, Call, Conversation, Event, Message, Ndr, Presence, Tenant
from relay.db.session import snapshot
from relay.integrations.tms.client import TmsError
from relay.live import presence
from relay.live.pulse import Change
from relay.live.updates import MAX_WAIT_S, follow, note_presence
from relay.ops import background, brief, copilot, feed, interpreter, metrics, outcomes, parcel, proof, resolve
from relay.ops.promises import contains_offer
from relay.ops.timeline import conversation_summary, conversation_view
from relay.ops.where import around
from relay.writeback.runner import MOVED


@dataclass(frozen=True)
class Desk:
    """Whose cases a request may touch."""

    engine: Engine
    practice: bool = False
    tenant_id: str | None = None  # the practice tenant, once it has a shipment
    tag: str = ""
    connected: bool = False  # opened with a TMS sandbox key

    @property
    def scope(self):
        if not self.practice:
            return Conversation.channel != "demo"
        if not self.tenant_id:
            return false()
        return and_(Conversation.tenant_id == self.tenant_id, Conversation.channel.in_(TEST_CHANNELS))

    @property
    def deliveries(self):
        """The failed deliveries of this desk, with or without a chat."""
        if not self.practice:
            return Ndr.tenant_id.in_(select(Tenant.id).where(Tenant.practice_tag.is_(None)))
        return Ndr.tenant_id == self.tenant_id if self.tenant_id else false()

    def concerns(self, change: Change) -> bool:
        if not self.practice:
            return change.channel != "demo"
        return change.tenant_id == self.tenant_id and change.channel in TEST_CHANNELS

    def find(self, session: Session, cid: str, *, lock: bool = False) -> Conversation:
        query = select(Conversation).where(Conversation.id == cid, self.scope)
        conv = session.scalars(query.with_for_update() if lock else query).first()
        if conv is None:
            raise HTTPException(status_code=404, detail="This case does not exist.")
        return conv


class QueueFilter:
    """The desk's filters. `view` is a tab, `q` any part of an AWB or brand name."""

    def __init__(
        self,
        view: str | None = None,
        q: str | None = Query(default=None, max_length=100),
        state: str | None = None,
        awb: str | None = None,
        limit: int = 100,
        offset: int = 0,
        brand: str | None = None,
        language: str | None = None,
        reason: str | None = None,
    ) -> None:
        self.view = view if view in ("needs", "active", "done") else None
        self.limit, self.offset = min(max(limit, 1), 500), min(max(0, offset), 1_000_000)
        self.where = [
            column == value
            for column, value in (
                (Conversation.state, state),
                (Ndr.awb, awb),
                (Ndr.brand, brand),
                (Conversation.language, language),
                (Ndr.reason_code, reason),
            )
            if value
        ]
        if q and q.strip():
            words = q.strip().replace("\x00", "")
            self.where.append(or_(Ndr.awb.icontains(words, autoescape=True), Ndr.brand.icontains(words, autoescape=True)))


def queue(session: Session, wanted: QueueFilter, scope) -> dict[str, Any]:
    where = [scope, *wanted.where]
    tab = resolve.view_of()
    query = select(Conversation, Ndr, tab).join(Ndr, Conversation.ndr_pk == Ndr.id).where(*where)
    if wanted.view:
        query = query.where(tab == wanted.view)
    # Work first: people who need someone, the longest wait on top; then the newest.
    waiting = case((resolve.needs_person(), Conversation.updated_at))
    rows = session.execute(
        query.order_by(waiting.asc().nulls_last(), Conversation.updated_at.desc(), Conversation.id)
        .offset(wanted.offset)
        .limit(wanted.limit)
    ).all()
    # One query each for the page's changes and last messages, never whole transcripts.
    by_ndr: dict[UUID, list[Action]] = {ndr.id: [] for _, ndr, _ in rows}
    for action in session.scalars(
        select(Action).where(Action.ndr_pk.in_(list(by_ndr))).order_by(Action.created_at, Action.id)
    ):
        by_ndr[action.ndr_pk].append(action)
    last = {
        cid: {"actor": actor, "text": (english or said)[:120], "unread": actor == "customer" and mid > (read or 0)}
        for cid, mid, actor, said, english, read in session.execute(
            select(Message.conversation_id, Message.id, Message.actor, Message.text, Message.english, Presence.desk_seen)
            .outerjoin(Presence, Presence.conversation_id == Message.conversation_id)
            .where(Message.conversation_id.in_([conv.id for conv, _, _ in rows]))
            .ext(distinct_on(Message.conversation_id))
            .order_by(Message.conversation_id, Message.id.desc())
        )
    }
    calls = {
        cid: {"call": status, "call_by": by}
        for cid, status, by in session.execute(
            select(Call.conversation_id, Call.status, Call.by).where(Call.conversation_id.in_(list(last)), Call.status.in_(OPEN_CALL))
        )
    }
    items = [
        {**conversation_summary(conv, ndr, by_ndr[ndr.id]), "view": view, "last": last.get(conv.id), **calls.get(conv.id, {})}
        for conv, ndr, view in rows
    ]
    return {"items": items, "counts": resolve.counts(session, *where)}


def numbers(session: Session, desk: Desk) -> dict[str, Any]:
    settings = desk.engine.settings
    mode = settings.tms_mode
    if desk.practice and mode == "custom":
        mode = "sandbox"
    totals = metrics.totals(session, desk.scope)
    waiting = metrics.not_contacted(session, desk.deliveries)
    return {
        **totals,
        "failed_deliveries": totals["total"] + waiting,
        "not_contacted": waiting,
        "outreach": metrics.outreach(session, desk.scope, desk.engine.clock.now(), desk.deliveries),
        "overdue": background.overdue(session, desk.engine.clock.now(), desk.scope),
        "simulator": mode == "simulator",
        "tms_mode": mode,
        "test_tms": desk.practice and bool(session.scalar(select(or_(
            exists().where(Ndr.tenant_id == desk.tenant_id, Ndr.source == "test"),
            exists().where(Event.tenant_id == desk.tenant_id, Event.kind == MOVED),
        )))),
        "demo": desk.practice or settings.offers_test_shipments,
        "feed": feed.view(session, desk.tenant_id) if desk.practice and desk.tenant_id else None,
    }


def detail(session: Session, desk: Desk, cid: str) -> dict[str, Any]:
    conv = desk.find(session, cid)
    clock = desk.engine.clock
    ndr = session.get(Ndr, conv.ndr_pk)
    brand = desk.engine.brand_policy(session, conv.tenant_id, ndr.brand)
    calls = desk.engine.calls.of(session, conv.id)
    now = next((call for call in calls if call.status in OPEN_CALL), None)
    return {
        **conversation_view(session, conv, clock, scope=desk.scope),
        "call": now and now.status,
        "call_by": now and now.by,
        "brief": brief.of(session, desk.engine, conv, calls),
        "calls": [call_view(call) for call in calls],
        "translates": bool(desk.engine.settings.language_models) and conv.language not in languages.READ_AS_IS,
        "can_call": desk.engine.calls.why_not(session, conv, ndr, "desk") is None,
        "can_phone": desk.engine.calls.why_not(session, conv, ndr, PERSON) is None,
        "asks_for_call": desk.engine.calls.still_asked(session, conv.id),
        "customer": presence.view(session, clock, conv.id, "customer"),
        "items": parcel.items(ndr, brand.photos if brand else None, demo=conv.channel == "demo"),
        "courier": parcel.courier(desk.engine.vault, ndr),
        "switched_off": resolve.switched_off(brand),
    }


def _press(button: Callable):
    try:
        return button()
    except ConversationNotFound:
        raise HTTPException(status_code=404) from None
    except resolve.Invalid as why:
        raise HTTPException(status_code=422, detail=str(why)) from None
    except (resolve.Refused, NoCall) as why:
        raise HTTPException(status_code=409, detail=str(why)) from None


def desk_routes(prefix: str, access: Callable[..., Desk]) -> APIRouter:
    """Every desk route, answering only for the cases `access` allows."""
    router = APIRouter(prefix=prefix, tags=["desk"])

    def owned(cid: str, desk: Desk = Depends(access)) -> Desk:
        with desk.engine.sf() as session:
            desk.find(session, cid)
        return desk

    def with_case(desk: Desk, cid: str, **result: Any) -> dict[str, Any]:
        """The case as it is now, so the page does not have to ask again."""
        with desk.engine.sf() as session:
            return {"ok": True, **result, "case": detail(session, desk, cid)}

    @router.post("/copilot")
    def ask(body: copilot.Question, desk: Desk = Depends(access)):
        return copilot.answer(desk, body)

    @router.get("/updates")
    async def updates(
        request: Request,
        since: str = Query(default="", max_length=200),
        wait: float = Query(default=0, ge=0, le=MAX_WAIT_S),
        opened: str = Query(default="", max_length=60, alias="case"),
        seen: int = Query(default=0, ge=0, le=2**62),
        wanted: QueueFilter = Depends(),
        desk: Desk = Depends(access),
    ):
        """The queue, the numbers and the open case: whichever of them changed.
        `seen` is sent only while the open case is on screen."""
        engine = desk.engine

        def on_this_desk(session: Session) -> bool:
            return session.scalar(select(Conversation.id).where(Conversation.id == opened, desk.scope)) is not None

        def arrive() -> None:
            with engine.sf() as session:
                known = on_this_desk(session)
            if known:
                presence.here(engine.sf, engine.clock, opened, "desk", seen)

        def build() -> dict[str, Any]:
            with snapshot(engine.sf) as session:
                parts = {"queue": queue(session, wanted, desk.scope), "metrics": numbers(session, desk)}
                if opened:  # null when it is not on this desk
                    parts["case"] = detail(session, desk, opened) if on_this_desk(session) else None
                return parts

        return await follow(
            request, build, desk.concerns, since=since, wait=wait, arrive=arrive if opened and seen else None
        )

    @router.get("/metrics")
    def read_metrics(desk: Desk = Depends(access)) -> dict:
        with desk.engine.sf() as session:
            return numbers(session, desk)

    @router.get("/conversations")
    def read_queue(wanted: QueueFilter = Depends(), desk: Desk = Depends(access)) -> dict:
        with desk.engine.sf() as session:
            return queue(session, wanted, desk.scope)

    @router.get("/conversations/{cid}")
    def read_case(cid: str, desk: Desk = Depends(access)) -> dict:
        with desk.engine.sf() as session:
            return detail(session, desk, cid)

    @router.get("/conversations/{cid}/link")
    def link(cid: str, desk: Desk = Depends(access)) -> dict:
        with desk.engine.sf() as session:
            if desk.find(session, cid).opted_out:
                raise HTTPException(status_code=404, detail="The customer opted out, so the chat is closed.")
        return {"link": chat_path(desk.engine.vault, cid)}

    @router.post("/conversations/{cid}/takeover")
    def takeover(cid: str, body: TakeoverRequest, desk: Desk = Depends(owned)) -> dict:
        _press(lambda: desk.engine.set_takeover(cid, body.agent, True))
        return with_case(desk, cid)

    @router.post("/conversations/{cid}/release")
    def release(cid: str, body: TakeoverRequest, desk: Desk = Depends(owned)) -> dict:
        _press(lambda: desk.engine.set_takeover(cid, body.agent, False))
        return with_case(desk, cid)

    @router.post("/conversations/{cid}/english")
    def english(cid: str, desk: Desk = Depends(owned)) -> dict:
        """The customer's messages in English, asked for while the case is on screen."""
        interpreter.put_into_english(desk, cid)
        return with_case(desk, cid)

    @router.post("/conversations/{cid}/call")
    def call(cid: str, body: TakeoverRequest, desk: Desk = Depends(owned)) -> dict:
        """Relay rings the customer inside the company's app."""
        _press(lambda: desk.engine.calls.ring(cid, body.agent))
        return with_case(desk, cid)

    @router.get("/conversations/{cid}/phone")
    def line(cid: str, desk: Desk = Depends(owned)) -> dict:
        """What the operator's own call needs: before it, and once the customer has answered."""
        with desk.engine.sf() as session:
            call = next((call for call in reversed(desk.engine.calls.of(session, cid)) if call.by == PERSON), None)
            return {
                "ice": desk.engine.settings.ice_servers,
                "answer": desk.engine.calls.answer_from(session, cid),
                "call": call and call_view(call),
            }

    @router.post("/conversations/{cid}/phone")
    def phone(cid: str, body: PhoneCall, desk: Desk = Depends(owned)) -> dict:
        """The operator calls the customer themselves, inside the company's app."""
        _press(lambda: desk.engine.calls.ring_for(cid, body.agent, body.offer))
        return with_case(desk, cid)

    @router.post("/conversations/{cid}/phone/end")
    def put_down(cid: str, body: PutDown, desk: Desk = Depends(owned)) -> dict:
        _press(lambda: desk.engine.calls.put_down(cid, lost=body.lost))
        return with_case(desk, cid)

    @router.post("/conversations/{cid}/resolve")
    def solve(cid: str, body: SolveRequest, desk: Desk = Depends(owned)) -> dict:
        action = _press(
            lambda: resolve.solve(
                desk.engine,
                cid,
                body.action,
                agent=body.agent,
                day=body.date,
                slot=body.slot,
                address=body.address.model_dump() if body.address else None,
                exception=body.exception,
            )
        )
        return with_case(desk, cid, status=action.status)

    @router.post("/conversations/{cid}/pincode")
    def pincode(cid: str, body: PinQuestion, desk: Desk = Depends(owned)) -> dict:
        """Does the courier serve this PIN code? Asked while the operator types."""
        return {"delivers": _press(lambda: resolve.delivers_to(desk.engine, cid, body.pincode))}

    @router.post("/conversations/{cid}/where")
    def where(cid: str, body: Where, desk: Desk = Depends(owned)) -> dict:
        """The address around a location the customer shared in the chat."""
        return around(desk.engine, cid, body.lat, body.lon)

    @router.post("/conversations/{cid}/recheck")
    def recheck(cid: str, body: TakeoverRequest, desk: Desk = Depends(owned)) -> dict:
        action = _press(lambda: resolve.recheck(desk.engine, cid, agent=body.agent))
        return with_case(desk, cid, status=action.status)

    @router.post("/conversations/{cid}/done")
    def done(cid: str, body: DoneRequest, desk: Desk = Depends(owned)) -> dict:
        _press(lambda: resolve.finish(desk.engine, cid, agent=body.agent, checked=body.checked))
        return with_case(desk, cid)

    @router.post("/conversations/{cid}/courier")
    def name_courier(cid: str, body: CourierInput, desk: Desk = Depends(owned)) -> dict:
        told = _press(lambda: resolve.name_courier(desk.engine, cid, agent=body.agent, name=body.name, phone=body.phone))
        return with_case(desk, cid, told=told)

    @router.post("/conversations/{cid}/translate")
    def translate(cid: str, body: CustomerMessage, desk: Desk = Depends(owned)) -> dict:
        """An operator's English in the customer's language, to look at before it is sent."""
        try:
            return interpreter.for_the_customer(desk, cid, body.text)
        except interpreter.NotTranslated as why:
            raise HTTPException(status_code=409, detail=str(why)) from None

    @router.post("/conversations/{cid}/reply")
    def reply(cid: str, body: DeskReply, desk: Desk = Depends(owned)) -> dict:
        if contains_offer(body.text) or (body.english and contains_offer(body.english)):
            raise HTTPException(status_code=422, detail="Remove financial offers from the reply.")
        if not body.text.strip():
            raise HTTPException(status_code=422, detail="Write a message first.")
        engine = desk.engine
        try:
            with engine.sf.begin() as session:
                conv = desk.find(session, cid, lock=True)
                if conv.opted_out or not (conv.human_takeover or body.take_over):
                    raise HTTPException(status_code=409, detail="Take over an active conversation before replying.")
                if not conv.human_takeover:
                    engine.take_over(session, conv, body.agent)
                # Insert under the same lock. A duplicate client ref rolls back
                # this takeover as well, even if the team already handed back.
                now = engine.clock.now()
                message = Message(
                    conversation_id=cid,
                    actor="agent",
                    text=body.text,
                    english=body.english,
                    language=conv.language,
                    channel=conv.channel,
                    created_at=now,
                    client_ref=body.ref,
                )
                session.add(message)
                presence.sent(session, cid, "desk")
                engine.alerts.message_sent(session, conv, message)
                conv.updated_at = now
                audit.record(session, engine.clock, kind="agent.replied", actor="agent", agent=body.agent, **engine._ctx(conv))
        except IntegrityError:
            pass  # the same reply sent again after a lost answer: the first one is stored
        return with_case(desk, cid)

    @router.post("/conversations/{cid}/presence", status_code=204)
    async def here(request: Request, cid: str, body: PresenceInput, desk: Desk = Depends(owned)) -> None:
        await note_presence(request, body, cid, "desk")

    @router.get("/conversations/{cid}/proof/{action_id}")
    def how_it_was_booked(cid: str, action_id: UUID, desk: Desk = Depends(access)) -> dict:
        """What was said, agreed and sent, and what the TMS has now."""
        with desk.engine.sf() as session:
            conv = desk.find(session, cid)
            session.expunge(conv)
        shown = proof.of(desk.engine, conv, action_id)
        if shown is None:
            raise HTTPException(404, detail="This case has no such booking.")
        return shown

    @router.post("/conversations/{cid}/refresh")
    def refresh(cid: str, desk: Desk = Depends(owned)) -> dict:
        """Read the shipment from the TMS. Bookings never count as deliveries."""
        engine = desk.engine
        with engine.sf() as session:
            conv = desk.find(session, cid)
            awb = session.get(Ndr, conv.ndr_pk).awb
            tenant = session.get(Tenant, conv.tenant_id)
            session.expunge(tenant)
        try:
            with engine.tms_for_tenant(tenant) as client:
                record = client.shipment_now(awb)
        except (TmsError, ValueError, TenantKeyExpired, httpx.HTTPError):
            raise HTTPException(503, detail="The TMS did not answer. Try again.") from None
        if record.get("awb") != awb:
            raise HTTPException(502, detail="The TMS answered for another shipment.")
        with engine.sf.begin() as session:
            status = outcomes.keep(session, engine, conv, conv.ndr_pk, record)
        return with_case(desk, cid, status=status)

    return router


def company(engine: Engine = Depends(get_engine), _: None = Depends(require_ops)) -> Desk:
    return Desk(engine)


router = desk_routes("/api/ops", company)
