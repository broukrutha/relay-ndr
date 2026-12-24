"""People tell Relay why a delivery failed. Relay answers what they tell, kindly
and at once, by its own rules: no model, in all 14 languages."""

from __future__ import annotations

import pytest

from relay.conversation import templates
from relay.conversation.nlu import parse
from relay.core.clock import ist_now
from tests.support.factories import say, seed_ndr, start

CHAT = {"hinglish": "hi"}  # the language the chat opens in, where it differs
UNWELL = {
    "en": "my mother is in hospital so i was not able to pick",
    "hinglish": "meri mummy hospital me hai isliye nahi le paya",
    "hi": "मेरी माँ अस्पताल में हैं इसलिए मैं नहीं ले पाया",
    "ta": "என் அம்மா மருத்துவமனையில் இருக்கிறார் அதனால் வாங்க முடியவில்லை",
    "te": "maa amma hospital lo undi anduke teesukoledu",
    "kn": "ನನ್ನ ಅಮ್ಮ ಆಸ್ಪತ್ರೆಯಲ್ಲಿದ್ದಾರೆ ಅದಕ್ಕೆ ತೆಗೆದುಕೊಳ್ಳಲು ಆಗಲಿಲ್ಲ",
    "ml": "എന്റെ അമ്മ ആശുപത്രിയിലാണ് അതുകൊണ്ട് വാങ്ങാൻ പറ്റിയില്ല",
    "mr": "माझी आई हॉस्पिटलमध्ये आहे म्हणून घेता आलं नाही",
    "gu": "મારી મમ્મી હોસ્પિટલમાં છે એટલે લઈ ન શક્યો",
    "bn": "আমার মা হাসপাতালে আছেন তাই নিতে পারিনি",
    "pa": "ਮੇਰੀ ਮਾਂ ਹਸਪਤਾਲ ਵਿੱਚ ਹੈ ਇਸ ਲਈ ਲੈ ਨਹੀਂ ਸਕਿਆ",
    "or": "ମୋ ମାଆ ହସ୍ପିଟାଲରେ ଅଛନ୍ତି ସେଥିପାଇଁ ନେଇପାରିଲି ନାହିଁ",
    "as": "মোৰ মা হাস্পতালত আছে সেয়ে ল'ব নোৱাৰিলোঁ",
    "ur": "میری امی ہسپتال میں ہیں اس لیے نہیں لے سکا",
}
LOSS = {
    "en": "my grandfather expired yesterday we are all in village",
    "hinglish": "dadaji guzar gaye hum sab gaon me hai",
    "hi": "मेरे दादाजी का देहांत हो गया है",
    "ta": "எங்க தாத்தா இறந்துட்டாங்க",
    "te": "maa tatha chanipoyaru andaram oorlo unnam",
    "kn": "ನಮ್ಮ ಅಜ್ಜ ತೀರಿಕೊಂಡರು",
    "ml": "എന്റെ മുത്തച്ഛൻ മരിച്ചു",
    "mr": "माझे आजोबा वारले",
    "gu": "મારા દાદા ગુજરી ગયા",
    "bn": "আমার দাদু মারা গেছেন",
    "pa": "ਮੇਰੇ ਦਾਦਾ ਜੀ ਦਾ ਦੇਹਾਂਤ ਹੋ ਗਿਆ",
    "or": "ମୋ ଜେଜେ ମରିଗଲେ",
    "as": "মোৰ ককা ঢুকাল",
    "ur": "میرے دادا کا انتقال ہو گیا ہے",
}
SPECIAL = {
    "en": "its a gift for my sister wedding pls understand",
    "hinglish": "behen ki shaadi ka gift hai yaar samjho",
    "hi": "बहन की शादी का तोहफा है",
    "ta": "தங்கை கல்யாணத்துக்கு பரிசு",
    "te": "మా చెల్లి పెళ్ళికి బహుమతి ఇది",
    "kn": "ತಂಗಿಯ ಮದುವೆಗೆ ಉಡುಗೊರೆ ಇದು",
    "ml": "അനിയത്തിയുടെ കല്യാണത്തിനുള്ള സമ്മാനമാണ്",
    "mr": "बहिणीच्या लग्नाची भेट आहे ही",
    "gu": "બહેનના લગ્નની ભેટ છે આ",
    "bn": "বোনের বিয়ের উপহার এটা",
    "pa": "ਭੈਣ ਦੇ ਵਿਆਹ ਦਾ ਤੋਹਫ਼ਾ ਹੈ",
    "or": "ଭଉଣୀର ବାହାଘର ଉପହାର ଏହା",
    "as": "ভনীৰ বিয়াৰ উপহাৰ এইটো",
    "ur": "بہن کی شادی کا تحفہ ہے",
}
GUARD = {
    "en": "the watchman there is new he does not know me",
    "hinglish": "guard naya hai usko mera naam nahi pata",
    "hi": "गार्ड नया है उसे मेरा नाम नहीं पता",
    "ta": "காவலாளி புதியவர் என்னை தெரியாது",
    "te": "watchman kotha vadu nenu evaro teliyadu",
    "kn": "ವಾಚ್‌ಮನ್ ಹೊಸಬ ನಾನು ಯಾರು ಅಂತ ಗೊತ್ತಿಲ್ಲ",
    "ml": "സെക്യൂരിറ്റി പുതിയ ആളാണ് എന്നെ അറിയില്ല",
    "mr": "वॉचमन नवीन आहे तो मला ओळखत नाही",
    "gu": "વોચમેન નવો છે મને ઓળખતો નથી",
    "bn": "দারোয়ান নতুন আমাকে চেনে না",
    "pa": "ਗਾਰਡ ਨਵਾਂ ਹੈ ਮੈਨੂੰ ਨਹੀਂ ਜਾਣਦਾ",
    "or": "ଗାର୍ଡ ନୂଆ ମୋତେ ଚିହ୍ନି ନାହିଁ",
    "as": "গাৰ্ড নতুন মোক চিনি নাপায়",
    "ur": "گارڈ نیا ہے مجھے نہیں جانتا",
}


