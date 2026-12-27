"""FastAPI application factory: the composition root for HTTP.

Routers live in relay.api.routes; each depends only on what the factory puts
on app.state (settings, engine, session factory)."""

from __future__ import annotations

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.orm import sessionmaker

from relay.api.routes import (
    alerts,
    calling_agent,
    calls,
    chat,
    desk,
    health,
    maintenance,
    ops,
    orders,
    pages,
    preview,
)
from relay.api.routes import eval as eval_routes
from relay.bootstrap import build_engine
from relay.core.clock import Clock, SystemClock
from relay.core.config import Settings, load_settings
from relay.core.privacy import configure_logging
from relay.db.session import make_session_factory
from relay.live.caretaker import Caretaker
from relay.live.pulse import Pulse
from relay.ops import wakeups


class NudgeOnWrite:
    """After a change made here, open pages on this process look at once."""

    def __init__(self, app, state):
        self.app, self.state = app, state

    async def __call__(self, scope, receive, send):
        status = None

        async def observe(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, observe)
        finally:
            if scope["type"] == "http" and scope["method"] not in ("GET", "HEAD"):
                self.state.pulse.nudge()
                if self.state.caretaker:
                    self.state.caretaker.nudge()
        if scope["type"] != "http" or not self.state.caretaker or not wakeups.enabled():
            return
        mutation = scope["method"] in ("POST", "PUT", "PATCH", "DELETE") or scope["path"] == "/api/cron/tick"
        deferred = status == 503 and scope["path"].startswith("/api/eval/conversations/")
        if mutation and (deferred or status is not None and 200 <= status < 300):
            await wakeups.after_request(self.state.engine, scope)


def create_app(
    settings: Settings | None = None,
    *,
    session_factory: sessionmaker | None = None,
    clock: Clock | None = None,
    public_demo: bool = False,
    tms_transport: httpx.BaseTransport | None = None,
) -> FastAPI:
    settings = settings or load_settings()
    configure_logging()
    sf = session_factory or make_session_factory(settings.database_url, serverless=settings.serverless)

    app = FastAPI(title="RELAY", version="0.2.0", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings = settings
    app.state.sf = sf
    app.state.engine = build_engine(settings, sf, clock or SystemClock(), transport=tms_transport)
    app.state.tms_transport = tms_transport  # tests inject the fake TMS; None means real HTTP
    app.state.pulse = Pulse(sf)
    # No resident worker on serverless hosts: open pages also advance due work.
    app.state.caretaker = Caretaker(app.state.engine) if settings.serverless else None
    app.add_middleware(NudgeOnWrite, state=app.state)

    @app.exception_handler(RequestValidationError)
    async def _invalid(_: Request, exc: RequestValidationError) -> JSONResponse:
        # Never echo the request body back: it can contain the tenant's TMS key.
        fields = sorted({".".join(str(p) for p in err.get("loc", [])[1:]) for err in exc.errors()})
        return JSONResponse(status_code=422, content={"detail": "invalid request", "fields": fields})

    app.state.public_demo = public_demo
    if public_demo:
        app.include_router(preview.router)
        app.include_router(alerts.practice)
    for routes in (health, calling_agent, pages, chat, calls, orders, desk, ops, alerts, eval_routes, maintenance):
        app.include_router(routes.router)
    app.mount("/assets", pages.Assets(directory=pages.WEB), name="assets")
    return app


def create_demo() -> FastAPI:
    """RELAY on your own computer (docker compose, `make api`): the app and the
    desk open without a sign-in, each browser with its own test shipments."""
    return create_app(public_demo=True)
