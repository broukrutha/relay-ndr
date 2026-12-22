"""Answers the customer can tap instead of typing.

A tap sends ordinary text through the same reader and rules as a typed
message, so it can do nothing that typing cannot. Relay offers only what it
would accept now: open days, open slots, or a yes and a no to its question.
"""

from __future__ import annotations

from datetime import date, datetime

from relay.conversation.engine import ACTIVE_STATES, YES_OR_NO
from relay.conversation.languages import pack
from relay.conversation.policy import SLOTS, eligible_dates, open_slots
from relay.conversation.templates import format_date, slot_label
from relay.db.models import Conversation

_YES_NO = {"en": ("Yes", "No"), "hinglish": ("Haan", "Nahi"), "hi": ("हाँ", "नहीं"), "ta": ("ஆமாம்", "இல்லை")}


def yes_no(language: str) -> tuple[str, str]:
    added = pack(language)
    return (added.understand["yes"][0], added.understand["no"][0]) if added else _YES_NO[language]


def choices(conv: Conversation, asked: str | None, now_ist: datetime) -> list[dict[str, str]]:
    """`asked` is the template of Relay's last message: the answers fit that question."""
    if conv.opted_out or conv.human_takeover or conv.state not in ACTIVE_STATES:
        return []
    language = conv.language
    if conv.state == "awaiting_confirmation":
        if asked not in YES_OR_NO:
            return []
        return [{"label": word, "text": word} for word in yes_no(language)]
    if conv.workflow not in (None, "reattempt"):
        return []
    draft = conv.draft or {}
    if "date" in draft:
        day = date.fromisoformat(draft["date"])
        ruled_out = draft.get("without", ())
        words = [slot_label(s, language) for s in SLOTS if s in open_slots(day, now_ist) and s not in ruled_out]
        return [{"label": word, "text": word} for word in words]
    today = now_ist.date()
    offered = eligible_dates(today, now_ist)
    if asked == "clarify_kal":  # "today or tomorrow?"
        offered = [day for day in offered if (day - today).days < 2]
    days = [format_date(day, language, today) for day in offered]
    # "Fri, 25 Dec" alone reads as English; "ko" keeps a Hinglish chat Hinglish.
    return [{"label": day, "text": f"{day} ko" if language == "hinglish" else day} for day in days]
