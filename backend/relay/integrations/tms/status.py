"""Shipment status vocabulary, shared by write-back guards and desk metrics.

Observed on the live sandbox (2026-12-21/22): NDR, REATTEMPT_SCHEDULED,
RTO_CONFIRMED. The live TMS accepted a re-attempt AFTER RTO_CONFIRMED and
flipped the shipment back to REATTEMPT_SCHEDULED, so Relay must check state
itself before every consequential write. Unknown statuses are not terminal:
an unfamiliar value never blocks a write on its own, but every RTO_* value,
DELIVERED and the usual end states do.
"""

from __future__ import annotations

from typing import Any

DELIVERED = "DELIVERED"
RETURN_STATES = frozenset({"RTO", "RTO_CONFIRMED", "RTO_INITIATED"})
END_STATES = frozenset({DELIVERED, "RETURNED", "CANCELLED", "LOST", "DESTROYED"})


def normalise(status: Any) -> str:
    value = str(status or "").strip().upper()
    # Treat every return stage as terminal, but keep arbitrary suffixes out of audit events.
    return "RTO" if value.startswith("RTO") and value not in RETURN_STATES else value


def is_delivered(status: Any) -> bool:
    return normalise(status) == DELIVERED


def is_terminal(status: Any) -> bool:
    """No further delivery attempt can happen: delivered, returned or RTO in any stage."""
    value = normalise(status)
    return value in END_STATES or value.startswith("RTO")


def write_blocker(shipment: dict[str, Any]) -> str | None:
    """Why a consequential write must not be sent now, or None if it may.

    Only facts read back from the TMS count: opted out, or a terminal status."""
    if shipment.get("opted_out") is True:
        return "opted_out"
    if is_terminal(shipment.get("status")):
        return "status_" + normalise(shipment.get("status")).lower()
    return None
