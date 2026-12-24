"""Every reply of tests/data/confirmations.txt, through the real engine and the
write-back: a plain yes makes one change, anything else makes none."""

from __future__ import annotations

from datetime import datetime

import pytest
from sqlalchemy import select

from relay.core.clock import IST
from relay.db.models import Action, Conversation
from tests.support.confirmations import KINDS, replies
from tests.support.factories import seed_ndr

ADDRESS = "Flat 9, Lake Road, near Water tank, Hyderabad 500034"
OFFER = {
    "reattempt": ("CUSTOMER_NOT_REACHABLE", "friday evening"),
    "address": ("ADDRESS_ISSUE", ADDRESS),
    "prepaid": ("COD_NOT_READY", "send the payment link"),
    "rto": ("CUSTOMER_REFUSED", "return it"),
}


@pytest.mark.parametrize("kind", KINDS)
def test_only_a_plain_yes_reaches_the_tms(engine, fake, sf, clock, kind):
    clock.set(datetime(2026, 12, 23, 7, 30, tzinfo=IST))
    reason, opening = OFFER[kind]
    named = [r for r in replies() if r.kinds != KINDS and kind in r.kinds]
    shared = [r for r in replies() if r.kinds == KINDS][KINDS.index(kind) :: len(KINDS)]  # each once, spread over the four
    wrong, key = [], ""
    for number, reply in enumerate([*named, *shared]):
        if number % 5 == 0:  # a tenant's TMS budget is 30 requests a minute
            key = fake.create_tenant(f"brand-{number}")
        ndr = seed_ndr(fake, key, reason=reason, phone=f"90000{number:05d}")
        cid, _ = engine.start_conversation(key, ndr["awb"], channel="chat")
        engine.handle_customer_message(cid, opening)
        with sf.begin() as session:
            conv = session.get(Conversation, cid)
            assert conv.state == "awaiting_confirmation"
            conv.language = reply.language
        said = engine.handle_customer_message(cid, reply.text)
        with sf() as session:
            written = [a.kind for a in session.scalars(select(Action).where(Action.conversation_id == cid))]
        if written != ([kind] if reply.agrees else []) or not said:
            wrong.append((reply.language, reply.text, written, said))
    assert wrong == []


def _offer(engine, fake, tenant_key, kind="rto"):
    reason, opening = OFFER[kind]
    cid, _ = engine.start_conversation(tenant_key, seed_ndr(fake, tenant_key, reason=reason)["awb"], channel="chat")
    engine.handle_customer_message(cid, opening)
    return cid


@pytest.mark.parametrize("kind", KINDS)
def test_after_an_unclear_yes_the_same_question_is_asked_and_a_plain_yes_still_works(engine, fake, tenant_key, sf, clock, kind):
    clock.set(datetime(2026, 12, 23, 7, 30, tzinfo=IST))
    cid = _offer(engine, fake, tenant_key, kind)
    [again] = engine.handle_customer_message(cid, "yes let me ask my wife")
    assert ("Use this corrected address?" if kind == "address" else "YES") in again
    engine.handle_customer_message(cid, "yes")
    with sf() as session:
        assert [a.kind for a in session.scalars(select(Action))] == [kind]


def test_someone_who_keeps_saying_something_else_reaches_a_person(engine, fake, tenant_key, sf):
    cid = _offer(engine, fake, tenant_key)
    for text in ("yes speaking", "yes this is Priya", "yes I am listening"):
        engine.handle_customer_message(cid, text)
    with sf() as session:
        assert session.get(Conversation, cid).state == "escalated"
        assert session.scalar(select(Action)) is None


def test_someone_who_needs_time_is_not_handed_over(engine, fake, tenant_key, sf):
    cid = _offer(engine, fake, tenant_key)
    for text in ("ok wait", "yes, one minute please", "ok hold on"):
        engine.handle_customer_message(cid, text)
    with sf() as session:
        assert session.get(Conversation, cid).state == "awaiting_confirmation"
        assert session.scalar(select(Action)) is None
