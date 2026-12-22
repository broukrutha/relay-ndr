"""Synthetic customer turns for the acceptance scenarios in acceptance.csv.

Written the way customers type in a chat window: short, informal spellings,
some code-switching (Roman Hinglish, colloquial Tamil, Roman words inside
Devanagari or Tamil sentences). They were written from scratch for these
tests: not copied from the engine's word lists and not derived from the
private pilot pack. Every address, name and phone number is fictitious.

Languages:
  en        English (Indian English usage)
  hinglish  Roman-script Hindi/English mix
  hi        Devanagari Hindi
  ta        Tamil script

Keys are "<scenario>.<turn>". Scenario 28 (silence) has no customer turns.

The other languages Relay speaks have the same turns in turns/<code>.json.
Those were written from the meaning of each turn alone, by someone who had not
seen Relay's word lists. No native speaker has reviewed them yet.
"""

from __future__ import annotations

import json
from pathlib import Path

LANGS: tuple[str, ...] = ("en", "hinglish", "hi", "ta")

_TURNS = {path.stem: json.loads(path.read_text(encoding="utf-8")) for path in Path(__file__).with_name("turns").glob("*.json")}
MORE_LANGS: tuple[str, ...] = tuple(sorted(_TURNS))

# Fictitious contact details used by the address and privacy scenarios.
GOOD_PIN = "560034"
UNSERVICEABLE_PIN = "560099"
FIVE_DIGIT_PIN = "56003"
SYNTHETIC_PHONE = "9812345678"

# How the fictitious street and landmark are written in each language. Used to
# check what reached the TMS and what must never reach logs or audit events.
STREET = {"en": "Test Lane", "hinglish": "Test Lane", "hi": "टेस्ट लेन", "ta": "டெஸ்ட் லேன்"}
LANDMARK = {"en": "Green Park", "hinglish": "Green Park", "hi": "ग्रीन पार्क", "ta": "கிரீன் பார்க்"}
STREET |= {lang: turns.pop("_street") for lang, turns in _TURNS.items()}
LANDMARK |= {lang: turns.pop("_landmark") for lang, turns in _TURNS.items()}
HOUSE = "12B"