@pytest.fixture
def chat(client, fake, tenant_key, clock):
    def open_chat(language="en", **ndr):
        cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language=CHAT.get(language, language), **ndr)["awb"])
        return lambda text: say(client, cid, text)

    return open_chat


def said(name: str, language: str, clock) -> str:
    return templates.render(name, language, ist_now(clock))


@pytest.mark.parametrize("name, told", [("kind_unwell", UNWELL), ("kind_loss", LOSS), ("kind_special", SPECIAL), ("noted", GUARD)])
@pytest.mark.parametrize("language", list(UNWELL))
def test_relay_answers_what_the_customer_tells(chat, clock, name, told, language):
    [reply] = chat(language)(told[language])
    assert reply.startswith(said(name, language, clock) + " ")
    assert reply.endswith(said("when", language, clock))


@pytest.mark.parametrize("text, name, then", [
    ("my mother is in hospital, come tomorrow evening", "kind_unwell", "Please confirm: re-delivery on Sat, 9 Jan (tomorrow), evening."),
    ("I had fever yesterday. tomorrow is fine", "kind_unwell", "Got it, Sat, 9 Jan (tomorrow)."),
    ("it's a birthday gift, please bring it tomorrow", "kind_special", "Got it, Sat, 9 Jan (tomorrow)."),
])
def test_a_kind_word_comes_first_and_the_day_is_taken_up(chat, clock, text, name, then):
    [reply] = chat()(text)
    assert reply.startswith(said(name, "en", clock) + " " + then)


def test_the_kind_word_is_said_once(chat, clock):
    send = chat()
    first, second = send(UNWELL["en"])[0], send("she was admitted in hospital on tuesday")[0]
    assert said("kind_unwell", "en", clock) in first and said("kind_unwell", "en", clock) not in second and second not in first


