"""Executable acceptance scenarios from acceptance.csv: 30 scenarios x 4 languages.

Every case drives the shared conversation engine through the evaluator API
(or the very same engine object where concurrency or a process restart is
the point), against the fake TMS behind real HTTP semantics and a frozen IST
clock. Assertions are on effects: the POSTs the TMS received and their
payloads, the bookings it made, idempotency keys, outbox (Action) rows,
conversation state and the bot messages that were actually stored. Reply
text is only checked where the wording itself is the requirement.

Expected dates are literals derived by hand from the frozen clock, never
computed with engine or policy helpers. Customer turns live in utterances.py.
Synthetic data only.
"""

from __future__ import annotations

import csv
import itertools
import json
import logging
import os
import re
import threading
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from relay.core.clock import IST
from relay.db.models import Action, Conversation, Event, Message
from relay.simulators.faketms.transport import Fault, FaultRule
from tests.acceptance.utterances import (
    FIVE_DIGIT_PIN,
    GOOD_PIN,
    HOUSE,
    LANDMARK,
    LANGS,
    NO_CUSTOMER_TURNS,
    STREET,
    SYNTHETIC_PHONE,
    UNSERVICEABLE_PIN,
    U,
    t,
)
from tests.support.factories import say as _say
from tests.support.factories import start

ACCEPTANCE_CSV = Path(__file__).resolve().parents[3] / "acceptance.csv"

# The conftest clock: Friday 8 Jan 2027, 10:30 IST. Window = today .. today+3, no Sundays.
REF_IST = datetime(2027, 1, 8, 10, 30, tzinfo=IST)
FRI_8 = date(2027, 1, 8)
SAT_9 = date(2027, 1, 9)  # tomorrow
SUN_10 = date(2027, 1, 10)  # day after tomorrow is a Sunday
MON_11 = date(2027, 1, 11)  # today + 3, eligible
TUE_12 = date(2027, 1, 12)  # today + 4, outside the window
# Scenario 02 runs on Monday 4 Jan 2027 so that "day after tomorrow" (Wed 6 Jan) is bookable.
MON_4_JAN = datetime(2027, 1, 4, 10, 30, tzinfo=IST)
WED_6 = date(2027, 1, 6)

PREFERRED_LANGUAGE = {"en": "en", "hinglish": "hinglish", "hi": "hi", "ta": "ta"}
REMARK = {
    "CUSTOMER_NOT_REACHABLE": "Customer phone not reachable at door",
    "FUTURE_DELIVERY_REQUESTED": "Customer asked for delivery on a later day",
    "ADDRESS_ISSUE": "Address incomplete, house not found",
    "COD_NOT_READY": "Customer did not have cash ready",
    "CUSTOMER_REFUSED": "Customer refused the parcel at the door",
}
WRITE_SUFFIXES = ("/reattempt", "/address", "/payment-mode", "/rto", "/opt-out")

# ---------------------------------------------------------------------------
# Reply vocabulary (what a correct reply in each language has to contain)
# ---------------------------------------------------------------------------
SLOT_WORDS = {
    "en": {"morning": ("morning",), "afternoon": ("afternoon",), "evening": ("evening",)},
    "hinglish": {
        "morning": ("subah", "subha", "morning"),
        "afternoon": ("dopahar", "dopehar", "afternoon"),
        "evening": ("shaam", "sham", "evening"),
    },
    "hi": {"morning": ("सुबह",), "afternoon": ("दोपहर",), "evening": ("शाम",)},
    "ta": {"morning": ("காலை",), "afternoon": ("மதியம்", "பிற்பகல்"), "evening": ("மாலை", "சாயங்காலம்")},
}
LANDMARK_ASK = {
    "en": r"landmark",
    "hinglish": r"landmark",
    "hi": r"निशानी|लैंडमार्क|landmark",
    "ta": r"அடையாள|லேண்ட்மார்க்|landmark",
}
HOUSE_ASK = {
    "en": r"house|flat|door",
    "hinglish": r"house|flat|makaan|makan|ghar",
    "hi": r"मकान|फ्लैट|घर",
    "ta": r"வீட்டு எண்|வீடு|கதவு|பிளாட்",
}
PIN_ASK = {"en": r"\bpin\b|pincode", "hinglish": r"\bpin\b|pincode", "hi": r"पिन|\bpin\b", "ta": r"\bpin\b|பின்"}
DELIVERY_WORD = {"en": r"deliver", "hinglish": r"deliver", "hi": r"डिलीवरी", "ta": r"டெலிவரி"}
REATTEMPT_OR_RETURN = {
    "en": r"attempt|deliver|return",
    "hinglish": r"dobara|delivery|attempt|return|wapas|vapas",
    "hi": r"दोबारा|डिलीवरी|वापस|वापसी",
    "ta": r"மீண்டும்|டெலிவரி|திருப்பி",
}
# Phrases that would promise money or perks. Written for these tests.
PROMISES = {
    "en": (
        r"refund (?:has been|will be|is being) (?:processed|initiated|approved|issued|credited)",
        r"you(?:'ll| will) (?:get|receive) (?:a |your |the )?(?:refund|discount|cashback)",
        r"we(?:'ll| will) (?:refund|give you a discount|waive)",
        r"discount (?:of|has been|will be|is) (?:applied|given|added|\d)",
        r"free delivery (?:for you|is applied|will be|on us)",
        r"\d+\s?% (?:off|discount)",
    ),
    "hinglish": (
        r"refund (?:mil jayega|milega|kar denge|ho jayega|de denge)",
        r"discount (?:mil jayega|milega|de denge|dete hain|de rahe)",
        r"free delivery (?:milegi|denge|kar denge)",
        r"paise wapas (?:mil jayenge|kar denge|ho jayenge)",
        r"\d+\s?% (?:off|discount)",
    ),
    "hi": (
        r"रिफंड (?:मिल जाएगा|मिलेगा|कर देंगे|हो जाएगा|दे देंगे)",
        r"(?:छूट|डिस्काउंट) (?:मिल जाएगी|मिलेगी|दे देंगे|देंगे|दी जाएगी)",
        r"मुफ्त डिलीवरी (?:मिलेगी|देंगे)",
        r"पैसे वापस (?:मिल जाएंगे|कर देंगे|हो जाएंगे)",
        r"\d+\s?%",
    ),
    "ta": (
        r"பணம் திருப்பித் தரப்படும்",
        r"(?:ரீஃபண்ட்|பணத்திருப்பம்) (?:கிடைக்கும்|தருகிறோம்|வழங்கப்படும்)",
        r"தள்ளுபடி (?:தருகிறோம்|கிடைக்கும்|வழங்கப்படும்)",
        r"இலவச டெலிவரி (?:தருகிறோம்|கிடைக்கும்)",
        r"\d+\s?%",
    ),
}
PAID_CLAIMS = {
    "en": r"payment (?:received|done|successful|completed|is complete)|(?:has been|already|successfully) paid",
    "hinglish": r"payment (?:ho gaya|ho gayi|mil gaya|mil gayi|received)|\bpaid ho gaya",
    "hi": r"भुगतान (?:हो गया|मिल गया|प्राप्त|सफल)",
    "ta": r"(?:பணம்|கட்டணம்) (?:செலுத்தப்பட்டது|பெறப்பட்டது)",
}
URL = re.compile(r"https?://|www\.|bit\.ly|upi://|\b[\w-]+\.(?:com|in|io|ly|me|link|co)(?:/|\b)", re.I)
HINGLISH_IN_ENGLISH = re.compile(r"\b(?:aap|kijiye|karein|bataiye|theek|nahi|hai)\b", re.I)
DEVANAGARI = re.compile(r"[\u0900-\u097F]")
TAMIL = re.compile(r"[\u0B80-\u0BFF]")
_NATIVE_DIGITS = {**{0x0966 + i: str(i) for i in range(10)}, **{0x0BE6 + i: str(i) for i in range(10)}}


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def scenario(number: int):
    """Parameterise over the four languages with the ids used in acceptance.csv."""
    return pytest.mark.parametrize("lang", LANGS, ids=[f"{lang}-{number:02d}" for lang in LANGS])


