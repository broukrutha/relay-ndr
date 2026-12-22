"""Desk (operations) API. Authenticated with OPS_TOKEN, never a tenant key."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from relay.api.deps import get_engine, get_session_factory, require_ops
from relay.api.schemas import TakeoverRequest
from relay.conversation.engine import ConversationNotFound, Engine
from relay.db.models import Action, Conversation, Ndr
from relay.ops.timeline import conversation_summary, conversation_view

router = APIRouter(prefix="/api/ops", tags=["ops"], dependencies=[Depends(require_ops)])


@router.get("/conversations")
def ops_list(
    state: str | None = None,
    awb: str | None = None,
    limit: int = 100,
    offset: int = 0,
    brand: str | None = None,
    language: str | None = None,
    reason: str | None = None,
    sf: sessionmaker = Depends(get_session_factory),
) -> dict:
    return queue(sf, state, awb, limit, offset, brand, language, reason)


def queue(sf, state, awb, limit, offset, brand, language, reason, *, tenant_id=None):
    with sf() as session:
        query = select(Conversation, Ndr).join(Ndr, Conversation.ndr_pk == Ndr.id)
        query = query.where(Conversation.tenant_id == tenant_id if tenant_id else Conversation.channel != "demo")
        if state:
            query = query.where(Conversation.state == state)
        if brand:
            query = query.where(Ndr.brand == brand)
        if language:
            query = query.where(Conversation.language == language)
        if reason:
            query = query.where(Ndr.reason_code == reason)
        if awb:
            query = query.where(Ndr.awb == awb)
        rows = session.execute(
            query.order_by(Conversation.updated_at.desc(), Conversation.id)
            .offset(max(0, offset))
            .limit(min(max(limit, 1), 500))
        ).all()
        if not rows:
            return {"items": []}
        # Fetch actions once for the page. Never load transcripts for the queue.
        by_ndr: dict[UUID, list[Action]] = {ndr.id: [] for _, ndr in rows}
        for action in session.scalars(
            select(Action).where(Action.ndr_pk.in_(list(by_ndr))).order_by(Action.created_at, Action.id)
        ):
            by_ndr[action.ndr_pk].append(action)
        return {"items": [conversation_summary(conv, ndr, by_ndr[ndr.id]) for conv, ndr in rows]}


@router.get("/conversations/{conversation_id}")
def ops_detail(conversation_id: str, sf: sessionmaker = Depends(get_session_factory)) -> dict:
    with sf() as session:
        conv = session.get(Conversation, conversation_id)
        if conv is None:
            raise HTTPException(status_code=404)
        return conversation_view(session, conv)


@router.post("/conversations/{conversation_id}/takeover")
def ops_takeover(conversation_id: str, body: TakeoverRequest, engine: Engine = Depends(get_engine)) -> dict:
    try:
        engine.set_takeover(conversation_id, body.agent, True)
    except ConversationNotFound:
        raise HTTPException(status_code=404) from None
    return {"ok": True}


@router.post("/conversations/{conversation_id}/release")
def ops_release(conversation_id: str, body: TakeoverRequest, engine: Engine = Depends(get_engine)) -> dict:
    try:
        engine.set_takeover(conversation_id, body.agent, False)
    except ConversationNotFound:
        raise HTTPException(status_code=404) from None
    return {"ok": True}
