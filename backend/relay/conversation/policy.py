"""Business rules for re-attempts, from the client brief.

Re-attempts: today to 3 days ahead (Asia/Kolkata), no Sundays,
slots morning, afternoon, evening. Validated when a proposal is made and
again immediately before the write, so a proposal confirmed after IST
midnight, or after today's slot has started, is re-checked.

Same-day rule (assumption, to confirm with Dellivery ops): a slot today can
be booked only if it starts at least SAME_DAY_LEAD from now. Slot windows
are assumed 09-12 / 12-16 / 16-20 IST; the brief names the slots, not hours.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from datetime import date, datetime, timedelta
from typing import Any

SLOTS = ("morning", "afternoon", "evening")
# Assumed hours; the TMS only names the slots.
SLOT_START_HOUR = {"morning": 9, "afternoon": 12, "evening": 16}
SLOT_END_HOUR = {"morning": 12, "afternoon": 16, "evening": 20}
SAME_DAY_LEAD = timedelta(hours=1)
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


def has_passed(day: date | None, slot: str | None, now_ist: datetime) -> bool:
    """A booked time is over when its part of the day has ended."""
    if day is None or day > now_ist.date():
        return False
    return day < now_ist.date() or now_ist.hour >= SLOT_END_HOUR.get(slot, 24)


def is_over(booking: Mapping[str, Any], now_ist: datetime) -> bool:
    """`has_passed` for a stored booking, whose day is text."""
    return bool(booking.get("date")) and has_passed(date.fromisoformat(booking["date"]), booking.get("slot"), now_ist)


def slot_at(hour: float) -> str | None:
    return next((s for s in SLOTS if SLOT_START_HOUR[s] <= hour < SLOT_END_HOUR[s]), None)


def open_slots(day: date, now_ist: datetime | None) -> tuple[str, ...]:
    """Slots still bookable on `day`. Only today is restricted."""
    if now_ist is None or day != now_ist.date():
        return SLOTS
    start_of_day = now_ist.replace(hour=0, minute=0, second=0, microsecond=0)
    return tuple(
        s for s in SLOTS if now_ist + SAME_DAY_LEAD <= start_of_day + timedelta(hours=SLOT_START_HOUR[s])
    )


def check_booking(day: date, slot: str | None, now_ist: datetime) -> str | None:
    """Full check for a (date, slot) pair at `now_ist`. Returns None when
    allowed, else past / too_far / sunday / today_closed / slot_passed."""
    issue = check_date(day, now_ist.date())
    if issue:
        return issue
    still_open = open_slots(day, now_ist)
    if not still_open:
        return "today_closed"
    if slot is not None and slot not in still_open:
        return "slot_passed"
    return None


def eligible_dates(
    today: date, now_ist: datetime | None = None, slot: str | None = None, not_on: Collection[str] = ()
) -> list[date]:
    """Days that can still be booked; with `slot`, those on which it is open.
    `not_on` are days the customer ruled out, left out while others remain."""
    days = (today + timedelta(days=i) for i in range(MAX_DAYS_AHEAD + 1))
    free = [
        d for d in days
        if d.weekday() != SUNDAY and (slot in open_slots(d, now_ist) if slot else open_slots(d, now_ist))
    ]
    return [d for d in free if d.isoformat() not in not_on] or free


def last_allowed(today: date) -> date:
    return eligible_dates(today)[-1]


def check_slot(slot: str | None) -> bool:
    return slot in SLOTS
