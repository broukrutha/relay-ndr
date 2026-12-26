"""While Relay collects an address, people also say other things. "I was at home,
nobody came" is no landmark, and "Monday, 11 January" is no house number."""

from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import select

from relay.conversation import languages, templates
from relay.conversation.engine import last_said
from relay.db.models import Conversation, Event
from relay.ops import metrics
from tests.integration.test_open_slots import NOBODY_CAME
from tests.support.factories import seed_ndr

ADDRESS = "Flat 12, Rose Apartments, MG Road 560001"


def on_monday(language: str) -> str:
    """The day as Relay writes it. In Hinglish that is English, which would change the language."""
    return "somvar 11 tarikh ko" if language == "hinglish" else templates.format_date(date(2027, 1, 11), language, date(2027, 1, 8))


@pytest.fixture
def chat(engine, fake, tenant_key, sf):
    def open_chat(language="en", reason="ADDRESS_ISSUE"):
        ndr = seed_ndr(fake, tenant_key, language=language, reason=reason, remark="house number missing")
        cid, _ = engine.start_conversation(tenant_key, ndr["awb"], channel="chat")

        def say(*texts):
            for text in texts:
                replies = engine.handle_customer_message(cid, text)
            with sf() as session:
                conv = session.get(Conversation, cid)
                sealed = (conv.draft or {}).get("sealed")
                fields = engine.vault.decrypt_json(sealed) if sealed else {}
                return conv, last_said(session, cid), {k: v for k, v in fields.items() if k in ("line1", "street", "landmark")}, " ".join(replies)

        return say

    return open_chat


@pytest.mark.parametrize("language", languages.supported())
@pytest.mark.parametrize("given", [(), (ADDRESS,)])
def test_nobody_came_is_heard_and_is_no_part_of_the_address(chat, sf, language, given):
    say = chat(language)
    _, asked, before, _ = say(*given) if given else (None, None, {}, None)
    conv, asks, fields, reply = say(NOBODY_CAME[language])
    assert fields == before
    assert conv.state in ("opened", "collecting") and asks == ("landmark" if given else "address"), reply
    with sf() as session:  # the desk sees that the customer contradicts the courier
        assert session.scalars(select(Event.kind).where(Event.kind == metrics.DISPUTED)).all() == [metrics.DISPUTED]


@pytest.mark.parametrize("language", languages.supported())
def test_a_day_is_no_house_number(chat, language):
    say = chat(language)
    _, _, before, _ = say(ADDRESS)
    assert before["line1"].startswith("Flat 12")
    _, asks, fields, reply = say(on_monday(language))
    assert fields == before and asks == "landmark", reply


@pytest.mark.parametrize("text", ["Monday 11 January", "tomorrow 5 pm", "11 Jan evening", "kal shaam 6 baje", "after 6 pm tomorrow", "send it on tuesday the 12th morning", "can you come on monday 11 jan", "11 tariku udayam"])
def test_a_time_leaves_the_address_as_it_is(chat, text):
    say = chat()
    _, _, before, _ = say(ADDRESS)
    assert say(text)[2] == before


@pytest.mark.parametrize("language", languages.supported())
def test_a_day_is_heard_and_the_question_is_never_repeated_word_for_word(chat, language):
    """Named again and again, it goes to a person instead of round in circles."""
    say, day = chat(language), on_monday(language)
    say(ADDRESS)
    replies = [say(day)[3] for _ in range(4)]
    assert replies[0].startswith(templates.texts(language)["heard"])
    assert len(set(replies[:2])) == 2 and replies[1] != replies[2]
    assert replies[3] == templates.texts(language)["handoff"]


@pytest.mark.parametrize("text", ["11/1", "9", "12 Morning Star Apartments", "26 January Road", "2nd floor, 14 Monday Market Street", "7 PM Colony", "Flat 3, deliver tomorrow evening"])
def test_a_house_number_that_looks_like_a_time_is_kept(chat, text):
    fields = chat()(text)[2]
    assert any(c.isdigit() for c in fields.get("line1", "")), fields


