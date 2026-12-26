"""Health check for load balancers, uptime pingers and the deployment runbook.

Reports configuration *modes* only: never URLs, keys, hosts or tenant data."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta
from statistics import median

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from relay.api.deps import get_engine, get_session_factory, get_settings
from relay.conversation.engine import Engine, models_resting
from relay.core.config import Settings
from relay.db.models import Event
from relay.integrations import llm, maps
from relay.ops import background, wakeups

router = APIRouter(tags=["health"])


def _model(session: Session, settings: Settings, now: datetime) -> dict[str, object]:
    """Whether the language models answer, and how fast. Counts only."""
    recent = select(Event.detail).where(Event.created_at > now - timedelta(hours=24)).order_by(Event.id.desc()).limit(1000)
    asked = select(func.count()).select_from(Event).where(Event.kind == "model.asked", Event.created_at > now - timedelta(hours=24))
    read = session.scalars(recent.where(Event.kind == "model.read")).all()
    answered = [detail for detail in read if not detail.get("problem")]
    resting = models_resting(session, now)

    def one(name: str) -> dict[str, object]:
        tries = [problem for detail in read for who, problem in detail.get("tried", []) if who == name]
        return {
            "model": llm.model_name(settings, name),
            "answered": tries.count(None),
            "problems": dict(Counter(problem for problem in tries if problem)),
            "resting": name in resting,
        }

    return {
        "asked": session.scalar(asked),
        "answered": len(answered),
        "median_ms": round(median(detail.get("ms") or 0 for detail in answered)) if answered else None,
        "resting": resting >= set(settings.language_models),
        "first": settings.language_models[0],
        "providers": {name: one(name) for name in settings.language_models},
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
        "map": maps.first(settings),
    }
    try:
        with sf() as session:
            body["database"] = "ok"
            body["schema_revision"] = session.execute(text("SELECT version_num FROM alembic_version")).scalar()
            body["background"] = background.health(session, engine.clock)
            body["delayed_work"] = wakeups.status(session, engine.clock.now())
            if settings.language_models:
                body["model_24h"] = _model(session, settings, engine.clock.now())
    except SQLAlchemyError as exc:
        body.update(status="degraded", database=type(exc).__name__)
        return JSONResponse(status_code=503, content=body)
    return body
