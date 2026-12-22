"""FastAPI application factory: the composition root for HTTP.

Routers live in relay.api.routes; each depends only on what the factory puts
on app.state (settings, engine, session factory)."""

from __future__ import annotations

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.orm import sessionmaker

from relay.api.routes import desk, health, maintenance, ops, pages
from relay.api.routes import eval as eval_routes
from relay.bootstrap import build_engine
from relay.core.clock import Clock, SystemClock
from relay.core.config import Settings, load_settings
from relay.core.privacy import configure_logging
from relay.db.session import make_session_factory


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
    # No resident worker on serverless hosts: the open desk also advances due work.
    app.state.piggyback = maintenance.Piggyback() if settings.serverless else None

    @app.exception_handler(RequestValidationError)
    async def _invalid(_: Request, exc: RequestValidationError) -> JSONResponse:
        # Never echo the request body back: it can contain the tenant's TMS key.
        fields = sorted({".".join(str(p) for p in err.get("loc", [])[1:]) for err in exc.errors()})
        return JSONResponse(status_code=422, content={"detail": "invalid request", "fields": fields})

    app.state.public_demo = public_demo
    if public_demo:
        from relay.api.routes.preview import router

        app.include_router(router)
    app.include_router(health.router)
    from relay.api.routes import calling_agent

    app.include_router(calling_agent.router)
    app.include_router(pages.router)
    app.mount("/assets", pages.Assets(directory=pages.WEB), name="assets")
    app.include_router(desk.router)
    app.include_router(eval_routes.router)
    app.include_router(ops.router)
    app.include_router(maintenance.router)
    return app