@pytest.mark.parametrize("text", [
    "i work in the hospital, come after 6", "near the hospital", "is it a gift?", "i am sick of this service", "my phone battery died", "teen din guzar gaye",
])
def test_no_pity_for_what_is_no_trouble(chat, clock, text):
    [*_, reply] = chat()(text)
    assert not any(said(name, language, clock) in reply for name in ("kind_unwell", "kind_loss", "kind_special") for language in ("en", "hinglish"))


@pytest.mark.parametrize("text, flow", [("cancel it, the wedding is over", "return"), ("return it please, my father passed away", "return")])
def test_a_return_is_not_told_that_the_parcel_matters(chat, clock, text, flow):
    [reply] = chat()(text)
    assert flow in reply.lower() and said("kind_special", "en", clock) not in reply


@pytest.mark.parametrize("text, starts", [
    ("phone was dead whole day", "No problem."), ("i was in the bathroom when he came", "No problem."), ("there was heavy rain here", "No problem."),
    ("just now i saw your message", "No problem."), ("i was driving at that time", "No problem."), ("power cut was there so bell not working", "No problem."),
    ("i was expecting it yesterday itself", "I'm sorry about that."), ("i dont trust online shopping anymore", "I'm sorry about that."),
    ("security did not allow him inside", "Noted."), ("can you help me", "I can help with this delivery."), ("what should i do now", "Please tell me a day"),
])
def test_everyday_remarks_get_a_fitting_answer(chat, text, starts):
    [reply] = chat()(text)
    assert reply.startswith(starts) and "catch that" not in reply


@pytest.mark.parametrize("language, text", [
    ("hinglish", "us time gaadi chala raha tha"), ("hinglish", "light nahi thi"), ("te", "phone charging ledu"), ("te", "pillalu padukunnaru anduke door teeyaledu"),
])
def test_the_same_in_the_words_of_other_languages(chat, clock, language, text):
    assert chat(language)(text)[0].startswith(said("no_problem", language, clock))


def test_a_telugu_father_does_not_turn_the_chat_to_kannada(chat, clock):
    assert chat("te")("nanna mandulu unnayi andulo")[0].startswith(said("kind_special", "te", clock))  # "nanna" is "my" in Kannada


# Today is Friday 8 January 2027; nobody delivers on Sunday the 10th.
@pytest.mark.parametrize("language, text, day", [
    ("en", "bring it before tuesday", 11), ("en", "bring it before monday", 9), ("en", "come before tomorrow", 8), ("en", "not before monday", 11),
    ("en", "bring it by monday", 11), ("en", "its my sons birthday on monday pls bring before that", 9), ("en", "the wedding is on monday, send it before that", 9),
    ("en", "i leave for office at 9, come tomorrow before that", 9),
    ("hinglish", "somvar se pehle bhejo", 9), ("hinglish", "somvar ko pehle call karna", 11), ("hinglish", "somvar ko birthday hai uske pehle chahiye", 9),
    ("hi", "सोमवार से पहले भेजो", 9), ("ta", "திங்கட்கிழமைக்கு முன்னாடி அனுப்புங்க", 9), ("te", "సోమవారం ముందు పంపండి", 9), ("te", "రేపు ముందు ఫోన్ చేయండి", 9),
    ("kn", "ಸೋಮವಾರಕ್ಕಿಂತ ಮುಂಚೆ ಕಳುಹಿಸಿ", 9), ("kn", "ಸೋಮವಾರ ಮೊದಲು ಫೋನ್ ಮಾಡಿ", 11), ("ml", "തിങ്കളാഴ്ചയ്ക്ക് മുമ്പ് അയക്കൂ", 9), ("mr", "सोमवारच्या आधी पाठवा", 9),
    ("mr", "सोमवारी आधी फोन करा", 11), ("gu", "સોમવાર પહેલા મોકલો", 9), ("bn", "সোমবারের আগে পাঠান", 9), ("pa", "ਸੋਮਵਾਰ ਤੋਂ ਪਹਿਲਾਂ ਭੇਜੋ", 9),
    ("or", "ସୋମବାର ପୂର୍ବରୁ ପଠାନ୍ତୁ", 9), ("as", "সোমবাৰৰ আগতে পঠাওক", 9), ("ur", "پیر سے پہلے بھیجیں", 9),
])
def test_before_a_day_is_not_that_day(clock, language, text, day):
    assert parse(text, ist_now(clock), language).date.isoformat() == f"2027-01-{day:02}"


