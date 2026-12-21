from __future__ import annotations

from fastapi import APIRouter, Depends

from relay.api.deps import get_settings
from relay.core.config import Settings

router = APIRouter(tags=["health"])


@router.get("/healthz")
def healthz(settings: Settings = Depends(get_settings)) -> dict[str, str]:
    return {"status": "ok", "model_mode": settings.model_mode}
