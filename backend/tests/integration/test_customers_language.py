"""The language a customer types in English letters, whatever language the chat
opened in, and "all day": what fills a day is no wish for a delivery."""

from __future__ import annotations

from datetime import datetime

import pytest

from relay.conversation import templates
from relay.conversation.nlu import detect_language, parse
from relay.core.clock import IST, ist_now
from tests.support.factories import say, seed_ndr, start

TYPED = {
    "te": ["kindaki raalenu", "nenu inti daggara lenu", "repu vastanu", "phone ettaledu", "naaku teliyadu", "nenu bayata unnanu"],
    "ta": ["kizha vara mudiyathu", "naan veetla illa", "enakku theriyathu", "naan veliya iruken", "naan ooruku poiten"],
    "kn": ["kelage baralu agalla", "naanu maneli illa", "naale barteeni", "nanage gottilla", "naanu horage iddini"],
    "ml": ["thazhe varan pattilla", "njan veettil illa", "enikku ariyilla", "njan purathanu", "njan naattil poyi"],
    "mr": ["khali yeu shakat nahi", "mala mahit nahi", "patta badlaycha aahe", "sandhyakali dya"],
    "gu": ["niche avi shakto nathi", "kale koi nahotu", "kyare aavsho", "sarnamu badalvu che"],
    "bn": ["niche namte parbo na", "ami baire achi", "thikana bodlate hobe", "parcel nite parini"],
    "pa": ["thalle nahi aa sakda", "phone nahi chukkya", "main pind gaya si", "parcel nahi lai sakya"],
    "hinglish": ["jaldi chahiye yaar", "neeche nahi aa sakta", "main office me hu", "shaam ko dena yaar", "abhi bahar hu"],
    "en": ["he never came", "can't come down", "i was not at home", "who is this"],
}


@pytest.mark.parametrize("opened_in", ["en", "hi", "ta", "te", "kn"])
@pytest.mark.parametrize("language", list(TYPED))
def test_relay_follows_the_language_they_type(language, opened_in):
    for text in TYPED[language]:
        found = detect_language(text, opened_in)
        assert found == language or (found is None and language == opened_in), f"{text!r} in a chat in {opened_in}: {found}"


@pytest.mark.parametrize("text, opened_in, language", [
    ("yaar", "ta", None), ("bring it yaar", "ta", None), ("bring it yaar", "en", "en"), ("neenga yaar", "en", "ta"),
    ("ok", "te", None), ("kal", "mr", None), ("hu office ma chu", "en", "gu"),
])
def test_a_word_that_many_languages_use_moves_no_chat(text, opened_in, language):
    assert detect_language(text, opened_in) in ((language, None) if language == opened_in else (language,))


def test_the_reply_comes_in_the_language_they_type(client, fake, tenant_key, clock):
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="ta")["awb"])
    [reply] = say(client, cid, "jaldi chahiye yaar")
    assert "Confirm kijiye" in reply


@pytest.mark.parametrize("text, language", [
    ("new job so running around full day", "en"), ("i am at work full day", "en"), ("shifting house whole day", "en"),
    ("pura din bahar rahta hu", "hinglish"), ("full day velai", "ta"), ("full day pani untundi", "te"), ("రోజంతా బయట ఉంటాను", "te"),
    ("दिवसभर बाहेर असतो", "mr"), ("سارا دن باہر رہتا ہوں", "ur"), ("आजकल पूरे दिन काम रहता है", "hi"),
])
def test_what_fills_the_day_asks_for_no_delivery(clock, text, language):
    parsed = parse(text, ist_now(clock), language)
    assert not (parsed.slot_any or parsed.has_fields or parsed.day_any)


@pytest.mark.parametrize("text", [
    "im home all day", "full day free", "you can come all day", "i am working from home all day", "office is open all day",
    "din bhar ghar pe hu", "at office whole day deliver there", "రోజంతా ఇంట్లో ఉంటాను",
])
def test_who_is_there_all_day_can_take_it_any_time(clock, text):
    assert parse(text, ist_now(clock), "en").slot_any


@pytest.mark.parametrize("text", [
    "tomorrow i am out whole day", "i am out all day tomorrow", "kal main pura din bahar hu", "kal main office me hu pura din",
    "naalaiku full day veliya iruken", "repu rojantha bayata unta", "कल पूरा दिन बाहर रहूंगा",
])
def test_a_day_that_is_taken_is_not_offered(clock, text):
    parsed = parse(text, ist_now(clock), "en")
    assert parsed.date is None and [d.isoformat() for d in parsed.excludes] == ["2027-01-09"]


@pytest.mark.parametrize("text, day, slot", [
    ("aaj din bhar busy hu kal aana", 9, None), ("today i am out whole day bring it tomorrow", 9, None),
    ("today i am out whole day tomorrow evening ok", 9, "evening"), ("kal pura din bahar monday aana", 11, None),
    ("out all day tomorrow but monday is fine", 11, None), ("come tomorrow i am at office whole day", 9, None),
])
def test_the_other_day_is_still_wanted(clock, text, day, slot):
    parsed = parse(text, ist_now(clock), "en")
    assert (parsed.date.isoformat(), parsed.slot) == (f"2027-01-{day:02}", slot)


def test_come_evening_is_not_an_evening_that_is_taken(clock):
    assert parse("come evening i am at work all day", ist_now(clock), "en").slot == "evening"
    assert "evening" in parse("evening i have class", ist_now(clock), "en").excludes


def test_out_tomorrow_offers_the_day_after(client, fake, tenant_key):
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    [reply] = say(client, cid, "tomorrow i am out whole day")
    assert "9 Jan" not in reply


@pytest.mark.parametrize("messages", [
    ["today i am out whole day tomorrow evening ok"], ["aaj din bhar busy hu kal shaam aana"], ["not today", "tomorrow evening"],
])
def test_after_midnight_tomorrow_is_clear_once_today_is_ruled_out(client, fake, tenant_key, clock, messages):
    clock.set(datetime(2027, 1, 8, 0, 10, tzinfo=IST))
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    for text in messages:
        [reply] = say(client, cid, text)
    assert "Sat, 9 Jan" in reply and "Fri, 8 Jan" not in reply and ("YES" in reply or "HAAN" in reply)


def test_after_midnight_tomorrow_alone_is_still_asked(client, fake, tenant_key, clock):
    clock.set(datetime(2027, 1, 8, 0, 10, tzinfo=IST))
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    [reply] = say(client, cid, "tomorrow evening")
    assert "Fri, 8 Jan" in reply and "Sat, 9 Jan" in reply


@pytest.mark.parametrize("text, language", [("naanu maneli illa", "kn"), ("njan veettil illa", "ml"), ("mala mahit nahi", "mr")])
def test_three_words_that_tell_something_are_thanked(client, fake, tenant_key, clock, text, language):
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    [reply] = say(client, cid, text)
    assert reply.startswith(templates.render("heard", language, ist_now(clock)))


@pytest.mark.parametrize("text", [
    "no no no", "no not that", "not this one", "no wrong date", "nahi bhai nahi", "nahi yeh nahi", "na bhai na", "adhi kaadu vaddu", "illa adhu illa",
])
def test_a_short_refusal_is_not_thanked(client, fake, tenant_key, clock, text):
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    [reply] = say(client, cid, text)
    assert not any(reply.startswith(templates.render("heard", code, ist_now(clock))) for code in ("en", "hinglish", "te", "ta"))
    assert "9" in reply  # the days that can be booked
