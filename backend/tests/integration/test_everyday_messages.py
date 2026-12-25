"""What people really type first, in 14 languages: short forms, slips, Roman
Telugu, questions and small talk. tests/data/everyday_messages.txt holds the
messages with the reading expected of each."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import select

from relay.conversation.engine import last_said
from relay.core.clock import IST
from relay.db.models import Conversation, Event
from tests.support.factories import seed_ndr

FILE = Path(__file__).resolve().parents[1] / "data" / "everyday_messages.txt"
TODAY = date(2026, 12, 23)
DAYS = {TODAY: "today", TODAY + timedelta(1): "tomorrow", TODAY + timedelta(2): "friday", TODAY + timedelta(3): "saturday"}
REPLIES = {
    "handoff": "team", "confirm_rto": "return", "confirm_prepaid": "prepaid", "no_promise": "no-refund", "calling": "call",
}
ANSWERS = {
    "hello": "greeting", "welcome": "thanks", "what_time": "time", "pay_cod": "amount", "courier_unknown": "courier",
    "cant_answer": "other", "why_unreachable": "why", "no_problem": "explain",
}


def _messages() -> dict[str, list[tuple[str, str, str]]]:
    """By conversation language and reply language: (message, reading)."""
    out: dict[str, list[tuple[str, str, str]]] = {}
    for line in FILE.read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            start, text, reading, reply = (part.strip() for part in line.split("|"))
            reply = start if reply == "=" else reply
            out.setdefault(f"{start} to {reply}", []).append((text, reading, reply))
    return out


MESSAGES = _messages()


def _reading(session, conv: Conversation) -> str:
    said = last_said(session, conv.id)
    draft = conv.draft or {}
    sent = select(Event).where(Event.conversation_id == conv.id, Event.kind == "message.sent").order_by(Event.id.desc())
    answered = session.scalars(sent).first().detail.get("answered")
    if conv.opted_out:
        return "stop"
    if said in REPLIES:
        return REPLIES[said]
    if conv.workflow == "address":
        return "address"
    if conv.state == "awaiting_confirmation":
        return f"{DAYS[conv.proposal_date]} {conv.proposal_slot}"
    if answered:
        return ANSWERS.get(answered[0], answered[0])
    if "date" in draft:
        return f"{DAYS[date.fromisoformat(draft['date'])]} ?"
    return f"? {draft['slot']}" if "slot" in draft else "ask"


@pytest.mark.parametrize("group", MESSAGES)
def test_everyday_messages_are_read_and_answered_in_the_customers_language(group, engine, fake, sf, clock):
    clock.set(datetime(2026, 12, 23, 7, 30, tzinfo=IST))
    start, _, _ = group.partition(" to ")
    wrong = []
    for n, (text, reading, reply) in enumerate(MESSAGES[group]):
        if n % 10 == 0:  # the TMS allows each brand 30 requests a minute
            key = fake.create_tenant(f"brand-{n}")
        item = [{"sku": "T-1", "name": "Test Kurta", "qty": 1}]
        ndr = seed_ndr(fake, key, language={"hinglish": "hi"}.get(start, start), phone=f"90000{n:05d}", items=item)
        cid, _ = engine.start_conversation(key, ndr["awb"], channel="chat")
        with sf.begin() as session:
            session.get(Conversation, cid).language = start
        engine.handle_customer_message(cid, text)
        with sf() as session:
            conv = session.get(Conversation, cid)
            got = (_reading(session, conv), conv.language)
        if got != (reading, reply):
            wrong.append((text, got, (reading, reply)))
    assert wrong == []
