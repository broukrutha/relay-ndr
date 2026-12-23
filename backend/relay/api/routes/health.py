"""Health check for load balancers, uptime pingers and the deployment runbook.

Reports configuration *modes* only: never URLs, keys, hosts or tenant data."""

from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from relay.api.deps import get_engine, get_session_factory, get_settings
from relay.conversation.engine import Engine, model_rests
from relay.core.config import Settings
from relay.db.models import Event

router = APIRouter(tags=["health"])


def _model(session: Session, now: datetime) -> dict[str, object]:
    """Whether the language model answers. Counts only."""
    recent = select(func.count()).select_from(Event).where(Event.created_at > now - timedelta(hours=24))
    read = recent.where(Event.kind == "model.read", Event.detail["problem"].as_string().is_(None))
    return {
        "asked": session.scalar(recent.where(Event.kind == "model.asked")),
        "answered": session.scalar(read),
        "resting": model_rests(session, now),
    }


@router.get("/healthz")
def healthz(
    settings: Settings = Depends(get_settings),
    sf: sessionmaker = Depends(get_session_factory),
    engine: Engine = Depends(get_engine),
):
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
            if settings.model_mode == "sarvam":
                body["model_24h"] = _model(session, engine.clock.now())
    except SQLAlchemyError as exc:
        body.update(status="degraded", database=type(exc).__name__)
        return JSONResponse(status_code=503, content=body)
    return body
