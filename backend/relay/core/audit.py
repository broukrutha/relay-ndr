"""Append-only audit events. Details must never contain message text or PII."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.orm import Session

from relay.core.clock import Clock
from relay.db.models import Event


def record(
    session: Session,
    clock: Clock,
    *,
    tenant_id: str,
    kind: str,
    actor: str = "system",
    ndr_pk: uuid.UUID | None = None,
    conversation_id: str | None = None,
    action_id: uuid.UUID | None = None,
    **detail: Any,
) -> None:
    session.add(
        Event(
            tenant_id=tenant_id,
            ndr_pk=ndr_pk,
            conversation_id=conversation_id,
            action_id=action_id,
            kind=kind,
            actor=actor,
            detail=detail,
            created_at=clock.now(),
        )
    )