@pytest.mark.parametrize("language, text, slot", [
    ("en", "i work till 6", "evening"), ("en", "i have class till 10", "morning"), ("hinglish", "5 baje tak office hai", "evening"),
    ("hinglish", "5 baje tak office bhej do", "afternoon"), ("en", "i live alone and i work till 9", None), ("hinglish", "9 baje tak kaam hai", None),
])
def test_after_work_is_not_before_work(clock, language, text, slot):
    assert parse(text, ist_now(clock), language).slot == slot


@pytest.mark.parametrize("text", ["मुझे नहीं पता", "उसे नहीं पता है"])
def test_not_knowing_is_no_new_address(chat, text):
    assert "पिन" not in chat("hi")(text)[0]


@pytest.mark.parametrize("text", ["पता गलत है", "नहीं पता बदलना है", "नहीं, पता बदलना है"])
def test_a_new_address_is_still_heard(chat, text):
    assert "पिन" in chat("hi")(text)[0]


# As people type on a phone: short forms, slips, and Telugu and Hindi in English letters.
TYPED = {
    "no_problem": [
        ("en", "bro i was in gym"), ("en", "phone was wid my wife"), ("en", "i didnt here the bell"), ("en", "dint c ur call"),
        ("en", "m at my native place"), ("en", "i went to temple"),
        ("hinglish", "bhai me gym me tha"), ("hinglish", "phn wife ke pas tha"), ("hinglish", "bell sunai nhi di"), ("hinglish", "me gaon me hu abhi"),
        ("hinglish", "mandir gya tha"), ("hinglish", "meri galti h sorry"), ("hinglish", "bhul gya tha"), ("hinglish", "dusri call pe tha"),
        ("te", "nenu gym lo unna"), ("te", "bell vinapadaledu"), ("te", "nenu oorlo unnanu"), ("te", "gudiki vellanu"), ("te", "na tappe sorry"),
        ("te", "marchipoyanu"), ("te", "vere call lo unna"),
    ],
    "sorry": [
        ("en", "i thnk he went to wrng house"), ("en", "nobdy told me"), ("en", "y r u asking agn"), ("en", "i alrdy told u"),
        ("hinglish", "glat ghar chla gya hoga"), ("hinglish", "kisine btaya nhi"), ("hinglish", "pehle hi bata diya"),
        ("te", "vere intiki vellaremo"), ("te", "evaru cheppaledu naaku"), ("te", "mundhe cheppanu"),
    ],
    "noted": [
        ("en", "can my frnd collect it"), ("hinglish", "mera dost le lega"), ("hinglish", "niche nhi aa skta"), ("hinglish", "number change ho gaya"),
        ("te", "na friend teesukuntadu"), ("te", "kindaki raalenu"), ("te", "number marindi"), ("te", "kaneesam call chesi randi"),
    ],
    "about": [("en", "u r a bot?"), ("en", "wt is this msg"), ("hinglish", "ye kya msg hai"), ("te", "idi em message")],
    "address": [("hinglish", "naya ghar le liya hai"), ("te", "kotha illu marindi"), ("en", "we took a new house")],
    "heard": [("en", "my kids school function is there"), ("en", "my cousin came from village by train")],
}

@pytest.mark.parametrize("name", list(TYPED))
def test_quick_typing_is_understood(chat, clock, name):
    for language, text in TYPED[name]:
        [reply] = chat(language)(text)
        assert reply.startswith(said(name, language, clock)), f"{text!r}: {reply!r}"


@pytest.mark.parametrize("text, language", [("same address ye", "te"), ("na friend teesukuntadu", "te")])
def test_a_shared_word_does_not_change_the_language(chat, clock, text, language):
    [reply] = chat(language)(text)
    assert any("\u0c00" <= c <= "\u0c7f" for c in reply), reply


