"""Business rules for re-attempts, from the client brief.

Re-attempts: today to 3 days ahead (Asia/Kolkata), no Sundays,
slots morning, afternoon, evening. Validated when a proposal is made and
again immediately before the write, so a proposal confirmed after IST
midnight is re-checked against the new date.
"""

from __future__ import annotations

from datetime import date, timedelta

SLOTS = ("morning", "afternoon", "evening")
MAX_DAYS_AHEAD = 3
SUNDAY = 6


def check_date(requested: date, today: date) -> str | None:
    """Return None when allowed, else one of: past, sunday, too_far."""
    if requested < today:
        return "past"
    if requested > today + timedelta(days=MAX_DAYS_AHEAD):
        return "too_far"
    if requested.weekday() == SUNDAY:
        return "sunday"
    return None


def eligible_dates(today: date) -> list[date]:
    days = (today + timedelta(days=i) for i in range(MAX_DAYS_AHEAD + 1))
    return [d for d in days if d.weekday() != SUNDAY]


def last_allowed(today: date) -> date:
    return eligible_dates(today)[-1]


def check_slot(slot: str | None) -> bool:
    return slot in SLOTS
