"""Shared FastAPI dependencies. Everything comes from app.state, set once by
the application factory, so routers hold no global state."""

from __future__ import annotations

import hmac

from fastapi import Header, HTTPException, Request
from sqlalchemy.orm import sessionmaker

from relay.conversation.engine import Engine
from relay.core.config import Settings


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_engine(request: Request) -> Engine:
    return request.app.state.engine


def get_session_factory(request: Request) -> sessionmaker:
    return request.app.state.sf


def require_eval_enabled(request: Request) -> None:
    if not get_settings(request).enable_eval_endpoints:
        raise HTTPException(status_code=404)


def require_ops(request: Request, authorization: str = Header(default="")) -> None:
    """Desk access is independent of tenant TMS keys."""
    token = get_settings(request).ops_token
    if not token:
        raise HTTPException(status_code=503, detail="ops access is not configured")
    supplied = authorization[7:] if authorization.lower().startswith("bearer ") else ""
    if not hmac.compare_digest(supplied.encode(), token.encode()):
        raise HTTPException(status_code=401, detail="unauthorised")