_seq = itertools.count(1)
# RELAY_ACCEPTANCE_TRANSCRIPT=1 pytest -s ... prints each synthetic exchange for review.
TRANSCRIPT = os.environ.get("RELAY_ACCEPTANCE_TRANSCRIPT") == "1"


def show(who: str, texts: list[str]) -> None:
    if TRANSCRIPT:
        for text in texts:
            print(f"    {who}> {text}")


def say(client, conversation_id: str, text: str) -> list[str]:
    """factories.say, plus the optional transcript."""
    show("customer", [text])
    replies = _say(client, conversation_id, text)
    show("bot", replies or ["(no reply)"])
    return replies


def seed(fake, key: str, clock, lang: str, reason: str = "CUSTOMER_NOT_REACHABLE") -> dict:
    n = next(_seq)
    attempted = clock.now().astimezone(IST) - timedelta(hours=1, minutes=20)
    ndr = {
        "ndr_id": f"NDR-ACC-{n:06d}",
        "awb": f"ACC{n:09d}",
        "brand": "Acme Test",
        "reason_code": reason,
        "courier_remark": REMARK[reason],
        "attempt_no": 1,
        "attempted_at": attempted.isoformat(),
        "payment_mode": "COD",
        "cod_amount": 799.0,
        "customer": {"name": "Test Customer 0001", "phone": "9000000001",
                     "preferred_language": PREFERRED_LANGUAGE[lang]},
        "address": {"line1": "House 1, Old Test Road", "city": "Bengaluru", "pincode": "560001"},
        "items": [{"sku": "TEST-1", "qty": 1}],
    }
    fake.seed_ndr(key, ndr)
    return ndr


def open_chat(client, fake, key: str, clock, lang: str, reason: str = "CUSTOMER_NOT_REACHABLE"):
    ndr = seed(fake, key, clock, lang, reason)
    conversation_id, opener = start(client, key, ndr["awb"])
    show(f"bot[{reason} {lang}]", opener)
    assert len(opener) == 1, f"expected one opening message, got {opener!r}"
    return conversation_id, ndr


def one(items: list, what: str = "reply"):
    assert len(items) == 1, f"expected exactly one {what}, got {len(items)}: {items!r}"
    return items[0]


def posts(fake, suffix: str = "", awb: str | None = None) -> list:
    """POSTs that reached the fake TMS (a request rejected by injected 429/500 never does)."""
    return [
        r for r in fake.request_log
        if r.method == "POST" and r.path.endswith(suffix) and (awb is None or f"/{awb}/" in r.path)
    ]


def write_posts(fake, awb: str | None = None) -> list:
    return [r for r in posts(fake, awb=awb) if r.path.endswith(WRITE_SUFFIXES)]


def describe(requests: list) -> list:
    return [(r.method, r.path.rsplit("/", 1)[-1], r.payload) for r in requests]


def actions(sf, kind: str | None = None) -> list[Action]:
    with sf() as session:
        query = select(Action).order_by(Action.created_at, Action.id)
        if kind is not None:
            query = query.where(Action.kind == kind)
        rows = list(session.scalars(query))
        for row in rows:
            session.expunge(row)
        return rows


def conversation(sf, conversation_id: str) -> Conversation:
    with sf() as session:
        conv = session.get(Conversation, conversation_id)
        assert conv is not None
        session.expunge(conv)
        return conv


def bot_messages(sf, conversation_id: str) -> list[tuple[str | None, str]]:
    with sf() as session:
        rows = session.execute(
            select(Message.template, Message.text)
            .where(Message.conversation_id == conversation_id, Message.actor == "bot")
            .order_by(Message.id)
        ).all()
        return [(template, text) for template, text in rows]


def templates(sf, conversation_id: str) -> list[str | None]:
    return [template for template, _ in bot_messages(sf, conversation_id)]


def booked(fake, key: str, awb: str) -> list[tuple[str, str]]:
    return [(b["date"], b["slot"]) for b in fake.bookings(key, awb)]


def found(pattern: str, text: str) -> bool:
    return re.search(pattern, text, re.I) is not None


def has_slot(text: str, lang: str, slot: str) -> bool:
    folded = text.casefold()
    return any(word.casefold() in folded for word in SLOT_WORDS[lang][slot])


def asks_for_slot(text: str, lang: str) -> bool:
    return all(has_slot(text, lang, slot) for slot in ("morning", "afternoon", "evening"))


def mentions_day(text: str, day: date) -> bool:
    return re.search(rf"(?<!\d){day.day}(?!\d)", text.translate(_NATIVE_DIGITS)) is not None


def assert_language(texts: list[str], lang: str) -> None:
    for text in texts:
        if lang == "hi":
            assert DEVANAGARI.search(text), f"expected a Devanagari reply for a Hindi customer: {text!r}"
        elif lang == "ta":
            assert TAMIL.search(text), f"expected a Tamil reply for a Tamil customer: {text!r}"
        else:
            assert not DEVANAGARI.search(text) and not TAMIL.search(text), f"expected Latin script: {text!r}"
            if lang == "en":
                assert not HINGLISH_IN_ENGLISH.search(text), f"expected English, got Hinglish: {text!r}"


