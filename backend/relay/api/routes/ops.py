"""Desk (operations) API. Authenticated with OPS_TOKEN, never a tenant key."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from relay.api.deps import get_engine, get_session_factory, require_ops
from relay.api.schemas import TakeoverRequest
from relay.conversation.engine import ConversationNotFound, Engine
from relay.db.models import Conversation
from relay.ops.timeline import conversation_view

router = APIRouter(prefix="/api/ops", tags=["ops"], dependencies=[Depends(require_ops)])


@router.get("/conversations")
def ops_list(state: str | None = None, awb: str | None = None, limit: int = 100,
             sf: sessionmaker = Depends(get_session_factory)) -> dict:
    with sf() as session:
        query = select(Conversation).order_by(Conversation.updated_at.desc()).limit(min(max(limit, 1), 500))
        if state:
            query = query.where(Conversation.state == state)
        rows = session.scalars(query).all()
        items = [conversation_view(session, c, with_events=False) for c in rows]
    if awb:
        items = [i for i in items if i["shipment"]["awb"] == awb]
    for item in items:
        item.pop("messages", None)
    return {"items": items}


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
