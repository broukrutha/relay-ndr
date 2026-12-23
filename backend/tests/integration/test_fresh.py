import pytest
from sqlalchemy import select

from relay.db.models import Action
from tests.support.factories import say, seed_ndr, start


@pytest.mark.parametrize(
    "words",
    [
        "yes, but only if delivery is free",
        "yes if you can guarantee 7pm",
        "yes wait, don't book",
        "yes, but first tell me the exact time",
        "ok, hold on",
        "yes, actually no",
        "yes unless it rains",
        "yes?",
        "yesterday",
        "ok but call me first",
        "haan lekin abhi mat karo",
        "हाँ पर अभी बुक मत करो",
        "சரி ஆனால் இப்போது வேண்டாம்",
        "haan agar free hai toh",
        "हाँ अगर फ्री है तो",
        "ஆம், ஆனால் இலவசம் என்றால் மட்டும்",
        "okay, can I change address first?",
        "yes but I changed my mind",
    ],
)
def test_mixed_confirmation_never_books(client, fake, tenant_key, sf, words):
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key)["awb"])
    say(client, cid, "monday evening")
    say(client, cid, words)
    with sf() as db:
        assert not db.scalar(select(Action.kind)), words


@pytest.mark.parametrize(
    "words",
    ["ok one sec", "yes, give me a minute", "haan ek minute", "हाँ एक मिनट", "சரி ஒரு நிமிடம்", "yes？"],
)
@pytest.mark.parametrize(
    "reason,proposal",
    [
        ("CUSTOMER_REFUSED", "send it back"),
        ("CUSTOMER_NOT_REACHABLE", "Monday evening"),
        ("ADDRESS_ISSUE", "Flat 9, Lake Road, near Water tank, Hyderabad 500034"),
        ("COD_NOT_READY", "yes I will pay online"),
    ],
)
def test_pause_is_not_consent(client, fake, tenant_key, sf, words, reason, proposal):
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, reason=reason)["awb"])
    assert say(client, cid, proposal)
    say(client, cid, words)
    with sf() as db:
        assert db.scalar(select(Action.kind)) is None


@pytest.mark.parametrize("answer", ["yes", "haan", "हाँ", "ஆம்"])
def test_short_answers_can_still_confirm(client, fake, tenant_key, answer):
    awb = seed_ndr(fake, tenant_key)["awb"]
    cid, _ = start(client, tenant_key, awb)
    say(client, cid, "Monday evening")
    say(client, cid, answer)
    assert len(fake.bookings(tenant_key, awb)) == 1
