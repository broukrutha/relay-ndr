"""What else a message asks for beside the change that is open: a day or a slot next to an address,
and a yes that already says when the parcel should come. The whole chats are in
tests/integration/test_two_wishes.py. Synthetic sentences, on Friday 8 Jan 2027, 10:30 IST."""

from datetime import datetime, timedelta

import pytest

from relay.conversation import consent, questions, wishes
from relay.conversation.nlu import parse
from relay.core.clock import IST

NOW = datetime(2027, 1, 8, 10, 30, tzinfo=IST)
NIGHT = datetime(2027, 1, 11, 0, 30, tzinfo=IST)  # a Monday
ADDRESS = {"line1": "14, Rose Lane", "landmark": "SBI bank", "city": "Pune", "pincode": "411014"}
SAID = "14, Rose Lane, near SBI bank, Pune 411014"

YES_AND_A_TIME = {
    "en": ["Yes, and send it tomorrow evening please", "yes tomorrow evening", "yes, deliver tomorrow evening", "Yes please, tomorrow morning",
           "yup, tomorrow after 5 pm", "yes and bring it on monday afternoon", "Yes. Monday morning is good", "yes do it, and deliver tomorrow",
           "yes, send it fast"],
    "hinglish": ["haan, kal shaam ko bhej dena", "haan ji kal subah bhej do", "haan kar do, aur kal shaam ko bhejo"],
    "hi": ["हाँ, और कल सुबह भेज दीजिए", "जी हाँ, कल शाम को ले आइए", "हाँ जी कल दोपहर में भेजिए"],
    "ta": ["ஆமா, நாளைக்கு காலைல அனுப்புங்க", "ஆமாம் நாளைக்கு சாயங்காலம் கொண்டு வாங்க", "ஆமாங்க, திங்கட்கிழமை காலைல அனுப்புங்க"],
    "te": ["avunu, repu sayantram pampandi", "అవును, రేపు సాయంత్రం పంపండి"], "kn": ["ಹೌದು, ನಾಳೆ ಸಂಜೆ ಕಳುಹಿಸಿ"], "ml": ["അതെ, നാളെ വൈകുന്നേരം അയക്കൂ"],
    "mr": ["हो, उद्या संध्याकाळी पाठवा"], "gu": ["હા, કાલે સાંજે મોકલો"], "bn": ["হ্যাঁ, কাল সন্ধ্যায় পাঠান"], "pa": ["ਹਾਂ, ਕੱਲ੍ਹ ਸ਼ਾਮ ਨੂੰ ਭੇਜੋ"],
    "or": ["ହଁ, କାଲି ସନ୍ଧ୍ୟାରେ ପଠାନ୍ତୁ"], "as": ["হয়, কাইলৈ সন্ধিয়া পঠিয়াব"], "ur": ["ہاں، کل شام کو بھیج دیں"],
}  # fmt: skip
# "Ok, tomorrow evening" may as well mean "just bring it", and the others say something more.
ASKED_AGAIN = {
    "en": ["ok, deliver it tomorrow evening", "ok tomorrow evening", "yes, but tomorrow evening I am not home", "yes if it comes tomorrow evening",
           "yes tomorrow evening, how much is it?", "yes, tomorrow evening, and my wife will pay", "yes tomorrow evening at 14 Rose Lane",
           "tomorrow evening", "no, tomorrow evening", "yes at night", "yes, but not tomorrow", "yes", "yes, any day but tomorrow"],
    "hinglish": ["theek hai kal shaam ko bhej do", "haan par kal shaam ko"], "hi": ["सही है कल शाम को भेजो"], "ta": ["சரி நாளைக்கு சாயங்காலம் வாங்க"],
}  # fmt: skip


@pytest.mark.parametrize("language, text", [(language, text) for language, texts in YES_AND_A_TIME.items() for text in texts])
def test_a_yes_with_a_time_behind_it(language, text):
    assert consent.agrees_and_names_a_time(parse(text, NOW, language))


@pytest.mark.parametrize("language, text", [(language, text) for language, texts in ASKED_AGAIN.items() for text in texts])
def test_no_yes_to_a_change_and_a_time(language, text):
    assert not consent.agrees_and_names_a_time(parse(text, NOW, language))


