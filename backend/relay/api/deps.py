"""Shared FastAPI dependencies. Everything comes from app.state, set once by
the application factory, so routers hold no global state."""

from __future__ import annotations

import hmac
import time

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


DESK_COOKIE = "relay_desk"
DESK_SESSION_S = 12 * 3600


def desk_session(request: Request, expires: int) -> str:
    """A signed-in desk, without the token in it. A new OPS_TOKEN or
    RELAY_SECRET_KEY ends every session."""
    token = get_settings(request).ops_token
    return f"{expires}.{get_engine(request).vault.fingerprint(f'desk-session:{expires}:{token}')}"


def _signed_in(request: Request) -> bool:
    cookie = request.cookies.get(DESK_COOKIE, "")
    expires = cookie.partition(".")[0]
    if not (expires.isascii() and expires.isdigit() and time.time() < int(expires[:12]) <= time.time() + DESK_SESSION_S):
        return False
    if not hmac.compare_digest(cookie.encode(), desk_session(request, int(expires)).encode()):
        return False
    # The cookie is SameSite=Strict; browsers also say where a request comes from.
    return request.method == "GET" or request.headers.get("sec-fetch-site", "same-origin") == "same-origin"


def _supplied(authorization: str) -> str:
    return authorization[7:] if authorization.lower().startswith("bearer ") else ""


def require_app(request: Request, authorization: str = Header(default="")) -> None:
    """The company's own app server. It has signed the customer in and says whose
    order it asks about, so this key must never reach a browser or a phone."""
    key = get_settings(request).app_key
    if not key:
        raise HTTPException(status_code=503, detail="App access is not set up on this server.")
    if not hmac.compare_digest(_supplied(authorization).encode(), key.encode()):
        raise HTTPException(status_code=401)


def require_ops(request: Request, authorization: str = Header(default="")) -> None:
    """Desk access, by OPS_TOKEN or by the session cookie the desk page got for it.
    Independent of tenant TMS keys."""
    token = get_settings(request).ops_token
    if not token:
        raise HTTPException(status_code=503, detail="Desk access is not set up on this server.")
    supplied = _supplied(authorization)
    if hmac.compare_digest(supplied.encode(), token.encode()):
        return
    if supplied or not _signed_in(request):
        raise HTTPException(status_code=401, detail="Sign in with the operations token.")
