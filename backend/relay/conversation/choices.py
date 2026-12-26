"""Answers the customer can tap instead of typing.

A tap sends ordinary text through the same reader and rules as a typed
message, so it can do nothing that typing cannot. Relay offers only what it
would accept now: open days, open slots, or a yes and a no to its question.
"""

from __future__ import annotations

from datetime import date, datetime

from relay.conversation.engine import ACTIVE_STATES, BECAUSE_BOOKED, YES_OR_NO
from relay.conversation.languages import pack
from relay.conversation.policy import SLOTS, eligible_dates, open_slots
from relay.conversation.templates import format_date, render, slot_label
from relay.db.models import Conversation

_YES_NO = {"en": ("Yes", "No"), "hinglish": ("Haan", "Nahi"), "hi": ("हाँ", "नहीं"), "ta": ("ஆமாம்", "இல்லை")}


def yes_no(language: str) -> tuple[str, str]:
    added = pack(language)
    return (added.understand["yes"][0], added.understand["no"][0]) if added else _YES_NO[language]


def choices(conv: Conversation, asked: str | None, now_ist: datetime, *, missed: bool = False) -> list[dict[str, str]]:
    """`asked` is the template of Relay's last message: the answers fit that question.
    `missed`: the booked time passed without a delivery, so a new day can be chosen at once."""
    language, state, draft = conv.language, conv.state, conv.draft or {}
    if conv.opted_out or conv.human_takeover:
        return []
    missed = missed and (state == "resolved" or (state == "escalated" and conv.escalation_reason in BECAUSE_BOOKED))
    if state == "escalated":
        state = draft.get("was", state)  # no reply came: the question is still open to them
    stuck = conv.unclear_count and state != "escalated"  # a way out of a misunderstanding
    stuck = [_chip(render("team", language, now_ist))] if stuck else []
    time_next = state == "resolved" and asked in ("done_address", "done_prepaid", "ask_both") and draft.get("time_next")
    if missed or (state == "escalated" and asked in ("with_team_day", "when", "ask_both")):  # Relay starts again from the day
        time_next, draft = True, {}
    if state not in ACTIVE_STATES and not time_next:
        return stuck if state == "resolved" and conv.workflow == "reattempt" else []
    if state == "awaiting_confirmation":
        if asked not in YES_OR_NO:
            return []
        return [_chip(word) for word in yes_no(language)] + stuck
    if conv.workflow not in (None, "reattempt") and not time_next:
        return stuck
    if "date" in draft:
        day = date.fromisoformat(draft["date"])
        ruled_out = draft.get("without", ())
        words = [slot_label(s, language) for s in SLOTS if s in open_slots(day, now_ist) and s not in ruled_out]
        return [_chip(word) for word in words] + stuck
    today = now_ist.date()
    offered = eligible_dates(today, now_ist, draft.get("slot"), draft.get("not_on", ()))
    if asked == "clarify_kal":  # "today or tomorrow?"
        offered = [day for day in offered if (day - today).days < 2]
    days = [format_date(day, language, today) for day in offered]
    # "Fri, 25 Dec" alone reads as English; "ko" keeps a Hinglish chat Hinglish.
    return [_chip(day, f"{day} ko" if language == "hinglish" else day) for day in days] + stuck


def _chip(label: str, text: str | None = None) -> dict[str, str]:
    return {"label": label[:1].upper() + label[1:], "text": text or label}
