"""Evaluator contract (see "Evaluator API" in README.md). Exposed only when
ENABLE_EVAL_ENDPOINTS=true. No extra required fields, no streaming; replies
are returned after any applicable TMS write-back has been processed."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from relay.api.deps import get_engine, require_eval_enabled
from relay.api.schemas import CustomerMessage, StartConversation
from relay.conversation.engine import ConversationNotFound, Engine, NoOpenNdr
from relay.integrations.tms.client import TmsError, TmsNotFound, TmsRejected

router = APIRouter(prefix="/api/eval", tags=["eval"], dependencies=[Depends(require_eval_enabled)])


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
    except TmsError:
        raise HTTPException(status_code=503, detail="TMS unavailable, please retry") from None
    return {"conversation_id": conv_id, "messages": [{"text": t} for t in texts]}


@router.post("/conversations/{conversation_id}/messages")
def eval_message(conversation_id: str, body: CustomerMessage, engine: Engine = Depends(get_engine)) -> dict:
    try:
        texts = engine.handle_customer_message(conversation_id, body.text)
    except ConversationNotFound:
        raise HTTPException(status_code=404, detail="conversation not found") from None
    return {"messages": [{"text": t} for t in texts]}