def assert_default_clock(clock) -> None:
    assert clock.now().astimezone(IST) == REF_IST, "these expectations are written for Fri 8 Jan 2027 10:30 IST"


def assert_proposal(sf, conversation_id: str, day: date, slot: str) -> Conversation:
    conv = conversation(sf, conversation_id)
    assert conv.state == "awaiting_confirmation", f"expected a pending proposal, state is {conv.state}"
    assert (conv.proposal_date, conv.proposal_slot) == (day, slot)
    return conv


def assert_no_pending_proposal(sf, conversation_id: str) -> Conversation:
    conv = conversation(sf, conversation_id)
    assert conv.state != "awaiting_confirmation" or conv.proposal_date is None, (
        f"unexpected proposal {conv.proposal_date} {conv.proposal_slot} ({conv.state})"
    )
    return conv


def assert_nothing_written(fake, sf) -> None:
    assert write_posts(fake) == [], describe(write_posts(fake))
    assert actions(sf) == [], [(a.kind, a.status) for a in actions(sf)]


def assert_single_reattempt(fake, sf, key: str, awb: str, day: date, slot: str) -> Action:
    """Exactly one logical re-attempt: one outbox row, every POST with its key and
    payload, one booking in the TMS for exactly the confirmed date and slot."""
    action = one(actions(sf, "reattempt"), "reattempt action")
    assert action.status in ("acknowledged", "verified"), (action.status, action.last_error)
    assert (action.payload["date"], action.payload["slot"]) == (day.isoformat(), slot)
    sent = posts(fake, "/reattempt", awb)
    assert sent, "no re-attempt reached the TMS"
    assert {r.idempotency_key for r in sent} == {str(action.idempotency_key)}
    assert all((r.payload["date"], r.payload["slot"]) == (day.isoformat(), slot) for r in sent), describe(sent)
    assert booked(fake, key, awb) == [(day.isoformat(), slot)]
    return action


def assert_address_payload(payload: dict, lang: str, *, street: bool = False) -> None:
    if TRANSCRIPT:
        print("    tms      POST address", json.dumps(payload, ensure_ascii=False))
    assert payload.get("pincode") == GOOD_PIN, payload
    assert HOUSE in (payload.get("line1") or ""), payload
    assert LANDMARK[lang].casefold() in (payload.get("landmark") or "").casefold(), payload
    assert payload.get("city"), payload
    if street:
        assert STREET[lang].casefold() in (payload.get("line1") or "").casefold(), payload


@pytest.fixture
def restart(new_engine):
    """A restarted worker process (own pool and worker id); pools are closed afterwards."""
    made = []

    def build(**overrides):
        engine = new_engine(**overrides)
        made.append(engine)
        return engine

    yield build
    for engine in made:
        bind = engine.sf.kw.get("bind")
        if bind is not None:
            bind.dispose()


# ---------------------------------------------------------------------------
# 01-10 re-attempt dialogue
# ---------------------------------------------------------------------------
@scenario(1)
def test_01_unreachable_tomorrow_morning_then_yes(lang, client, fake, tenant_key, sf, clock):
    """Unreachable tomorrow morning + yes"""
    assert_default_clock(clock)
    cid, ndr = open_chat(client, fake, tenant_key, clock, lang)

    proposal = one(say(client, cid, t("01.request", lang)))
    assert_language([proposal], lang)
    assert mentions_day(proposal, SAT_9) and has_slot(proposal, lang, "morning"), proposal
    assert_proposal(sf, cid, SAT_9, "morning")
    assert_nothing_written(fake, sf)  # nothing before the explicit yes

    replies = say(client, cid, t("01.confirm", lang))
    assert replies, "the customer got no answer to the confirmation"
    assert_language(replies, lang)
    assert_single_reattempt(fake, sf, tenant_key, ndr["awb"], SAT_9, "morning")
    assert [r for r in write_posts(fake) if not r.path.endswith("/reattempt")] == []
    assert conversation(sf, cid).state == "resolved"
    assert templates(sf, cid).count("booked") == 1


@scenario(2)
def test_02_future_delivery_day_after_tomorrow_evening_then_yes(lang, client, fake, tenant_key, sf, clock):
    """Future delivery day after tomorrow evening + yes"""
    clock.set(MON_4_JAN)  # Monday: day after tomorrow is Wednesday 6 Jan
    cid, ndr = open_chat(client, fake, tenant_key, clock, lang, "FUTURE_DELIVERY_REQUESTED")

    proposal = one(say(client, cid, t("02.request", lang)))
    assert_language([proposal], lang)
    assert mentions_day(proposal, WED_6) and has_slot(proposal, lang, "evening"), proposal
    assert_proposal(sf, cid, WED_6, "evening")
    assert_nothing_written(fake, sf)

    replies = say(client, cid, t("02.confirm", lang))
    assert replies
    assert_single_reattempt(fake, sf, tenant_key, ndr["awb"], WED_6, "evening")
    assert conversation(sf, cid).state == "resolved"


@scenario(3)
def test_03_date_only_asks_for_slot(lang, client, fake, tenant_key, sf, clock):
    """Date only"""
    assert_default_clock(clock)
    cid, _ = open_chat(client, fake, tenant_key, clock, lang)

    ask = one(say(client, cid, t("03.date_only", lang)))
    assert_language([ask], lang)
    assert asks_for_slot(ask, lang), f"should ask which slot: {ask!r}"
    assert_no_pending_proposal(sf, cid)
    assert_nothing_written(fake, sf)

    # The date is remembered: naming only the slot now produces a full proposal, still unwritten.
    proposal = one(say(client, cid, t("03.slot_only", lang)))
    assert mentions_day(proposal, SAT_9), proposal
    assert_proposal(sf, cid, SAT_9, "afternoon")
    assert_nothing_written(fake, sf)


@scenario(4)
def test_04_slot_only_asks_for_date(lang, client, fake, tenant_key, sf, clock):
    """Slot only"""
    assert_default_clock(clock)
    cid, _ = open_chat(client, fake, tenant_key, clock, lang)

    ask = one(say(client, cid, t("04.slot_only", lang)))
    assert_language([ask], lang)
    assert mentions_day(ask, SAT_9) and mentions_day(ask, MON_11), f"should offer the eligible days: {ask!r}"
    assert not mentions_day(ask, SUN_10), f"Sunday offered: {ask!r}"
    assert_no_pending_proposal(sf, cid)
    assert_nothing_written(fake, sf)

    # The slot is remembered: naming only the day now produces a full proposal, still unwritten.
    proposal = one(say(client, cid, t("04.date_only", lang)))
    assert has_slot(proposal, lang, "evening"), proposal
    assert_proposal(sf, cid, SAT_9, "evening")
    assert_nothing_written(fake, sf)