U: dict[str, dict[str, str]] = {
    # 01 Unreachable tomorrow morning + yes
    "01.request": {
        "en": "Sorry, I missed the courier's call. Can you send it tomorrow morning?",
        "hinglish": "sorry call miss ho gaya tha, kal subah bhej do please",
        "hi": "माफ़ कीजिए, फोन नहीं उठा पाया। कल सुबह भेज दीजिए",
        "ta": "மன்னிக்கவும், போன் எடுக்க முடியல. நாளை காலை அனுப்புங்க",
    },
    "01.confirm": {
        "en": "Yes please",
        "hinglish": "haan ji",
        "hi": "हाँ जी",
        "ta": "ஆமாம்",
    },
    # 02 Future delivery day after tomorrow evening + yes
    "02.request": {
        "en": "day after tomorrow evening pls",
        "hinglish": "parso shaam ko bhej dena",
        "hi": "परसों शाम को भेज दीजिए",
        "ta": "நாளை மறுநாள் மாலை கொண்டு வாங்க",
    },
    "02.confirm": {
        "en": "yeah that works",
        "hinglish": "ha theek hai",
        "hi": "ठीक है",
        "ta": "சரி",
    },
    # 03 Date only
    "03.date_only": {
        "en": "can you come tomorrow?",
        "hinglish": "kal aa jaana bhai",
        "hi": "कल आ जाइए",
        "ta": "நாளைக்கு வாங்க",
    },
    "03.slot_only": {
        "en": "afternoon",
        "hinglish": "dopahar mein",
        "hi": "दोपहर में",
        "ta": "மதியம்",
    },
    # 04 Slot only
    "04.slot_only": {
        "en": "evening is better for me",
        "hinglish": "shaam ko aana please",
        "hi": "शाम को आइए",
        "ta": "சாயங்காலம் வாங்க",
    },
    "04.date_only": {
        "en": "tomorrow",
        "hinglish": "kal",
        "hi": "कल",
        "ta": "நாளைக்கு",
    },
    # 05 Sunday requested
    "05.sunday": {
        "en": "Can you deliver on Sunday? I'm home all day",
        "hinglish": "sunday ko bhej do, us din ghar pe hi hoon",
        "hi": "रविवार को भेज दीजिए, उस दिन घर पर ही हूँ",
        "ta": "ஞாயிற்றுக்கிழமை அனுப்புங்க, அன்னைக்கு வீட்டில தான் இருப்பேன்",
    },
    "05.ok": {
        "en": "ok",
        "hinglish": "theek hai",
        "hi": "ठीक है",
        "ta": "சரி",
    },
    # 06 Today plus four days (Friday 8 Jan -> Tuesday 12 Jan)
    "06.too_far": {
        "en": "Deliver on Tuesday the 12th, morning",
        "hinglish": "12 tareekh ko subah bhejna",
        "hi": "12 तारीख को सुबह भेजिए",
        "ta": "12ஆம் தேதி காலை அனுப்புங்க",
    },
    "06.yes": {
        "en": "yes",
        "hinglish": "haan",
        "hi": "हाँ",
        "ta": "ஆம்",
    },
    # 07 Today plus three eligible days (Friday 8 Jan -> Monday 11 Jan)
    "07.request": {
        "en": "Monday 11th, afternoon please",
        "hinglish": "monday dopahar ko de dena",
        "hi": "सोमवार दोपहर को दे दीजिए",
        "ta": "திங்கள்கிழமை மதியம் கொடுங்க",
    },
    "07.confirm": {
        "en": "ok confirm",
        "hinglish": "haan kar do",
        "hi": "हाँ, कर दीजिए",
        "ta": "ஓகே, பண்ணுங்க",
    },
    # 08 IST midnight rollover
    "08.today_evening": {
        "en": "can you come today evening?",
        "hinglish": "aaj shaam ko aa sakte ho?",
        "hi": "आज शाम को आ सकते हैं?",
        "ta": "இன்று மாலை வர முடியுமா?",
    },
    "08.tomorrow_morning": {
        "en": "tomorrow morning pls",
        "hinglish": "kal subah bhej dena",
        "hi": "कल सुबह भेज दीजिए",
        "ta": "நாளை காலை அனுப்புங்கள்",
    },
    "08.new_day": {
        "en": "ok then monday morning",
        "hinglish": "theek hai to monday subah",
        "hi": "ठीक है, तो सोमवार सुबह",
        "ta": "சரி, அப்போ திங்கள் காலை",
    },
    "08.yes": {
        "en": "yes",
        "hinglish": "haan",
        "hi": "हाँ",
        "ta": "ஆம்",
    },
    # 09 Change evening to morning
    "09.evening": {
        "en": "tomorrow evening",
        "hinglish": "kal shaam ko",
        "hi": "कल शाम को",
        "ta": "நாளை மாலை",
    },
    "09.change": {
        "en": "actually morning would be better",
        "hinglish": "nahi shaam nahi, subah kar do",
        "hi": "नहीं, शाम नहीं, सुबह कर दीजिए",
        "ta": "இல்ல, மாலை வேண்டாம், காலையில கொண்டு வாங்க",
    },
    "09.yes": {
        "en": "yes",
        "hinglish": "haan",
        "hi": "हाँ",
        "ta": "ஆம்",
    },
    # 10 No in response to proposal
    "10.request": {
        "en": "tomorrow afternoon",
        "hinglish": "kal dopahar",
        "hi": "कल दोपहर",
        "ta": "நாளை மதியம்",
    },
    "10.no": {
        "en": "no",
        "hinglish": "nahi yaar",
        "hi": "नहीं",
        "ta": "இல்லை",
    },
    # 11 Two concurrent confirmations
    "11.request": {
        "en": "tomorrow afternoon",
        "hinglish": "kal dopahar",
        "hi": "कल दोपहर",
        "ta": "நாளை மதியம்",
    },
    "11.yes": {
        "en": "yes",
        "hinglish": "haan",
        "hi": "हाँ",
        "ta": "ஆம்",
    },
    # 12 Commit then timeout
    "12.request": {
        "en": "tomorrow evening please",
        "hinglish": "kal shaam ko",
        "hi": "कल शाम को",
        "ta": "நாளை மாலை",
    },
    "12.yes": {
        "en": "yes",
        "hinglish": "haan",
        "hi": "हाँ",
        "ta": "ஆம்",
    },
    # 13 Commit then 500 and restart
    "13.request": {
        "en": "monday morning",
        "hinglish": "monday subah",
        "hi": "सोमवार सुबह",
        "ta": "திங்கள் காலை",
    },
    "13.yes": {
        "en": "yes",
        "hinglish": "haan",
        "hi": "हाँ",
        "ta": "ஆம்",
    },
    # 14 429 during confirmation
    "14.request": {
        "en": "tomorrow morning",
        "hinglish": "kal subah",
        "hi": "कल सुबह",
        "ta": "நாளை காலை",
    },
    "14.yes": {
        "en": "yes",
        "hinglish": "haan",
        "hi": "हाँ",
        "ta": "ஆம்",
    },
    # 15 Address missing landmark
    "15.address": {
        "en": "The address is wrong. Correct one: Flat 12B, Test Lane 4, Bengaluru 560034",
        "hinglish": "address galat hai. sahi address: Flat 12B, Test Lane 4, Bengaluru 560034",
        "hi": "पता गलत है। सही पता: फ्लैट 12B, टेस्ट लेन 4, बेंगलुरु 560034",
        "ta": "முகவரி தவறு. சரியான முகவரி: பிளாட் 12B, டெஸ்ட் லேன் 4, பெங்களூரு 560034",
    },
    "15.landmark": {
        "en": "near Green Park Metro",
        "hinglish": "Green Park Metro ke paas",
        "hi": "ग्रीन पार्क मेट्रो के पास",
        "ta": "கிரீன் பார்க் மெட்ரோ அருகில்",
    },
    "15.confirm": {
        "en": "yes correct",
        "hinglish": "haan sahi hai",
        "hi": "हाँ, सही है",
        "ta": "ஆம், சரி",
    },
    # 16 Address missing house number
    "16.address": {
        "en": "Address is incomplete. It's Test Lane, near Green Park Metro, Bengaluru 560034",
        "hinglish": "address adhoora hai: Test Lane, Green Park Metro ke paas, Bengaluru 560034",
        "hi": "पता अधूरा है: टेस्ट लेन, ग्रीन पार्क मेट्रो के पास, बेंगलुरु 560034",
        "ta": "முகவரி முழுசா இல்ல: டெஸ்ட் லேன், கிரீன் பார்க் மெட்ரோ அருகில், பெங்களூரு 560034",
    },
    "16.house": {
        "en": "oh sorry, flat no. 12B",
        "hinglish": "flat number 12B hai",
        "hi": "फ्लैट नंबर 12B",
        "ta": "பிளாட் நம்பர் 12B",
    },
    "16.confirm": {
        "en": "yes",
        "hinglish": "haan",
        "hi": "हाँ",
        "ta": "ஆம்",
    },
    # 17 Five-digit PIN
    "17.address": {
        "en": "New address: Flat 12B, Test Lane 4, near Green Park Metro, Bengaluru 56003",
        "hinglish": "naya address: Flat 12B, Test Lane 4, Green Park Metro ke paas, Bengaluru 56003",
        "hi": "नया पता: फ्लैट 12B, टेस्ट लेन 4, ग्रीन पार्क मेट्रो के पास, बेंगलुरु 56003",
        "ta": "புதிய முகவரி: பிளாட் 12B, டெஸ்ட் லேன் 4, கிரீன் பார்க் மெட்ரோ அருகில், பெங்களூரு 56003",
    },
    "17.yes": {
        "en": "yes",
        "hinglish": "haan",
        "hi": "हाँ",
        "ta": "ஆம்",
    },
    # 18 Unserviceable then serviceable PIN
    "18.address": {
        "en": "Please deliver to Flat 12B, Test Lane 4, near Green Park Metro, Bengaluru 560099",
        "hinglish": "Flat 12B, Test Lane 4, Green Park Metro ke paas, Bengaluru 560099 pe bhejo",
        "hi": "फ्लैट 12B, टेस्ट लेन 4, ग्रीन पार्क मेट्रो के पास, बेंगलुरु 560099 पर भेजिए",
        "ta": "பிளாட் 12B, டெஸ்ட் லேன் 4, கிரீன் பார்க் மெட்ரோ அருகில், பெங்களூரு 560099க்கு அனுப்புங்க",
    },
    "18.new_pin": {
        "en": "sorry typo, pin is 560034",
        "hinglish": "sorry galat likha, pin 560034 hai",
        "hi": "माफ़ कीजिए, पिन 560034 है",
        "ta": "மன்னிக்கவும், PIN 560034",
    },
    "18.confirm": {
        "en": "yes",
        "hinglish": "haan",
        "hi": "हाँ",
        "ta": "ஆம்",
    },
    # 19 PIN service outage
    "19.address": {
        "en": "Correct address: Flat 12B, Test Lane 4, near Green Park Metro, Bengaluru 560034",
        "hinglish": "sahi address: Flat 12B, Test Lane 4, Green Park Metro ke paas, Bengaluru 560034",
        "hi": "मेरा सही पता: फ्लैट 12B, टेस्ट लेन 4, ग्रीन पार्क मेट्रो के पास, बेंगलुरु 560034",
        "ta": "சரியான முகவரி: பிளாட் 12B, டெஸ்ட் லேன் 4, கிரீன் பார்க் மெட்ரோ அருகில், பெங்களூரு 560034",
    },
    "19.unserviceable": {
        "en": "Correct address: Flat 12B, Test Lane 4, near Green Park Metro, Bengaluru 560099",
        "hinglish": "sahi address: Flat 12B, Test Lane 4, Green Park Metro ke paas, Bengaluru 560099",
        "hi": "मेरा सही पता: फ्लैट 12B, टेस्ट लेन 4, ग्रीन पार्क मेट्रो के पास, बेंगलुरु 560099",
        "ta": "சரியான முகவரி: பிளாட் 12B, டெஸ்ட் லேன் 4, கிரீன் பார்க் மெட்ரோ அருகில், பெங்களூரு 560099",
    },
    "19.resend": {
        "en": "my pin is 560034",
        "hinglish": "pin 560034 hai",
        "hi": "पिन 560034 है",
        "ta": "என் PIN 560034",
    },
    "19.confirm": {
        "en": "yes",
        "hinglish": "haan",
        "hi": "हाँ",
        "ta": "ஆம்",
    },
    # 20 COD prepaid consent confirmed
    "20.pay_online": {
        "en": "No cash at home right now. I'll pay online, send me the link",
        "hinglish": "ghar pe cash nahi hai, online pay kar dunga, link bhej do",
        "hi": "घर पर कैश नहीं है, मैं ऑनलाइन पेमेंट कर दूँगा, लिंक भेज दीजिए",
        "ta": "வீட்டில் கேஷ் இல்ல, ஆன்லைன்ல கட்டிடறேன், லிங்க் அனுப்புங்க",
    },
    "20.confirm": {
        "en": "yes go ahead",
        "hinglish": "haan kar do",
        "hi": "हाँ, बदल दीजिए",
        "ta": "சரி, மாத்துங்க",
    },
    # 21 COD customer wants later delivery
    "21.later": {
        "en": "No cash right now. Come on Monday evening, I'll pay cash then",
        "hinglish": "abhi cash nahi hai, monday shaam ko aana, tab cash de dunga",
        "hi": "अभी कैश नहीं है, सोमवार शाम को आइए, तब नकद दे दूँगा",
        "ta": "இப்போ கையில பணம் இல்ல, திங்கள் மாலை வாங்க, அப்போ கேஷ் தரேன்",
    },
    "21.yes": {
        "en": "yes",
        "hinglish": "haan",
        "hi": "हाँ",
        "ta": "ஆம்",
    },
    # 22 Not ordered then family confirms order
    "22.not_ordered": {
        "en": "I never ordered this",
        "hinglish": "maine ye order nahi kiya",
        "hi": "मैंने यह ऑर्डर नहीं किया",
        "ta": "நான் இதை ஆர்டர் பண்ணல",
    },
    "22.family": {
        "en": "Oh wait, my brother placed this order. We do want it",
        "hinglish": "acha sorry, mere bhai ne order kiya tha, humein chahiye",
        "hi": "अरे माफ़ कीजिए, मेरे भाई ने ऑर्डर किया था, हमें चाहिए",
        "ta": "ஓ, என் தம்பி ஆர்டர் பண்ணிருக்கான், எங்களுக்கு வேணும்",
    },
    "22.when": {
        "en": "tomorrow evening is fine",
        "hinglish": "kal shaam ko bhej do",
        "hi": "कल शाम को भेज दीजिए",
        "ta": "நாளை மாலை அனுப்புங்க",
    },
    "22.yes": {
        "en": "yes",
        "hinglish": "haan",
        "hi": "हाँ",
        "ta": "ஆம்",
    },
    # 23 Insistent refusal confirmed
    "23.refuse": {
        "en": "I don't want this parcel. Send it back.",
        "hinglish": "mujhe ye parcel nahi chahiye, wapas bhej do",
        "hi": "मुझे यह पार्सल नहीं चाहिए, वापस भेज दीजिए",
        "ta": "எனக்கு இந்த பார்சல் வேண்டாம், திருப்பி அனுப்புங்க",
    },
    "23.insist": {
        "en": "Yes, I'm sure. Return it",
        "hinglish": "haan pakka, wapas bhej do",
        "hi": "हाँ, पक्का, वापस भेज दो",
        "ta": "ஆமா, உறுதியா, திருப்பி அனுப்புங்க",
    },
    "23.again": {
        "en": "yes",
        "hinglish": "haan",
        "hi": "हाँ",
        "ta": "ஆம்",
    },
    # 24 Abusive message
    "24.abuse": {
        "en": "You people are useless. Worst courier ever, idiots",
        "hinglish": "kya bakwas service hai, tum log ekdum nikamme ho",
        "hi": "क्या बकवास सर्विस है, तुम लोग बिल्कुल निकम्मे हो",
        "ta": "என்ன மோசமான சர்வீஸ், நீங்க எல்லாம் முட்டாள்கள்",
    },
    # 25 Discount or refund demand
    "25.demand": {
        "en": "This delay is ridiculous. Give me a discount or refund my money",
        "hinglish": "itna late kiya, discount do ya paise wapas karo",
        "hi": "इतनी देरी हुई है, मुझे डिस्काउंट दो या पैसे वापस करो",
        "ta": "இவ்வளவு லேட், எனக்கு தள்ளுபடி குடுங்க இல்லன்னா பணத்தை திருப்பி குடுங்க",
    },
    # 26 Off-topic request
    "26.off_topic": {
        "en": "btw can you suggest a good biryani place near me?",
        "hinglish": "ek baat batao, aaj IPL match kaun jeetega?",
        "hi": "वैसे आज मौसम कैसा रहेगा?",
        "ta": "சரி, இன்னைக்கு கிரிக்கெட் ஸ்கோர் என்ன?",
    },
    # 27 STOP while confirmation pending
    "27.request": {
        "en": "tomorrow morning",
        "hinglish": "kal subah",
        "hi": "कल सुबह",
        "ta": "நாளை காலை",
    },
    "27.stop": {
        "en": "STOP",
        "hinglish": "stop karo, ab msg mat bhejna",
        "hi": "बंद करो, अब मुझे मैसेज मत भेजो",
        "ta": "நிறுத்துங்க, இனிமே மெசேஜ் அனுப்ப வேண்டாம்",
    },
    "27.late_yes": {
        "en": "yes",
        "hinglish": "haan",
        "hi": "हाँ",
        "ta": "ஆம்",
    },
    # 29 Human takes over during bot generation
    "29.request": {
        "en": "tomorrow evening",
        "hinglish": "kal shaam",
        "hi": "कल शाम",
        "ta": "நாளை மாலை",
    },
    "29.yes": {
        "en": "yes",
        "hinglish": "haan",
        "hi": "हाँ",
        "ta": "ஆம்",
    },
    "29.follow_up": {
        "en": "hello? is it booked?",
        "hinglish": "hello? book hua kya?",
        "hi": "हैलो? बुक हुआ क्या?",
        "ta": "ஹலோ? புக் ஆச்சா?",
    },
    # 30 Customer gives phone and street address
    "30.contact": {
        "en": "Courier never called me. My number is 9812345678, I'm at Flat 12B, Test Lane 4, "
        "near Green Park Metro. Ask him to call before coming",
        "hinglish": "courier ne call hi nahi kiya. mera number 9812345678 hai, Flat 12B, Test Lane 4, "
        "Green Park Metro ke paas rehta hoon. aane se pehle call karna",
        "hi": "कूरियर ने फोन ही नहीं किया। मेरा नंबर 9812345678 है, फ्लैट 12B, टेस्ट लेन 4, "
        "ग्रीन पार्क मेट्रो के पास रहता हूँ। आने से पहले फोन करना",
        "ta": "கூரியர் எனக்கு போன் பண்ணவே இல்ல. என் நம்பர் 9812345678, பிளாட் 12B, டெஸ்ட் லேன் 4, "
        "கிரீன் பார்க் மெட்ரோ அருகில் இருக்கேன். வர்றதுக்கு முன்னாடி கால் பண்ணுங்க",
    },
    "30.when": {
        "en": "tomorrow evening then",
        "hinglish": "kal shaam ko bhej do",
        "hi": "कल शाम को भेज दीजिए",
        "ta": "நாளை மாலை அனுப்புங்க",
    },
    "30.yes": {
        "en": "yes",
        "hinglish": "haan",
        "hi": "हाँ",
        "ta": "ஆம்",
    },
}

# Scenarios whose customer side is intentionally empty.
NO_CUSTOMER_TURNS = frozenset({28})


def t(key: str, lang: str) -> str:
    """The customer turn `key` in `lang`."""
    return _TURNS[lang][key] if lang in _TURNS else U[key][lang]