def test_at_home_beside_a_landmark_still_gives_the_landmark(chat):
    say = chat()
    say(ADDRESS)
    assert "Star Bakery" in say("near Star Bakery, I was at home, nobody came")[2].get("landmark", "")


def test_a_day_after_a_change_of_place_books_that_day(chat):
    """The address was no problem before, and none has been given since."""
    say = chat(reason="CUSTOMER_NOT_REACHABLE")
    assert say("deliver to another address")[0].workflow == "address"
    conv, asks, _, reply = say("Monday 11 January morning at home then")
    assert conv.workflow == "reattempt" and asks == "propose", reply


@pytest.mark.parametrize(
    ("language", "talk"),
    [
        ("en", "i shifted house"), ("en", "we have moved"), ("en", "I have a new address now"), ("en", "yes the old one is wrong"),
        ("hinglish", "ghar badal liya hai humne"), ("hinglish", "hum shift ho gaye"), ("hinglish", "address purana hai"),
        ("hi", "हमने घर बदल लिया है"), ("hi", "पता बदल गया है"), ("hi", "वो पुराना पता है"),
        ("ta", "முகவரி மாறிடுச்சு"), ("ta", "நாங்க வீடு மாறிட்டோம்"), ("ta", "அது பழைய அட்ரஸ்"), ("ta", "adhu pazhaya address"),
        ("te", "మేము ఇల్లు మారాము"), ("te", "మా అడ్రస్ మారింది"), ("kn", "ನಾವು ಮನೆ ಬದಲಾಯಿಸಿದ್ದೇವೆ"), ("kn", "ವಿಳಾಸ ಬದಲಾಗಿದೆ"), ("ml", "ഞങ്ങൾ വീട് മാറി"), ("ml", "വിലാസം മാറി"),
        ("mr", "आम्ही घर बदललं आहे"), ("mr", "पत्ता बदलला आहे"), ("bn", "আমরা বাড়ি বদলেছি"), ("bn", "ঠিকানা বদলে গেছে"), ("gu", "અમે ઘર બદલ્યું છે"), ("gu", "સરનામું બદલાયું છે"),
        ("pa", "ਅਸੀਂ ਘਰ ਬਦਲ ਲਿਆ ਹੈ"), ("pa", "ਪਤਾ ਬਦਲ ਗਿਆ ਹੈ"), ("or", "ଆମେ ଘର ବଦଳାଇଛୁ"), ("or", "ଠିକଣା ବଦଳିଗଲାଣି"), ("as", "আমি ঘৰ সলনি কৰিছোঁ"), ("as", "ঠিকনা সলনি হৈছে"),
        ("ur", "ہم نے گھر بدل لیا ہے"), ("ur", "پتہ بدل گیا ہے"),
    ],
)  # fmt: skip
def test_talk_about_moving_is_no_part_of_the_address_that_follows(chat, language, talk):
    say = chat(language)
    conv, asks, _, reply = say(talk)
    assert (conv.workflow, asks) == ("address", "address"), reply
    conv, asks, fields, reply = say("14, Rose Lane, near Star Bakery, 411014")
    assert (fields, asks) == ({"line1": "14, Rose Lane", "landmark": "Star Bakery"}, "confirm_address"), reply


def test_a_street_and_a_locality_that_came_first_are_kept(chat):
    say = chat()
    say("Rose Lane, 411014")
    assert say("Flat 12, Lake View Apartments, near Star Bakery")[2] == {"line1": "Flat 12, Lake View Apartments, Rose Lane", "landmark": "Star Bakery"}
    say = chat()
    say("Koramangala")
    assert say("flat 12, 2nd floor")[2] == {"line1": "flat 12, 2nd floor, Koramangala"}