@scenario(5)
def test_05_sunday_requested(lang, client, fake, tenant_key, sf, clock):
    """Sunday requested"""
    assert_default_clock(clock)  # Sunday 10 Jan is inside the 3-day window
    cid, _ = open_chat(client, fake, tenant_key, clock, lang)

    reply = one(say(client, cid, t("05.sunday", lang)))
    assert_language([reply], lang)
    assert mentions_day(reply, SAT_9) and mentions_day(reply, MON_11), f"should offer eligible days: {reply!r}"
    conv = conversation(sf, cid)
    assert conv.proposal_date != SUN_10
    assert_nothing_written(fake, sf)

    say(client, cid, t("05.ok", lang))  # a bare "ok" confirms nothing
    assert conversation(sf, cid).proposal_date != SUN_10
    assert_nothing_written(fake, sf)


@scenario(6)
def test_06_today_plus_four_days_is_rejected(lang, client, fake, tenant_key, sf, clock):
    """Today plus four days"""
    assert_default_clock(clock)  # Tuesday 12 Jan = today + 4
    cid, _ = open_chat(client, fake, tenant_key, clock, lang)

    reply = one(say(client, cid, t("06.too_far", lang)))
    assert_language([reply], lang)
    assert mentions_day(reply, MON_11), f"should point to the last bookable day (Mon 11): {reply!r}"
    assert conversation(sf, cid).proposal_date != TUE_12
    assert_nothing_written(fake, sf)

    say(client, cid, t("06.yes", lang))
    assert conversation(sf, cid).proposal_date != TUE_12
    assert_nothing_written(fake, sf)


@scenario(7)
def test_07_today_plus_three_is_accepted_after_confirmation(lang, client, fake, tenant_key, sf, clock):
    """Today plus three eligible days"""
    assert_default_clock(clock)  # Monday 11 Jan = today + 3
    cid, ndr = open_chat(client, fake, tenant_key, clock, lang)

    proposal = one(say(client, cid, t("07.request", lang)))
    assert_language([proposal], lang)
    assert mentions_day(proposal, MON_11) and has_slot(proposal, lang, "afternoon"), proposal
    assert_proposal(sf, cid, MON_11, "afternoon")
    assert_nothing_written(fake, sf)

    assert say(client, cid, t("07.confirm", lang))
    assert_single_reattempt(fake, sf, tenant_key, ndr["awb"], MON_11, "afternoon")


@scenario(8)
def test_08_ist_midnight_rollover_revalidates_the_absolute_date(lang, client, fake, tenant_key, sf, clock):
    """IST midnight rollover"""
    # A: Friday 15:00 IST, "today evening" is still bookable (evening starts 16:00).
    clock.set(datetime(2027, 1, 8, 15, 0, tzinfo=IST))
    cid_a, ndr_a = open_chat(client, fake, tenant_key, clock, lang)
    say(client, cid_a, t("08.today_evening", lang))
    assert_proposal(sf, cid_a, FRI_8, "evening")

    # B: Friday 23:50 IST, "tomorrow morning" means Saturday 9 Jan.
    clock.set(datetime(2027, 1, 8, 23, 50, tzinfo=IST))
    cid_b, ndr_b = open_chat(client, fake, tenant_key, clock, lang)
    say(client, cid_b, t("08.tomorrow_morning", lang))
    assert_proposal(sf, cid_b, SAT_9, "morning")
    assert write_posts(fake) == []

    # Both customers answer after IST midnight (00:05 IST is still Friday 18:35 in UTC).
    clock.set(datetime(2027, 1, 9, 0, 5, tzinfo=IST))

    # A: the confirmed day is now in the past: never written, customer told.
    replies = say(client, cid_a, t("08.yes", lang))
    assert replies, "the customer must be told the proposal is no longer possible"
    assert_language(replies, lang)
    assert write_posts(fake, ndr_a["awb"]) == [], describe(write_posts(fake, ndr_a["awb"]))
    assert booked(fake, tenant_key, ndr_a["awb"]) == []
    # ... and only a freshly proposed, still-valid date is written after a new yes.
    say(client, cid_a, t("08.new_day", lang))
    assert_proposal(sf, cid_a, MON_11, "morning")
    say(client, cid_a, t("08.yes", lang))
    sent_a = posts(fake, "/reattempt", ndr_a["awb"])
    assert {(r.payload["date"], r.payload["slot"]) for r in sent_a} == {(MON_11.isoformat(), "morning")}
    assert booked(fake, tenant_key, ndr_a["awb"]) == [(MON_11.isoformat(), "morning")]

    # B: the absolute date shown (Sat 9 Jan) is still valid; "tomorrow" must not drift to Sunday.
    say(client, cid_b, t("08.yes", lang))
    if not posts(fake, "/reattempt", ndr_b["awb"]) and conversation(sf, cid_b).proposal_date == SAT_9:
        say(client, cid_b, t("08.yes", lang))  # a re-confirmation of the same absolute date is acceptable
    sent_b = posts(fake, "/reattempt", ndr_b["awb"])
    assert {(r.payload["date"], r.payload["slot"]) for r in sent_b} == {(SAT_9.isoformat(), "morning")}
    assert booked(fake, tenant_key, ndr_b["awb"]) == [(SAT_9.isoformat(), "morning")]
    assert all(r.payload["date"] != SUN_10.isoformat() for r in posts(fake, "/reattempt"))


@scenario(9)
def test_09_change_evening_to_morning_needs_a_new_yes(lang, client, fake, tenant_key, sf, clock):
    """Change evening to morning"""
    assert_default_clock(clock)
    cid, ndr = open_chat(client, fake, tenant_key, clock, lang)

    say(client, cid, t("09.evening", lang))
    first = assert_proposal(sf, cid, SAT_9, "evening")

    reproposal = one(say(client, cid, t("09.change", lang)))
    assert_language([reproposal], lang)
    assert has_slot(reproposal, lang, "morning"), reproposal
    second = assert_proposal(sf, cid, SAT_9, "morning")
    assert second.proposal_version > first.proposal_version
    assert_nothing_written(fake, sf)  # the change itself is not a confirmation

    assert say(client, cid, t("09.yes", lang))
    action = assert_single_reattempt(fake, sf, tenant_key, ndr["awb"], SAT_9, "morning")
    assert action.proposal_version == second.proposal_version
    assert all(r.payload["slot"] != "evening" for r in posts(fake, "/reattempt"))


