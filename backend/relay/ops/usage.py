"""Metered use of the speech service, with the price it was counted at."""

from __future__ import annotations

from relay.conversation.engine import Engine
from relay.db.models import UsageRecord
from relay.integrations.sarvam.client import Usage, UsageHook

# Rupees per unit. docs/runbook.md says where each comes from.
SPEECH_INR = {
    "stt": 30 / 3600,  # one second of listening
    "tts": 30 / 10_000,  # one character said aloud
    "bulbul:v4-flash": 20 / 10_000,  # the same, by the faster model
}


def meter(engine: Engine, tenant_id: str, conversation_id: str) -> UsageHook:
    def note(usage: Usage) -> None:
        with engine.sf.begin() as session:
            session.add(
                UsageRecord(
                    tenant_id=tenant_id,
                    conversation_id=conversation_id,
                    provider="sarvam",
                    operation=usage.operation,
                    units=usage.units,
                    unit=usage.unit,
                    cost_inr=usage.units * SPEECH_INR.get(usage.model or "", SPEECH_INR.get(usage.operation, 0.0)),
                    latency_ms=usage.latency_ms,
                    created_at=engine.clock.now(),
                )
            )

    return note
