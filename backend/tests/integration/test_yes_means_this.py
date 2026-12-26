"""A "yes" only ever agrees to the change Relay's last message named."""

from __future__ import annotations

from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from relay.api.app import create_app
from relay.conversation import languages
from relay.conversation.templates import render
from relay.core.clock import IST, FrozenClock
from relay.db.models import Action, Event
from tests.support.factories import practice_chat, say, seed_ndr, start

ADDRESS = "Flat 9, Lake Road, near Water tank, Hyderabad 500034"
OPEN = {
    # how each change gets proposed, and words from its question
    "reattempt": ("CUSTOMER_NOT_REACHABLE", "monday evening", "11 Jan"),
    "address": ("ADDRESS_ISSUE", ADDRESS, "Lake Road"),
    "prepaid": ("COD_NOT_READY", "yes, I will pay online", ""),
    "rto": ("CUSTOMER_REFUSED", "send it back", ""),
}


def _written(sf):
    with sf() as session:
        return [(a.kind, a.payload) for a in session.scalars(select(Action).order_by(Action.created_at))]


@pytest.mark.parametrize("kind", OPEN)
def test_yes_after_a_card_number_warning_changes_nothing(client, fake, tenant_key, sf, kind):
    reason, words, named = OPEN[kind]
    ndr = seed_ndr(fake, tenant_key, reason=reason, language="en")
    conv_id, _ = start(client, tenant_key, ndr["awb"])
    [question] = say(client, conv_id, words)
    [warning] = say(client, conv_id, "my card is 4111 1111 1111 1111")
    assert "card numbers" in warning
    again = say(client, conv_id, "yes")
    assert _written(sf) == []
    assert named in again[-1] and again[-1] != warning  # Relay names the change again
    say(client, conv_id, "yes")
    assert [k for k, _ in _written(sf)] == [kind]


@pytest.mark.parametrize(("day", "word"), [("wednesday", "tomorrow"), ("wednesday", "kal"), ("बुधवार", "कल")])
def test_yes_to_which_day_never_books_the_earlier_proposal(client, fake, tenant_key, sf, clock, day, word):
    clock.set(datetime(2027, 1, 11, 0, 30, tzinfo=IST))  # just after midnight, Monday
    ndr = seed_ndr(fake, tenant_key)
    conv_id, _ = start(client, tenant_key, ndr["awb"])
    say(client, conv_id, f"{day} evening")
    [which] = say(client, conv_id, word)
    assert "11" in which and "12" in which
    say(client, conv_id, "yes")
    assert _written(sf) == []
    [proposal] = say(client, conv_id, "12 january")
    assert "12" in proposal  # the evening they chose earlier still holds
    say(client, conv_id, "yes")
    [(_, payload)] = _written(sf)
    assert (payload["date"], payload["slot"]) == ("2027-01-12", "evening")


@pytest.mark.parametrize("language", languages.supported())
def test_which_day_offers_exactly_the_two_days_it_names(settings, sf, language, fake, transport):
    now = datetime(2027, 1, 11, 0, 30, tzinfo=IST)
    clock = fake.clock = FrozenClock(now)
    app = create_app(settings, session_factory=sf, clock=clock, public_demo=True, tms_transport=transport)
    _, _, _, send = practice_chat(TestClient(app), "CUSTOMER_NOT_REACHABLE", language)
    word = {"en": "tomorrow", "hinglish": "kal", "hi": "कल", "ta": "நாளை"}.get(language)
    word = word or languages.pack(language).understand["tomorrow"][0]
    asked = send(word)
    expected = render("clarify_kal", asked["language"], now, today=now.date(), tomorrow=now.date().replace(day=12))
    assert asked["messages"][-1]["text"] == expected
    assert len(asked["choices"]) == 2
    picked = send(asked["choices"][1]["text"])
    assert len(picked["choices"]) == 3 and picked["language"] == asked["language"]


@pytest.mark.parametrize(
    ("language", "asks", "agrees"),
    [("en", "monday evening", "yes, flat no 14, 2nd floor"), ("hinglish", "monday shaam", "haan, doosri manzil pe"), ("ta", "திங்கள் சாயங்காலம்", "ஆமா, பிளாட் 14")],
)
def test_a_yes_with_the_own_door_books_and_the_desk_sees_the_door(client, fake, tenant_key, sf, language, asks, agrees):
    ndr = seed_ndr(fake, tenant_key, reason="CUSTOMER_NOT_REACHABLE", language=language)
    conv_id, _ = start(client, tenant_key, ndr["awb"])
    say(client, conv_id, asks)
    say(client, conv_id, agrees)
    assert [k for k, _ in _written(sf)] == ["reattempt"]
    with sf() as session:
        assert len(session.scalars(select(Event).where(Event.kind == "customer.note")).all()) == 1


@pytest.mark.parametrize("agrees", ["haan, papa ke ghar bhej do", "yes, deliver it to my brother's house", "yes, will he be on time", "yes, I need time"])
def test_a_yes_that_names_another_house_or_a_doubt_books_nothing(client, fake, tenant_key, sf, agrees):
    ndr = seed_ndr(fake, tenant_key, reason="CUSTOMER_NOT_REACHABLE", language="en")
    conv_id, _ = start(client, tenant_key, ndr["awb"])
    say(client, conv_id, "monday evening")
    say(client, conv_id, agrees)
    assert _written(sf) == []
