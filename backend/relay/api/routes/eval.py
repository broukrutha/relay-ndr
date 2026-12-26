"""Evaluator contract (see "Evaluator API" in README.md). Exposed only when
ENABLE_EVAL_ENDPOINTS=true. No extra required fields, no streaming; replies
are returned after any applicable TMS write-back has been processed."""

from __future__ import annotations

import math

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select

from relay.api.deps import get_engine, require_eval_enabled
from relay.api.schemas import CustomerMessage, StartConversation
from relay.conversation.engine import ConversationNotFound, Engine, NoOpenNdr
from relay.db.models import Action, Conversation
from relay.integrations.tms.client import TmsError, TmsNotFound, TmsRateLimited, TmsRejected

router = APIRouter(prefix="/api/eval", tags=["eval"], dependencies=[Depends(require_eval_enabled)])


def _retry(seconds: float) -> HTTPException:
    return HTTPException(503, "TMS temporarily unavailable", headers={"Retry-After": str(max(1, math.ceil(seconds)))})


@router.post("/conversations")
def eval_start(body: StartConversation, engine: Engine = Depends(get_engine)) -> dict:
    try:
        conv_id, texts = engine.start_conversation(body.tms_api_key, body.awb.strip())
    except NoOpenNdr:
        raise HTTPException(status_code=404, detail="no open NDR for this AWB") from None
    except TmsNotFound:
        raise HTTPException(status_code=404, detail="AWB not found in TMS") from None
    except TmsRejected as exc:
        status = 401 if exc.status_code in (401, 403) else 502
        raise HTTPException(status_code=status, detail="TMS rejected the request") from None
    except TmsRateLimited as exc:
        raise _retry(exc.retry_after) from None
    except TmsError:
        raise HTTPException(status_code=503, detail="TMS unavailable, please retry") from None
    return {"conversation_id": conv_id, "messages": [{"text": t} for t in texts]}


@router.post("/conversations/{conversation_id}/messages")
def eval_message(conversation_id: str, body: CustomerMessage, engine: Engine = Depends(get_engine)) -> dict:
    try:
        texts = engine.handle_customer_message(conversation_id, body.text)
    except ConversationNotFound:
        raise HTTPException(status_code=404, detail="conversation not found") from None
    # A chat may display a pending notice. A successful evaluator response
    # means there is no outstanding dispatch for the caller to wait for.
    with engine.sf() as db:
        due = db.execute(
            select(Action.next_attempt_at, Action.lease_expires_at)
            .join(Conversation, Conversation.id == Action.conversation_id)
            .where(
                Action.conversation_id == conversation_id, Action.escalated.is_(False),
                Action.status.in_(("pending", "in_flight", "uncertain")),
                Conversation.opted_out.is_(False) | (Action.kind == "opt_out"),
            )
            .limit(1)
        ).first()
    if due:
        now = engine.clock.now()
        raise _retry((max(t or now for t in due) - now).total_seconds())
    return {"messages": [{"text": t} for t in texts]}