@pytest.mark.parametrize("text", ["send me the link", "give me the parcel tomorrow", "please ask him to wear a mask", "bring a carry bag also ok"])
def test_a_request_is_not_waved_through(chat, clock, text):
    """"No problem" and "thanks for letting me know" would sound like a yes."""
    [reply] = chat()(text)
    assert not reply.startswith((said("no_problem", "en", clock), said("heard", "en", clock))), reply


@pytest.mark.parametrize("text", ["jaldi chahiye yaar", "twaraga kavali", "i need it fast"])
def test_a_hurry_gets_the_next_day(clock, text):
    assert parse(text, ist_now(clock), "en").soon


# A second list, typed the same way, that no rule was written from.
TYPED_LATER = {
    "no_problem": [
        ("en", "sry i was slepping"), ("en", "i was bathing dat time"), ("hinglish", "so rha tha yar"), ("hinglish", "nha rha tha tb aaya hoga"),
        ("hinglish", "maine phone nhi uthaya"), ("te", "nenu nidra potunna"), ("te", "intlo evaru leru"), ("ta", "naan thoongitu irundhen"),
        ("kn", "nanu malagidde"), ("ml", "njan urangukayayirunnu"), ("bn", "ami ghumacchilam"),
    ],
    "sorry": [("hinglish", "dlivery boy ne phone nhi uthaya"), ("en", "he is not picking my cal")],
    "noted": [
        ("en", "cal me b4 comin"), ("en", "giv it to my nieghbor"), ("hinglish", "padosi ko de dena"), ("te", "pakkinti vallaki ivvandi"),
    ],
    "why_unreachable": [("en", "he said door was lockd but i was ther")],
}


@pytest.mark.parametrize("name", list(TYPED_LATER))
def test_quick_typing_that_came_later(chat, clock, name):
    for language, text in TYPED_LATER[name]:
        [reply] = chat(language)(text)
        assert reply.startswith(said(name, language, clock)), f"{text!r}: {reply!r}"


@pytest.mark.parametrize("text, day, slot", [
    ("can u snd it 2mrow evng after 6", 9, "evening"), ("satrday mrng is gud", 9, "morning"), ("tmrw is ok bt after lunch", 9, "afternoon"),
    ("prso dopahr me", 10, "afternoon"), ("kl subha aa jao", 9, "morning"), ("repu sayntram pampandi", 9, "evening"),
])
def test_quick_typing_of_a_day(clock, text, day, slot):
    parsed = parse(text, ist_now(clock), "en")
    assert (parsed.date.isoformat(), parsed.slot) == (f"2027-01-{day:02}", slot)


@pytest.mark.parametrize("text", ["i already paid online", "i alredy paid onlin", "maine online pay kar diya hai", "its a prepaid order"])
def test_a_claim_to_have_paid_is_no_wish_to_pay(client, fake, tenant_key, clock, text):
    """Relay says what the order shows and that the team sees the message. Said
    twice, a person looks at the payment."""
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, payment_mode="COD")["awb"])
    [reply] = say(client, cid, text)
    language = "hinglish" if "maine" in text else "en"
    assert reply.startswith(said("noted", language, clock)) and "₹799" in reply
    [reply] = say(client, cid, text + " already")
    assert reply == said("handoff", language, clock)


def test_a_paid_order_says_so(chat, clock):
    [reply] = chat(payment_mode="PREPAID")("i already paid online")
    assert reply.startswith(said("pay_prepaid", "en", clock))


@pytest.mark.parametrize("text, day", [
    ("tomorrow or monday", 9), ("sunday or monday morning", 11), ("kal ya parso", 9), ("repu leda ellundi", 9), ("today or tomorrow morning", 9),
    ("tomorrow evening or monday morning", 11), ("tomorrow, or no monday", 11), ("not tomorrow or sunday, monday", 11),
])
def test_either_day_is_the_first_that_can_be_booked(clock, text, day):
    assert parse(text, ist_now(clock), "en").date.isoformat() == f"2027-01-{day:02}"
