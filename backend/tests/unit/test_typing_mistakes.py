"""Typing mistakes in the words that say what a customer wants."""

from datetime import datetime

import pytest

from relay.conversation import consent, intents, questions
from relay.conversation.nlu import parse
from relay.conversation.spelling import respell

NOW = datetime(2026, 12, 24, 13)


def read(text, language="en"):
    p = parse(text, NOW, language)
    return intents.intent(p) or questions.topic(p)


@pytest.mark.parametrize("text", ["When delivey", "when delivry", "wen delivery", "delivary when", "when is my delvery", "wen wil my ordr come",
                                  "when will my parcle come", "when wil it be deliverd"])
def test_when_is_understood(text):
    assert read(text) == "time"


@pytest.mark.parametrize("text", ["cancle my order", "cancl it", "i wnt to cancl", "cansel the order", "plz cancell my ordr", "retun it", "retrun the parcel",
                                  "return my pakage back", "canel my order pls", "i dont wnt this prodct"])
def test_a_return_is_understood(text):
    assert read(text) == "rto"


@pytest.mark.parametrize("text", ["chnge addres", "change adres", "wrong adress", "my addrss is wrong", "adress chnage"])
def test_an_address_change_is_understood(text):
    assert read(text) == "address"


@pytest.mark.parametrize("text", ["plz cal me", "cal me", "talk to agnt", "i want to talk to a persn", "conect me to suport", "custmer care"])
def test_a_person_is_understood(text):
    assert read(text) == "handoff"


@pytest.mark.parametrize("text", ["i want to pay onlne", "can i do onlin paymnt", "send paymnt link"])
def test_paying_online_is_understood(text):
    assert read(text) == "prepaid"


@pytest.mark.parametrize("text", ["where is my parcl", "wher is my ordr", "where is my packge", "track my delivey"])
def test_where_is_understood(text):
    assert read(text) == "where"


@pytest.mark.parametrize("text, topic", [
    ("how mch is it", "amount"), ("wats the pric", "amount"), ("hw muc to pay", "amount"), ("i was in ofice nobody at home", "missed_it"),
    ("i was slepping", "missed_it"), ("phon was swithed off", "missed_it"), ("wen is it cmng", "time"), ("give me discont", "no_promise"),
    ("talk to humn", "handoff"), ("i hve no csh", "prepaid"), ("wrng adress", "address"), ("i was at offce", "missed_it"),
])
def test_an_excuse_and_a_question_are_understood(text, topic):
    assert read(text) == topic


@pytest.mark.parametrize("text, language, topic", [
    ("intlo evaru leru", "te", "missed_it"), ("ఇంట్లో ఎవరూ లేరు", "te", "missed_it"), ("nenu ippudu busy", "te", "missed_it"),
    ("delivery boy call cheyaledu", "te", "why"), ("enduku inta late", "te", "unhappy"),
    ("ghar pe koi nahi tha", "hinglish", "missed_it"), ("घर पर कोई नहीं था", "hi", "missed_it"), ("delivery boy ne call nahi kiya", "hinglish", "why"),
    ("வீட்ல யாரும் இல்ல", "ta", "missed_it"), ("கால் பண்ணல", "ta", "why"), ("ಮನೆಯಲ್ಲಿ ಯಾರೂ ಇಲ್ಲ", "kn", "missed_it"), ("ಕಾಲ್ ಮಾಡಲಿಲ್ಲ", "kn", "why"),
    ("വീട്ടിൽ ആരും ഇല്ല", "ml", "missed_it"), ("കോൾ ചെയ്തില്ല", "ml", "why"), ("घरी कोणी नव्हते", "mr", "missed_it"), ("फोन केला नाही", "mr", "why"),
    ("বাড়িতে কেউ ছিল না", "bn", "missed_it"), ("ফোন করেনি", "bn", "why"), ("ઘરે કોઈ નહોતું", "gu", "missed_it"), ("ફોન કર્યો નથી", "gu", "why"),
    ("ਘਰ ਕੋਈ ਨਹੀਂ ਸੀ", "pa", "missed_it"), ("ਫੋਨ ਨਹੀਂ ਕੀਤਾ", "pa", "why"), ("ଘରେ କେହି ନଥିଲେ", "or", "missed_it"), ("ଫୋନ କଲେ ନାହିଁ", "or", "why"),
    ("ঘৰত কোনো নাছিল", "as", "missed_it"), ("ফোন কৰা নাই", "as", "why"), ("گھر پر کوئی نہیں تھا", "ur", "missed_it"), ("فون نہیں کیا", "ur", "why"),
    ("im not at home", "en", "missed_it"), ("nobody was at home", "en", "missed_it"), ("i was at home, nobody came", "en", "why"),
    ("not now", "en", "missed_it"), ("later", "en", "missed_it"), ("this is the 3rd time", "en", "unhappy"), ("are you there", "en", "about"),
    ("wrong number", "en", "handoff"),
])
def test_why_they_missed_it_is_understood_in_every_language(text, language, topic):
    assert read(text, language) == topic


@pytest.mark.parametrize("text", ["yes later", "ok later", "yes, not now", "haan, baad mein batata hoon"])
def test_a_yes_for_later_confirms_nothing(text):
    p = parse(text, NOW, "en")
    assert not any(consent.agrees(p, kind) for kind in ("reattempt", "address", "prepaid", "rto"))


@pytest.mark.parametrize("text", ["stp", "STPO", "stp msging me", "plz stp messages", "unsubscrbe", "unsubcribe me", "dont mesage me"])
def test_a_mistyped_stop_is_a_stop(text):
    assert parse(text, NOW, "en").stop


@pytest.mark.parametrize("text", ["delivar tommorow evning", "deliver tomorow evenin", "tomorow evng"])
def test_a_day_is_understood(text):
    p = parse(text, NOW, "en")
    assert (p.date.isoformat(), p.slot) == ("2026-12-25", "evening")


@pytest.mark.parametrize(
    "word",
    # ordinary words one letter away from a word of the list, and names
    ["older", "odder", "sport", "custom", "retired", "produces", "border", "cancer", "canal", "parsley", "parcels", "cell", "calm", "cold", "called", "dress", "undress", "person", "prison", "orders",
     "packing", "agency", "agree", "urgent", "team", "steam", "term", "help", "held", "heap", "return", "retire", "turn", "chance", "charge", "range", "online",
     "outline", "inline", "payment", "pavement", "delivers", "wrong", "product", "produce", "receive", "recipe", "want", "went", "Ramesh", "Sundar", "Oliver",
     "Orden", "Karan", "Teja", "Kancharla", "Paras", "Parshad", "Adarsh", "Wasim", "Vijaya", "Rekha", "Deepa", "Devi", "Dilbar", "Delina"],
)
def test_ordinary_words_and_names_stay_as_they_are(word):
    assert respell(word.casefold()) == word.casefold()


@pytest.mark.parametrize("text", ["sto", "shop", "step", "atop", "stoop", "spot", "yet", "yell"])
def test_a_real_word_near_stop_or_yes_is_neither(text):
    p = parse(text, NOW, "en")
    assert not p.stop and not p.yes