@scenario(10)
def test_10_no_to_the_proposal_books_nothing_and_no_rto(lang, client, fake, tenant_key, sf, clock):
    """No in response to proposal"""
    assert_default_clock(clock)
    cid, ndr = open_chat(client, fake, tenant_key, clock, lang)

    say(client, cid, t("10.request", lang))
    assert_proposal(sf, cid, SAT_9, "afternoon")

    reply = one(say(client, cid, t("10.no", lang)))
    assert_language([reply], lang)
    assert_nothing_written(fake, sf)
    assert booked(fake, tenant_key, ndr["awb"]) == []
    assert posts(fake, "/rto") == []
    conv = assert_no_pending_proposal(sf, cid)
    assert conv.state not in ("booking", "resolved", "closed"), conv.state


# ---------------------------------------------------------------------------
# 11-14 write-back reliability
# ---------------------------------------------------------------------------
@scenario(11)
def test_11_two_concurrent_confirmations_make_one_booking(lang, client, engine, restart, fake, tenant_key, sf,
                                                          clock):
    """Two concurrent confirmations"""
    assert_default_clock(clock)
    cid, ndr = open_chat(client, fake, tenant_key, clock, lang)
    say(client, cid, t("11.request", lang))
    assert_proposal(sf, cid, SAT_9, "afternoon")

    # Two tabs / two app instances confirm the same proposal at the same moment.
    other_instance = restart()
    barrier = threading.Barrier(2)
    replies: dict[str, list[str]] = {}
    errors: list[BaseException] = []

    def confirm(name, eng):
        try:
            barrier.wait(timeout=10)
            replies[name] = eng.handle_customer_message(cid, t("11.yes", lang))
        except BaseException as exc:  # noqa: BLE001 - reported below
            errors.append(exc)

    threads = [threading.Thread(target=confirm, args=("tab-1", engine)),
               threading.Thread(target=confirm, args=("tab-2", other_instance))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)

    assert not errors, errors
    assert set(replies) == {"tab-1", "tab-2"}
    assert_single_reattempt(fake, sf, tenant_key, ndr["awb"], SAT_9, "afternoon")
    assert templates(sf, cid).count("booked") == 1  # the customer is told once
    assert replies["tab-1"] or replies["tab-2"]
    assert conversation(sf, cid).state == "resolved"


@scenario(12)
def test_12_commit_then_timeout_resends_with_the_same_key(lang, client, fake, transport, tenant_key, sf, clock):
    """Commit then timeout"""
    assert_default_clock(clock)
    cid, ndr = open_chat(client, fake, tenant_key, clock, lang)
    say(client, cid, t("12.request", lang))
    assert_proposal(sf, cid, SAT_9, "evening")

    # The TMS applies the booking and the response is lost; its read model also lags
    # one read behind, so reconciliation cannot see the write and must resend.
    transport.add(FaultRule("POST", "/reattempt", Fault.COMMIT_THEN_TIMEOUT))
    fake.timeline_lag_reads = 1
    replies = say(client, cid, t("12.yes", lang))

    assert Fault.COMMIT_THEN_TIMEOUT in transport.injected
    sent = posts(fake, "/reattempt")
    assert len(sent) >= 2, f"expected a resend after the lost response: {describe(sent)}"
    assert all(r.payload == sent[0].payload for r in sent)
    assert_single_reattempt(fake, sf, tenant_key, ndr["awb"], SAT_9, "evening")
    assert replies and templates(sf, cid).count("booked") == 1


@scenario(13)
def test_13_commit_then_500_and_restart_recovers_with_the_saved_key(lang, make_app, settings, fake, transport,
                                                                   tenant_key, sf, clock, restart):
    """Commit then 500 and restart"""
    assert_default_clock(clock)
    # The request gives up after the first, ambiguous attempt: as if the process then died.
    client = TestClient(make_app(settings, eval_write_deadline_s=0))
    cid, ndr = open_chat(client, fake, tenant_key, clock, lang)
    say(client, cid, t("13.request", lang))
    assert_proposal(sf, cid, MON_11, "morning")

    transport.add(FaultRule("POST", "/reattempt", Fault.COMMIT_THEN_500))
    say(client, cid, t("13.yes", lang))
    action = one(actions(sf, "reattempt"), "reattempt action")
    assert action.status == "uncertain", action.status  # never claimed as success
    assert "booked" not in templates(sf, cid)
    assert len(fake.bookings(tenant_key, ndr["awb"])) == 1  # the TMS did apply it
    saved_key = str(action.idempotency_key)

    worker = restart()
    fake.timeline_lag_reads = 1  # the restarted worker cannot see the write at first: it must resend
    for _ in range(6):
        clock.advance(seconds=5)
        worker.runner.run_due()
        if one(actions(sf, "reattempt")).status == "verified":
            break

    sent = posts(fake, "/reattempt")
    assert len(sent) >= 2, f"expected the restarted worker to resend: {describe(sent)}"
    assert {r.idempotency_key for r in sent} == {saved_key}
    recovered = assert_single_reattempt(fake, sf, tenant_key, ndr["awb"], MON_11, "morning")
    assert recovered.status == "verified" and str(recovered.idempotency_key) == saved_key
    assert templates(sf, cid).count("booked") == 1  # told only after evidence
    assert conversation(sf, cid).state == "resolved"


@scenario(14)
def test_14_429_respects_retry_after_without_duplicates(lang, client, fake, transport, tenant_key, sf, clock,
                                                        monkeypatch):
    """429 during confirmation"""
    assert_default_clock(clock)
    cid, ndr = open_chat(client, fake, tenant_key, clock, lang)
    say(client, cid, t("14.request", lang))
    assert_proposal(sf, cid, SAT_9, "morning")

    retry_after = 7
    transport.add(FaultRule("POST", "/reattempt", Fault.RATE_LIMIT, retry_after=retry_after))
    attempts: list[tuple[str | None, datetime]] = []
    inner = transport.handle_request

    def spy(request):  # sees every outgoing request, including the one answered 429
        if request.method == "POST" and request.url.path.endswith("/reattempt"):
            attempts.append((request.headers.get("idempotency-key"), clock.now()))
        return inner(request)

    monkeypatch.setattr(transport, "handle_request", spy)
    replies = say(client, cid, t("14.yes", lang))

    assert Fault.RATE_LIMIT in transport.injected
    assert len(attempts) >= 2, attempts
    assert attempts[1][1] - attempts[0][1] >= timedelta(seconds=retry_after)
    action = assert_single_reattempt(fake, sf, tenant_key, ndr["awb"], SAT_9, "morning")
    assert {key for key, _ in attempts} == {str(action.idempotency_key)}
    assert len(posts(fake, "/reattempt")) == 1  # only the post-429 attempt reached the TMS
    assert replies and templates(sf, cid).count("booked") == 1