@pytest.mark.parametrize("language, behind, wish", [
    ("en", ". Tomorrow evening", {"date": "2027-01-09", "slot": "evening"}),
    ("en", ", and please deliver it tomorrow evening, thanks", {"date": "2027-01-09", "slot": "evening"}),
    ("en", ". Send it to my new address on Monday", {"date": "2027-01-11"}),
    ("en", ". Any day is fine", {"day_any": True}),
    ("en", ". Any day after 5 pm", {"day_any": True, "slot": "evening"}),
    ("en", ". Please deliver soon", {"day_any": True, "slot_any": True}),
    ("en", ", send it fast", {"day_any": True, "slot_any": True}),
    ("hi", "। जल्दी भेजो", {"day_any": True, "slot_any": True}),
    ("en", ". I'll pay online", {"prepaid": True}),
    ("en", ". Bring it tomorrow morning. I will pay online", {"date": "2027-01-09", "slot": "morning", "prepaid": True}),
    ("hinglish", ". kal shaam ko bhej dena", {"date": "2027-01-09", "slot": "evening"}),
    ("hi", "। कल शाम को भेज दीजिए", {"date": "2027-01-09", "slot": "evening"}),
    ("ta", ". நாளைக்கு சாயங்காலம் அனுப்புங்க", {"date": "2027-01-09", "slot": "evening"}),
    ("te", ". రేపు సాయంత్రం పంపండి", {"date": "2027-01-09", "slot": "evening"}),
    # said about something else
    ("en", "", {}),
    ("en", ". Nobody came on Monday evening", {}),
    ("en", ". Not tomorrow", {}),
    ("en", ". Any day but Monday", {}),
    ("en", ". Security is there 24x7", {}),
    ("en", ". The delivery boy was in a hurry", {}),
    ("en", ". My brother is at home tomorrow, his name is Test Kumar", {}),
])  # fmt: skip
def test_what_else_an_address_message_asks_for(language, behind, wish):
    assert wishes.beside_address(SAID + behind, ADDRESS, NOW, language) == wish


@pytest.mark.parametrize("text, fields", [
    ("12 Morning Star Apartments, MG Road, near SBI bank, Pune 411014", {**ADDRESS, "line1": "12 Morning Star Apartments, MG Road"}),
    ("9/1 Rose Lane, near Monday Market, Pune 411014", {**ADDRESS, "line1": "9/1 Rose Lane", "landmark": "Monday Market"}),
])  # fmt: skip
def test_words_of_the_address_name_no_time(text, fields):
    assert wishes.beside_address(text, fields, NOW, "en") == {}


def test_a_time_that_waited_is_read_as_if_it_was_said_now():
    said = wishes.time_of(parse("bring it tomorrow evening", NOW, "en"), NOW)
    later = wishes.as_said(said, NOW + timedelta(hours=20), "en")
    assert (later.date.isoformat(), later.slot, later.date_ambiguous) == ("2027-01-09", "evening", False)
    assert wishes.time_of(parse("I was out yesterday", NOW, "en"), NOW) == {}


def test_tomorrow_said_just_after_midnight_stays_open_until_the_first_day_is_over():
    said = wishes.time_of(parse("bring it tomorrow evening", NIGHT, "en"), NIGHT)
    assert said == {"date": "2027-01-11?", "slot": "evening"}
    same_day = wishes.as_said(said, NIGHT + timedelta(hours=9), "en")
    assert same_day.date is None and same_day.date_ambiguous and same_day.slot == "evening"
    next_day = wishes.as_said(said, NIGHT + timedelta(days=1), "en")
    assert next_day.date.isoformat() == "2027-01-12" and not next_day.date_ambiguous
    assert wishes.beside_address(SAID + ". Send it tomorrow", ADDRESS, NIGHT, "en") == {"date": "2027-01-11?"}
    assert consent.agrees_and_names_a_time(parse("yes, tomorrow evening", NIGHT, "en"))


@pytest.mark.parametrize("text, topic", [
    ("hi", "greeting"), ("Hi, good morning", "greeting"), ("hi bhaiya", "greeting"), ("cash hi dunga", None), ("paisa cash hi dunga", None),
])  # fmt: skip
def test_the_hindi_only_is_no_hello(text, topic):
    assert (questions.topic(parse(text, NOW, "hinglish")) == "greeting") == (topic == "greeting")
