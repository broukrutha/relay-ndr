"""The customer's own chat. The private link is the only login (see core/capability)."""

from __future__ import annotations

import hmac
from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from sqlalchemy import func, select

from relay.api.deps import get_engine
from relay.api.schemas import ChatInput, LanguageInput, PresenceInput, Where
from relay.conversation import languages
from relay.conversation.engine import Engine
from relay.conversation.nlu import parse
from relay.core.capability import chat_key
from relay.core.clock import ist_now
from relay.db.models import Conversation, Message
from relay.live import presence
from relay.live.updates import MAX_WAIT_S, answer, follow, note_presence, pack
from relay.ops.chat import chat_view
from relay.ops.where import around

router = APIRouter(prefix="/api/chat/{cid}", tags=["chat"])
MESSAGES_PER_MINUTE = 20


def require_chat(cid: str, authorization: str = Header(default=""), engine: Engine = Depends(get_engine)) -> str:
    if not hmac.compare_digest(authorization.encode(), ("Bearer " + chat_key(engine.vault, cid)).encode()):
        raise HTTPException(403, detail="This chat link is not valid.")
    return cid


def _view(engine: Engine, cid: str) -> dict[str, Any]:
    from relay.api.routes.calling_agent import voice_options

    with engine.sf() as session:
        conv = session.get(Conversation, cid)
        if conv is None:
            raise HTTPException(404)
        return {**chat_view(session, engine, conv), **voice_options(session, engine, conv)}


@router.get("")
def read(cid: str = Depends(require_chat), engine: Engine = Depends(get_engine)) -> dict:
    return _view(engine, cid)


@router.get("/updates")
async def updates(
    request: Request,
    cid: str = Depends(require_chat),
    since: str = Query(default="", max_length=200),
    wait: float = Query(default=0, ge=0, le=MAX_WAIT_S),
    seen: int = Query(default=0, ge=0, le=2**62),
    engine: Engine = Depends(get_engine),
):
    """The chat when it changes. `seen` is sent only while the chat is on screen."""

    return await follow(
        request,
        lambda: {"chat": _view(engine, cid)},
        lambda change: change.conversation_id == cid,
        since=since,
        wait=wait,
        arrive=(lambda: presence.here(engine.sf, engine.clock, cid, "customer", seen)) if seen else None,
    )


@router.post("/where")
def where(body: Where, cid: str = Depends(require_chat), engine: Engine = Depends(get_engine)) -> dict:
    """"Use my current location": the address around the customer's position."""
    return around(engine, cid, body.lat, body.lon, chat=True)


@router.post("")
def send(body: ChatInput, cid: str = Depends(require_chat), engine: Engine = Depends(get_engine)):
    if not body.text.strip():
        raise HTTPException(422, detail="Write a message first.")
    with engine.sf() as session:
        lately = select(func.count()).where(
            Message.conversation_id == cid,
            Message.actor == "customer",
            Message.created_at > engine.clock.now() - timedelta(minutes=1),
        )
        if session.scalar(lately) >= MESSAGES_PER_MINUTE:
            # A contact withdrawal must reach the same durable STOP handler
            # even when the conversation has exhausted its message allowance.
            conv = session.get(Conversation, cid)
            if not conv or conv.opted_out or not parse(body.text, ist_now(engine.clock), conv.language).stop:
                raise HTTPException(429, detail="That is a lot of messages. Wait a minute, then write again.")
    engine.handle_customer_message(
        cid,
        body.text,
        channel="voice" if body.dictated else "chat",
        ref=body.ref,
        wait_s=engine.settings.chat_write_deadline_s,
    )
    return answer(pack({"chat": _view(engine, cid)}))


@router.post("/language")
def choose_language(body: LanguageInput, cid: str = Depends(require_chat), engine: Engine = Depends(get_engine)):
    """The customer picks a language; Relay repeats its question in it."""
    if body.language not in languages.supported():
        raise HTTPException(422, detail="Relay does not speak this language yet.")
    if not engine.choose_language(cid, body.language):
        raise HTTPException(429, detail="That is a lot of changes. Wait a minute, then choose again.")
    return answer(pack({"chat": _view(engine, cid)}))


@router.post("/presence", status_code=204)
async def here(request: Request, body: PresenceInput, cid: str = Depends(require_chat)) -> None:
    await note_presence(request, body, cid, "customer")