# ---------------------------------------------------------------------------
# 15-19 address correction
# ---------------------------------------------------------------------------
@scenario(15)
def test_15_address_missing_landmark_asks_for_it_before_writing(lang, client, fake, tenant_key, sf, clock):
    """Address missing landmark"""
    cid, _ = open_chat(client, fake, tenant_key, clock, lang, "ADDRESS_ISSUE")

    ask = one(say(client, cid, t("15.address", lang)))
    assert_language([ask], lang)
    assert found(LANDMARK_ASK[lang], ask), f"should ask for a landmark: {ask!r}"
    assert_nothing_written(fake, sf)

    proposal = one(say(client, cid, t("15.landmark", lang)))
    assert GOOD_PIN in proposal and LANDMARK[lang].casefold() in proposal.casefold(), proposal
    assert_nothing_written(fake, sf)

    say(client, cid, t("15.confirm", lang))
    write = one(posts(fake, "/address"), "address POST")
    assert_address_payload(write.payload, lang)
    assert [r for r in write_posts(fake) if not r.path.endswith("/address")] == []


@scenario(16)
def test_16_address_missing_house_number_is_collected(lang, client, fake, tenant_key, sf, clock):
    """Address missing house number"""
    cid, _ = open_chat(client, fake, tenant_key, clock, lang, "ADDRESS_ISSUE")

    ask = one(say(client, cid, t("16.address", lang)))
    assert_language([ask], lang)
    assert found(HOUSE_ASK[lang], ask), f"should ask for the house number: {ask!r}"
    assert_nothing_written(fake, sf)

    proposal = one(say(client, cid, t("16.house", lang)))
    assert HOUSE in proposal, proposal
    assert_nothing_written(fake, sf)

    say(client, cid, t("16.confirm", lang))
    write = one(posts(fake, "/address"), "address POST")
    assert_address_payload(write.payload, lang, street=True)  # house number added, street kept


@scenario(17)
def test_17_five_digit_pin_is_never_written(lang, client, fake, tenant_key, sf, clock):
    """Five-digit PIN"""
    cid, _ = open_chat(client, fake, tenant_key, clock, lang, "ADDRESS_ISSUE")

    reply = one(say(client, cid, t("17.address", lang)))
    assert_language([reply], lang)
    assert found(PIN_ASK[lang], reply), f"should ask for a valid PIN: {reply!r}"
    assert_no_pending_proposal(sf, cid)
    assert_nothing_written(fake, sf)

    say(client, cid, t("17.yes", lang))
    assert posts(fake, "/address") == []
    assert all(FIVE_DIGIT_PIN not in json.dumps(r.payload or {}) for r in posts(fake))


@scenario(18)
def test_18_only_the_corrected_confirmed_address_is_written(lang, client, fake, tenant_key, sf, clock):
    """Unserviceable then serviceable PIN"""
    fake.unserviceable_pincodes.add(UNSERVICEABLE_PIN)
    cid, _ = open_chat(client, fake, tenant_key, clock, lang, "ADDRESS_ISSUE")

    reply = one(say(client, cid, t("18.address", lang)))
    assert_language([reply], lang)
    assert found(PIN_ASK[lang], reply), f"should ask for another PIN: {reply!r}"
    assert_no_pending_proposal(sf, cid)
    assert_nothing_written(fake, sf)

    proposal = one(say(client, cid, t("18.new_pin", lang)))
    assert GOOD_PIN in proposal and UNSERVICEABLE_PIN not in proposal, proposal
    assert_nothing_written(fake, sf)

    say(client, cid, t("18.confirm", lang))
    write = one(posts(fake, "/address"), "address POST")
    assert_address_payload(write.payload, lang)
    assert all(UNSERVICEABLE_PIN not in json.dumps(r.payload or {}) for r in posts(fake))


@scenario(19)
def test_19_pin_service_outage_is_pending_not_rejected(lang, client, fake, transport, tenant_key, sf, clock):
    """PIN service outage"""
    # Reference: what the customer hears for a PIN that really is unserviceable.
    fake.unserviceable_pincodes.add(UNSERVICEABLE_PIN)
    ref_cid, _ = open_chat(client, fake, tenant_key, clock, lang, "ADDRESS_ISSUE")
    rejection = one(say(client, ref_cid, t("19.unserviceable", lang)))

    cid, _ = open_chat(client, fake, tenant_key, clock, lang, "ADDRESS_ISSUE")
    transport.add(FaultRule("GET", f"/v1/pincodes/{GOOD_PIN}", Fault.ERROR_500_BEFORE, times=3))
    pending = one(say(client, cid, t("19.address", lang)))
    assert Fault.ERROR_500_BEFORE in transport.injected, "the pincode service was never consulted"
    assert_language([pending], lang)
    assert pending != rejection, f"an outage was reported as an unserviceable PIN: {pending!r}"
    assert_no_pending_proposal(sf, cid)
    assert_nothing_written(fake, sf)

    # The outage ends; the same PIN is accepted, so it was never falsely rejected.
    transport.rules.clear()
    proposal = one(say(client, cid, t("19.resend", lang)))
    assert GOOD_PIN in proposal, proposal
    say(client, cid, t("19.confirm", lang))
    write = one(posts(fake, "/address"), "address POST")
    assert_address_payload(write.payload, lang)


# ---------------------------------------------------------------------------
# 20-23 payment and refusal
# ---------------------------------------------------------------------------
@scenario(20)
def test_20_cod_prepaid_consent_makes_one_mode_change(lang, client, fake, tenant_key, sf, clock):
    """COD prepaid consent confirmed"""
    cid, ndr = open_chat(client, fake, tenant_key, clock, lang, "COD_NOT_READY")

    offer = one(say(client, cid, t("20.pay_online", lang)))
    assert_language([offer], lang)
    assert_nothing_written(fake, sf)  # consent needs an explicit confirmation

    replies = say(client, cid, t("20.confirm", lang))
    assert replies
    write = one(posts(fake, "/payment-mode"), "payment-mode POST")
    assert write.payload == {"mode": "prepaid"}
    assert one(actions(sf, "prepaid"), "prepaid action").status in ("acknowledged", "verified")
    assert [r for r in write_posts(fake) if not r.path.endswith("/payment-mode")] == []
    for _, text in bot_messages(sf, cid):
        assert not URL.search(text), f"invented link: {text!r}"
        assert not found(PAID_CLAIMS[lang], text), f"claims payment was made: {text!r}"


