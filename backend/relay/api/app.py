"""FastAPI application factory."""

from __future__ import annotations

import hmac
import logging

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from relay.clock import Clock, SystemClock
from relay.config import Settings, load_settings
from relay.db import make_session_factory
from relay.dialogue.engine import ConversationNotFound, Engine, NoOpenNdr
from relay.models import Conversation
from relay.privacy import configure_logging
from relay.services import build_engine
from relay.timeline import conversation_view
from relay.tms.client import TmsError, TmsNotFound, TmsRejected

log = logging.getLogger("relay.api")


class StartConversation(BaseModel):
    model_config = ConfigDict(extra="ignore")
    awb: str = Field(min_length=1, max_length=80)
    tms_api_key: str = Field(min_length=1, max_length=512, repr=False)


class CustomerMessage(BaseModel):
    model_config = ConfigDict(extra="ignore")
    text: str = Field(max_length=4000)


class TakeoverRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    agent: str = Field(default="desk", max_length=80)


def create_app(
    settings: Settings | None = None,
    *,
    session_factory: sessionmaker | None = None,
    clock: Clock | None = None,
    tms_transport: httpx.BaseTransport | None = None,
) -> FastAPI:
    settings = settings or load_settings()
    configure_logging()
    sf = session_factory or make_session_factory(settings.database_url)
    engine: Engine = build_engine(settings, sf, clock or SystemClock(), transport=tms_transport)

    app = FastAPI(title="RELAY", version="0.1.0", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.engine = engine
    app.state.sf = sf

    @app.exception_handler(RequestValidationError)
    async def _invalid(_: Request, exc: RequestValidationError) -> JSONResponse:
        # Never echo the request body back: it can contain the tenant's TMS key.
        fields = sorted({".".join(str(p) for p in err.get("loc", [])[1:]) for err in exc.errors()})
        return JSONResponse(status_code=422, content={"detail": "invalid request", "fields": fields})

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok", "model_mode": settings.model_mode}

    # -- evaluator contract ----------------------------------------------
    def eval_enabled() -> None:
        if not settings.enable_eval_endpoints:
            raise HTTPException(status_code=404)

    @app.post("/api/eval/conversations", dependencies=[Depends(eval_enabled)])
    def eval_start(body: StartConversation) -> dict:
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

    @app.post("/api/eval/conversations/{conversation_id}/messages", dependencies=[Depends(eval_enabled)])
    def eval_message(conversation_id: str, body: CustomerMessage) -> dict:
        try:
            texts = engine.handle_customer_message(conversation_id, body.text)
        except ConversationNotFound:
            raise HTTPException(status_code=404, detail="conversation not found") from None
        return {"messages": [{"text": t} for t in texts]}

    # -- desk (ops) --------------------------------------------------------
    def ops_auth(authorization: str = Header(default="")) -> None:
        if not settings.ops_token:
            raise HTTPException(status_code=503, detail="ops access is not configured")
        supplied = authorization[7:] if authorization.lower().startswith("bearer ") else ""
        if not hmac.compare_digest(supplied.encode(), settings.ops_token.encode()):
            raise HTTPException(status_code=401, detail="unauthorised")

    @app.get("/api/ops/conversations", dependencies=[Depends(ops_auth)])
    def ops_list(state: str | None = None, awb: str | None = None, limit: int = 100) -> dict:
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

    @app.get("/api/ops/conversations/{conversation_id}", dependencies=[Depends(ops_auth)])
    def ops_detail(conversation_id: str) -> dict:
        with sf() as session:
            conv = session.get(Conversation, conversation_id)
            if conv is None:
                raise HTTPException(status_code=404)
            return conversation_view(session, conv)

    @app.post("/api/ops/conversations/{conversation_id}/takeover", dependencies=[Depends(ops_auth)])
    def ops_takeover(conversation_id: str, body: TakeoverRequest) -> dict:
        try:
            engine.set_takeover(conversation_id, body.agent, True)
        except ConversationNotFound:
            raise HTTPException(status_code=404) from None
        return {"ok": True}

    @app.post("/api/ops/conversations/{conversation_id}/release", dependencies=[Depends(ops_auth)])
    def ops_release(conversation_id: str, body: TakeoverRequest) -> dict:
        try:
            engine.set_takeover(conversation_id, body.agent, False)
        except ConversationNotFound:
            raise HTTPException(status_code=404) from None
        return {"ok": True}

    return app
