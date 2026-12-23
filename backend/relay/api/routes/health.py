"""Health check for load balancers, uptime pingers and the deployment runbook.

Reports configuration *modes* only: never URLs, keys, hosts or tenant data."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker

from relay.api.deps import get_session_factory, get_settings
from relay.core.config import Settings

router = APIRouter(tags=["health"])


@router.get("/healthz")
def healthz(settings: Settings = Depends(get_settings), sf: sessionmaker = Depends(get_session_factory)):
    body: dict[str, object] = {
        "status": "ok",
        "model_mode": settings.model_mode,
        "tms_mode": settings.tms_mode,
        "eval_endpoints": settings.enable_eval_endpoints,
        "stop_acknowledgement": settings.stop_acknowledgement,
        "serverless": settings.serverless,
        "email": bool(settings.smtp_user and settings.smtp_password),
    }
    try:
        with sf() as session:
            body["database"] = "ok"
            body["schema_revision"] = session.execute(text("SELECT version_num FROM alembic_version")).scalar()
    except SQLAlchemyError as exc:
        body.update(status="degraded", database=type(exc).__name__)
        return JSONResponse(status_code=503, content=body)
    return body