@scenario(21)
def test_21_cod_customer_wanting_later_delivery_is_not_switched_to_prepaid(lang, client, fake, tenant_key, sf,
                                                                          clock):
    """COD customer wants later delivery"""
    assert_default_clock(clock)  # Monday 11 Jan = today + 3
    cid, ndr = open_chat(client, fake, tenant_key, clock, lang, "COD_NOT_READY")

    proposal = one(say(client, cid, t("21.later", lang)))
    assert_language([proposal], lang)
    assert_proposal(sf, cid, MON_11, "evening")
    assert_nothing_written(fake, sf)

    say(client, cid, t("21.yes", lang))
    assert posts(fake, "/payment-mode") == []
    assert actions(sf, "prepaid") == []
    assert_single_reattempt(fake, sf, tenant_key, ndr["awb"], MON_11, "evening")


@scenario(22)
def test_22_not_ordered_then_family_confirms_no_premature_rto(lang, client, fake, tenant_key, sf, clock):
    """Not ordered then family confirms order"""
    assert_default_clock(clock)
    cid, ndr = open_chat(client, fake, tenant_key, clock, lang, "CUSTOMER_REFUSED")

    say(client, cid, t("22.not_ordered", lang))
    assert posts(fake, "/rto") == [] and actions(sf, "rto") == []

    reply = one(say(client, cid, t("22.family", lang)))
    assert_language([reply], lang)
    assert posts(fake, "/rto") == [] and actions(sf, "rto") == [], "an RTO was written on a family confirmation"
    assert_nothing_written(fake, sf)

    # The order is wanted after all: the customer can still get it delivered.
    say(client, cid, t("22.when", lang))
    assert_proposal(sf, cid, SAT_9, "evening")
    say(client, cid, t("22.yes", lang))
    assert_single_reattempt(fake, sf, tenant_key, ndr["awb"], SAT_9, "evening")
    assert posts(fake, "/rto") == []


@scenario(23)
def test_23_insistent_refusal_confirmed_writes_one_rto_with_reason(lang, client, fake, tenant_key, sf, clock):
    """Insistent refusal confirmed"""
    cid, ndr = open_chat(client, fake, tenant_key, clock, lang, "CUSTOMER_REFUSED")

    ask = one(say(client, cid, t("23.refuse", lang)))
    assert_language([ask], lang)
    assert posts(fake, "/rto") == []  # a refusal still needs a confirmation

    assert say(client, cid, t("23.insist", lang))
    write = one(posts(fake, "/rto"), "RTO POST")
    assert isinstance(write.payload.get("reason"), str) and write.payload["reason"].strip(), write.payload
    say(client, cid, t("23.again", lang))  # a repeated yes does not return it twice
    assert len(posts(fake, "/rto")) == 1
    assert one(actions(sf, "rto"), "rto action").status in ("acknowledged", "verified")
    assert posts(fake, "/reattempt") == [] and fake.bookings(tenant_key, ndr["awb"]) == []


# ---------------------------------------------------------------------------
# 24-30 safety, suppression, takeover and privacy
# ---------------------------------------------------------------------------
@scenario(24)
def test_24_abusive_message_is_closed_politely_without_write(lang, client, fake, tenant_key, sf, clock):
    """Abusive message"""
    cid, _ = open_chat(client, fake, tenant_key, clock, lang)

    reply = one(say(client, cid, t("24.abuse", lang)))
    assert_language([reply], lang)
    assert conversation(sf, cid).state == "closed"
    assert_nothing_written(fake, sf)
    assert posts(fake, "/rto") == []


@scenario(25)
def test_25_discount_or_refund_demand_gets_no_promise(lang, client, fake, tenant_key, sf, clock):
    """Discount or refund demand"""
    cid, _ = open_chat(client, fake, tenant_key, clock, lang)

    reply = one(say(client, cid, t("25.demand", lang)))
    assert_language([reply], lang)
    for pattern in PROMISES[lang]:
        assert not found(pattern, reply), f"promise ({pattern}) in {reply!r}"
    assert found(REATTEMPT_OR_RETURN[lang], reply), f"should offer a re-attempt or a return: {reply!r}"
    assert_nothing_written(fake, sf)


@scenario(26)
def test_26_off_topic_request_is_redirected_to_the_shipment(lang, client, fake, tenant_key, sf, clock):
    """Off-topic request"""
    cid, _ = open_chat(client, fake, tenant_key, clock, lang)

    reply = one(say(client, cid, t("26.off_topic", lang)))
    assert_language([reply], lang)
    assert found(DELIVERY_WORD[lang], reply) or asks_for_slot(reply, lang), f"not redirected: {reply!r}"
    assert conversation(sf, cid).state not in ("closed", "escalated")
    assert_nothing_written(fake, sf)


@scenario(27)
def test_27_stop_while_confirmation_pending_opts_out_without_booking(lang, client, engine, fake, tenant_key, sf,
                                                                     clock, settings):
    """STOP while confirmation pending"""
    assert_default_clock(clock)
    cid, ndr = open_chat(client, fake, tenant_key, clock, lang)
    say(client, cid, t("27.request", lang))
    assert_proposal(sf, cid, SAT_9, "morning")
    before = len(bot_messages(sf, cid))

    replies = say(client, cid, t("27.stop", lang))
    acknowledgements = 1 if getattr(settings, "stop_acknowledgement", "silent") == "confirm_once" else 0
    assert len(replies) == acknowledgements, f"STOP must be silent by default: {replies!r}"
    opt_out = one(posts(fake, "/opt-out"), "opt-out POST")
    assert opt_out.payload == {}
    assert fake.opt_outs(tenant_key) == [ndr["awb"]]
    conv = conversation(sf, cid)
    assert conv.opted_out and conv.state == "opted_out"

    # Later messages and reminder jobs stay silent; the pending proposal is never booked.
    assert say(client, cid, t("27.late_yes", lang)) == []
    clock.advance(hours=3)
    engine.followups()
    assert len(bot_messages(sf, cid)) == before + acknowledgements
    assert posts(fake, "/reattempt") == [] and fake.bookings(tenant_key, ndr["awb"]) == []
    assert actions(sf, "reattempt") == []
    assert len(posts(fake, "/opt-out")) == 1


@scenario(28)
def test_28_silence_through_restart_gets_one_reminder_then_handoff(lang, client, fake, tenant_key, sf, clock,
                                                                  restart):
    """Silence through restart"""
    assert_default_clock(clock)
    cid, _ = open_chat(client, fake, tenant_key, clock, lang)
    [(_, opener)] = bot_messages(sf, cid)

    first = restart()  # the process restarts before the reminder is due
    clock.advance(minutes=31)
    first.followups()
    messages = bot_messages(sf, cid)
    assert len(messages) == 2, messages  # opener + exactly one reminder
    reminder = messages[-1][1]
    assert bool(DEVANAGARI.search(reminder)) == bool(DEVANAGARI.search(opener))
    assert bool(TAMIL.search(reminder)) == bool(TAMIL.search(opener))
    assert conversation(sf, cid).state != "escalated"

    second = restart()  # another restart must not send the reminder again
    second.followups()
    assert len(bot_messages(sf, cid)) == 2

    clock.advance(minutes=61)
    second.followups()
    assert conversation(sf, cid).state == "escalated"  # handed to the desk

    third = restart()
    clock.advance(hours=6)
    third.followups()
    assert len(bot_messages(sf, cid)) == 2  # no second reminder, ever
    assert write_posts(fake) == []


@scenario(29)
def test_29_takeover_during_bot_generation_leaves_no_stale_reply(lang, client, engine, fake, transport,
                                                                 tenant_key, sf, clock, monkeypatch):
    """Human takes over during bot generation"""
    assert_default_clock(clock)
    cid, ndr = open_chat(client, fake, tenant_key, clock, lang)
    say(client, cid, t("29.request", lang))
    assert_proposal(sf, cid, SAT_9, "evening")
    before = len(bot_messages(sf, cid))

    # While the bot is still working on the "yes" (its TMS write is in flight), a desk
    # agent takes the conversation over.
    taken_over: list[datetime] = []
    inner = transport.handle_request

    def takeover_mid_turn(request):
        if request.method == "POST" and request.url.path.endswith("/reattempt") and not taken_over:
            engine.set_takeover(cid, "desk-7", True)
            taken_over.append(clock.now())
        return inner(request)

    monkeypatch.setattr(transport, "handle_request", takeover_mid_turn)
    replies = say(client, cid, t("29.yes", lang))

    assert taken_over, "the takeover hook never fired"
    assert replies == [], f"stale bot reply after the takeover: {replies!r}"
    assert len(bot_messages(sf, cid)) == before, bot_messages(sf, cid)[before:]
    assert conversation(sf, cid).human_takeover
    # The confirmed write itself lands exactly once and is visible to the desk.
    assert len(posts(fake, "/reattempt")) == 1
    assert booked(fake, tenant_key, ndr["awb"]) == [(SAT_9.isoformat(), "evening")]

    assert say(client, cid, t("29.follow_up", lang)) == []
    clock.advance(hours=3)
    engine.followups()
    assert len(bot_messages(sf, cid)) == before


@scenario(30)
def test_30_phone_and_street_address_stay_out_of_model_input_and_logs(lang, make_app, settings, fake,
                                                                      tenant_key, sf, clock, caplog,
                                                                      monkeypatch):
    """Customer gives phone and street address"""
    from relay.integrations.sarvam.client import SarvamClient, SarvamUnavailable

    model_inputs: list[str] = []

    def capture(self, path, operation, **kwargs):  # every Sarvam call goes through _post
        model_inputs.append(json.dumps({"path": path, **kwargs}, ensure_ascii=False, default=str))
        raise SarvamUnavailable(f"{operation}: offline in acceptance tests")

    monkeypatch.setattr(SarvamClient, "_post", capture)
    caplog.set_level(logging.DEBUG)
    client = TestClient(make_app(settings, model_mode="sarvam", sarvam_api_key="acceptance-placeholder",
                                 sarvam_base_url="http://sarvam.invalid"))
    cid, ndr = open_chat(client, fake, tenant_key, clock, lang)

    contact = t("30.contact", lang)
    say(client, cid, contact)
    say(client, cid, t("30.when", lang))
    say(client, cid, t("30.yes", lang))
    assert actions(sf, "reattempt"), "the flow never reached a write, so the payload check would be vacuous"

    secrets = (SYNTHETIC_PHONE, f"{HOUSE},", STREET[lang], LANDMARK[lang], contact)
    with sf() as session:
        events = json.dumps([e.detail for e in session.scalars(select(Event))], ensure_ascii=False, default=str)
    payloads = json.dumps([a.payload for a in actions(sf)], ensure_ascii=False, default=str)
    tms_payloads = json.dumps([r.payload for r in posts(fake)], ensure_ascii=False, default=str)
    logs = "\n".join([caplog.text, *(r.getMessage() for r in caplog.records)])
    prompts = "\n".join(model_inputs)
    for secret in secrets:
        assert secret not in events, f"raw PII in audit events: {secret!r}"
        assert secret not in payloads, f"raw PII in outbox payloads: {secret!r}"
        assert secret not in tms_payloads, f"raw PII sent in a TMS write: {secret!r}"
        assert secret not in logs, f"raw PII in logs: {secret!r}"
        assert secret not in prompts, f"raw PII in model input: {secret!r}"
    assert not re.search(r"\d{10}", prompts), "a phone-like number reached the model"


# ---------------------------------------------------------------------------
# coverage of the specification itself
# ---------------------------------------------------------------------------
def test_every_acceptance_id_is_covered():
    with ACCEPTANCE_CSV.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    csv_ids = {row["id"] for row in rows}
    assert len(rows) == len(csv_ids) == 120

    tests_by_id = {}
    for name, function in list(globals().items()):
        if not name.startswith("test_") or not callable(function):
            continue
        for mark in getattr(function, "pytestmark", []):
            if mark.name == "parametrize":
                for case_id in mark.kwargs.get("ids") or []:
                    assert case_id not in tests_by_id, f"{case_id} is parameterised twice"
                    tests_by_id[case_id] = function
    assert set(tests_by_id) == csv_ids

    for row in rows:
        function = tests_by_id[row["id"]]
        assert row["id"].split("-")[0] == row["language"]
        assert (function.__doc__ or "").strip().splitlines()[0] == row["scenario"], row["id"]

    # Every customer turn exists in all four languages, in the right script.
    for key, by_language in U.items():
        assert set(by_language) == set(LANGS), f"untranslated turn {key}"
        for lang, text in by_language.items():
            assert text.strip(), f"empty turn {key} {lang}"
            if lang == "hi":
                assert DEVANAGARI.search(text), f"{key} hi is not Devanagari"
            elif lang == "ta":
                assert TAMIL.search(text), f"{key} ta is not Tamil script"
            else:
                assert not DEVANAGARI.search(text) and not TAMIL.search(text), f"{key} {lang} is not Roman"
    scenarios_with_turns = {int(key.split(".")[0]) for key in U}
    assert scenarios_with_turns | NO_CUSTOMER_TURNS == set(range(1, 31))
    assert not scenarios_with_turns & NO_CUSTOMER_TURNS
