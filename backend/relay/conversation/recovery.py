"""Local intent guards and address extraction. Free-form customer data stays local."""

from __future__ import annotations

import re

OPENERS = {"ADDRESS_ISSUE": "address", "COD_NOT_READY": "prepaid", "CUSTOMER_REFUSED": "refusal"}

# en | Hinglish | Hindi | Tamil
COPY = {
    "address": "Please share your house number, street, landmark, city and six-digit PIN.|House number, street, landmark, city aur 6-digit PIN bhejiye.|मकान नंबर, गली, पास की निशानी, शहर और 6 अंकों का पिन भेजें।|வீட்டு எண், தெரு, அருகிலுள்ள அடையாளம், நகரம் மற்றும் 6 இலக்க PIN அனுப்பவும்.",
    "prepaid": "Would you prefer to pay online or choose another delivery time?|Online pay karna hai ya delivery ka time badalna hai?|ऑनलाइन भुगतान करेंगे या डिलीवरी का समय बदलना चाहेंगे?|ஆன்லைனில் பணம் செலுத்த வேண்டுமா அல்லது வேறு நேரம் வேண்டுமா?",
    "refusal": "Do you recognise this order? Would you like another delivery attempt or a return?|Kya ye order aapka hai? Dobara delivery chahiye ya return?|क्या यह आपका ऑर्डर है? दोबारा डिलीवरी चाहिए या वापसी?|இந்த ஆர்டரை அறிவீர்களா? மீண்டும் டெலிவரி வேண்டுமா அல்லது திருப்பி அனுப்பவா?",
    "confirm_prepaid": "Switch to prepaid? The delivery service will send a payment link. Please confirm.|Prepaid mein badlein? Payment link aayega. Confirm karein.|प्रीपेड में बदलें? भुगतान का लिंक आएगा। कृपया पुष्टि करें।|முன்பணம் செலுத்தும் முறைக்கு மாற்றவா? கட்டண இணைப்பு வரும். உறுதிப்படுத்தவும்.",
    "confirm_rto": "Return this parcel to the sender? Please confirm.|Parcel wapas bhej dein? Confirm karein.|पार्सल वापस भेज दें? पुष्टि करें।|பார்சலை அனுப்பியவருக்குத் திருப்பி அனுப்பவா? உறுதிப்படுத்தவும்.",
    "confirm_address": "Use this corrected address? {summary}|Is address par bhejein? {summary}|यह पता सही है? {summary}|இந்த முகவரி சரியா? {summary}",
    "pin": "That PIN is invalid or outside our delivery area. Please send another six-digit PIN.|Ye PIN valid ya serviceable nahi hai. Dusra 6-digit PIN bhejiye.|इस पिन पर डिलीवरी उपलब्ध नहीं है। दूसरा 6 अंकों का पिन भेजें।|இந்த PIN செல்லாது அல்லது சேவை இல்லை. வேறு 6 இலக்க PIN அனுப்பவும்.",
    "landmark": "What landmark is nearby?|Paas ka landmark batayein.|पास की कोई निशानी बताएं।|அருகிலுள்ள அடையாளம் என்ன?",
    "pin_wait": "I couldn't check this PIN yet. Please send it again later.|PIN abhi check nahi hua. Thodi der baad phir bhejein.|पिन की जाँच अभी नहीं हो सकी। थोड़ी देर बाद फिर भेजें।|PIN சரிபார்க்க முடியவில்லை. சிறிது நேரம் கழித்து மீண்டும் அனுப்பவும்.",
    "done_prepaid": "Switched to prepaid. Use only the official payment link.|Prepaid ho gaya. Official link se hi pay karein.|प्रीपेड में बदल दिया है। केवल आधिकारिक लिंक से भुगतान करें।|முன்பணம் முறைக்கு மாற்றப்பட்டது. அதிகாரப்பூர்வ இணைப்பை மட்டும் பயன்படுத்தவும்.",
    "done_address": "Your delivery address has been updated.|Address update ho gaya.|डिलीवरी का पता बदल दिया गया है।|டெலிவரி முகவரி மாற்றப்பட்டது.",
    "done_rto": "Your return request is confirmed. Thank you.|Return confirm ho gaya. Dhanyavaad.|वापसी की पुष्टि हो गई है। धन्यवाद।|திருப்பி அனுப்பும் கோரிக்கை உறுதியானது. நன்றி.",
    "reminder": "Still need help with this delivery? Reply here and we'll help.|Delivery mein madad chahiye? Yahin reply karein.|डिलीवरी में मदद चाहिए? यहीं जवाब दें।|டெலிவரிக்கு உதவி வேண்டுமா? இங்கே பதிலளிக்கவும்.",
    "close_politely": "I'll close this chat now. Our support team can help if needed.|Chat yahin band karte hain. Support team madad kar sakti hai.|यह बातचीत यहीं समाप्त करते हैं। सहायता टीम से संपर्क कर सकते हैं।|இத்துடன் உரையாடலை முடிக்கிறேன். உதவிக்குக் குழுவைத் தொடர்பு கொள்ளலாம்.",
    "no_promise": "I can't offer refunds, discounts or free delivery. Would you prefer another attempt or a return?|Refund, discount ya free delivery offer nahi kar sakte. Dobara delivery ya return?|रिफंड, छूट या मुफ्त डिलीवरी नहीं दे सकते। दोबारा डिलीवरी या वापसी?|பணத்திருப்பம், தள்ளுபடி அல்லது இலவச டெலிவரி வழங்க முடியாது. மீண்டும் டெலிவரியா அல்லது திருப்பி அனுப்பவா?",
    "redirect": "I can help with this delivery. What would you like to change?|Delivery mein kya badalna chahte hain?|डिलीवरी में क्या बदलाव चाहिए?|டெலிவரியில் என்ன மாற்றம் வேண்டும்?",
    "unsent": "No change made. How can I help with this delivery?|Kuch badla nahi. Kya madad chahiye?|कोई बदलाव नहीं किया। क्या मदद चाहिए?|மாற்றம் செய்யவில்லை. என்ன உதவி வேண்டும்?",
    "processing": "I'm checking the request with the delivery team.|Request check ho rahi hai.|अनुरोध की जाँच जारी है।|கோரிக்கை சரிபார்க்கப்படுகிறது.",
}
for translations in COPY.values():
    assert len(translations.split("|")) == 4


def intent(text: str) -> str | None:
    t = text.casefold()
    for key, pattern in [
        (
            "close_politely",
            r"\b(fuck\w*|shit|idiot\w*|stupid|useless|bastard\w*|chutiya|bakwas|bekaar|faltu|bewakoof|badtameez|ghatiya|shut up|go away|go to hell|pagal|morons?|rubbish|nonsense|losers?)\b|बेकार|பயனற்ற|தொல்லை|बकवास|बेवकूफ|निकम्म|घटिया|मूर्ख|முட்டாள்|மோசமான|போடா|வேஸ்ட்",
        ),
        (
            "no_promise",
            r"discount|refund|cashback|free (shipping|delivery)|paisa.*wap|paise.*wap|छूट|रिफंड|पैसे वापस|डिस्काउंट|தள்ளுபடி|பணம் திரும்ப|ரீஃபண்ட்",
        ),
        (
            "redirect",
            r"weather|match|(?:best|accha|suggest|recommend).*phone|phone.*(?:suggest|recommend|bata|kaunsa|best)|मैच|மேட்ச்|recommend|cricket|score|joke|movie|recipe|bitcoin|ignore .*instructions|मौसम|चुटकुल|स्कोर|जोक|வானிலை|ஜோக்|ஸ்கோர்",
        ),
        ("handoff", r"\b(human|representative|speak to (an? )?agent|talk to support)\b|इंसान|மனித"),
        (
            "rto",
            r"\b(cancel|refuse|return( it)?|not ordered|never ordered|did(n.t| not) order|don.t want|wapas|nahi chahiye|nahi kiya|nhi kiya)\b|वापस|नहीं किया|नहीं चाहिए|कैंसल|வேண்டாம்|செய்யவில்லை|திருப்பி|ரத்து",
        ),
        ("prepaid", r"prepaid|pay online|online|payment link|upi|ऑनलाइन|लिंक|ஆன்லைன|லிங்க்|send.*link|link bhej"),
        ("address", r"address|pincode|landmark|pin code|पता|முகவரி"),
    ]:
        if re.search(pattern, t):
            if key == "rto" and re.search(
                r"(don.t|do not|never) (cancel|return)|cancel (mat|nahi)|वापस मत", t
            ):
                return "redirect"
            if key == "prepaid" and re.search(
                r"no online|don.t (?:want|pay)|online (?:nahi|mat)|ऑनलाइन नहीं|வேண்டாம்", t
            ):
                return "redirect"
            return key
    return None


PIN = re.compile(r"(?<!\d)[1-9][0-9]{5}(?!\d)")
PREFIX = re.compile(r"^.*?(?=(?:flat|house|door|plot|h\.?no|apt|#|मकान|फ्लैट|வீடு|பிளாட்)\s*[A-Za-z-]*\d)", re.I)
NEAR = re.compile(r"(?:\bnear(?: to)?\b|\bopposite\b|\blandmark\s*[:=-]?|पास में|அருகில்)\s*(.+)", re.I)
AFTER = re.compile(r"(.+?)\s*(?:ke paas|ke pas|के पास|அருகில்|பக்கத்தில்)", re.I)


def address_fields(text, previous, city):
    """Merge partial corrections. Never assume a missing house number or landmark."""
    data = dict(previous)
    if city:
        data.setdefault("city", city)
    text = (
        re.sub(r"^.*?(?:[।.]\s+(?:it is )?|address:\s*)", "", text, count=1, flags=re.I)
        if re.search(r"address|galat|missing|गलत|தவறு", text, re.I)
        else text
    )
    pin = PIN.search(text)
    invalid = False
    text = re.sub(r"(?i)^.*?(?:address:|it is )\s*", "", text)
    if pin:
        data["pincode"] = pin.group()
    elif re.search(r"(?:pin|पिन)\D*\d+|(?:^|[, ])\d{5,}\s*[.]?$", text, re.I):
        data.pop("pincode", None)
        invalid = True
        text = re.sub(r"(?:pin(?:\s*code)?|पिन(?:कोड)?)?\s*\d{5,}\b", "", text, flags=re.I)
    cleaned = re.sub(r"(?i)(?:pin(?:\s*code)?|पिन(?:कोड)?|பின்கோடு)?\s*(?<!\d)[1-9][0-9]{5}(?!\d)", "", text)
    if invalid:
        cleaned = re.sub(r"[,;]\s*[^,;]*\d{5,}[^,;]*$", "", cleaned)
    cleaned = PREFIX.sub("", cleaned.strip()).strip(" ,.-")
    parts = []
    for part in re.split("[,;\n]", cleaned):
        part = part.strip(" :.-")
        if invalid and re.search(r"(?i)^(?:pin|पिन|பின்)", part):
            continue
        if not part:
            continue
        match = AFTER.search(part) or NEAR.search(part)
        if match:
            data["landmark"] = match.group(1).strip(" :.-")
            if match.start():
                parts.append(part[: match.start()].strip())
        elif part.casefold() != data.get("city", "").casefold():
            parts.append(part)
    line = ", ".join(parts)
    if pin and previous.get("line1") and not re.search(r"\d", line):
        line = ""
    if re.search(r"\d", line) and not re.search(r"\d{9,}", line):
        data["line1"] = line
    elif data.get("line1") and not pin and not data.get("landmark") and line:
        data["landmark"] = line
    if invalid:
        return data, "pin"
    if not all(data.get(k) for k in ("line1", "city", "pincode")):
        return data, "address"
    return data, None if data.get("landmark") else "landmark"


# Only fixed vocabulary can leave this process. Unknown words, names, addresses
# and numbers are discarded before a model is called.
_TERMS = frozenset(
    """
send back sender parcel do don't want keep receive package order did didn't me
cash change money card digital payment link pay now instead later tomorrow again
need help desk person support operator talk speak resolve issue available home
courier delivery dobara paisa paise chahiye nahi wapas bhejo support baat karni
मदद चाहिए भुगतान पैसे बात वापस नकद सहायता பணம் உதவி வேண்டும் அனுப்பு
""".split()
)


def suggest(settings, text):
    """Optional model routing only. Never supplies fields, confirmation or reply text."""
    from relay.integrations.sarvam.client import SarvamClient, SarvamError, parse_json_object

    if settings.model_mode != "sarvam" or not settings.sarvam_api_key:
        return None
    words = [w for w in text.lower().split() if w in _TERMS][:32]
    if len(words) < 2:
        return None
    try:
        with SarvamClient(
            settings.sarvam_api_key, base_url=settings.sarvam_base_url, timeout=settings.sarvam_timeout_s
        ) as model:
            result = model.chat(
                [
                    {
                        "role": "system",
                        "content": 'Choose a clarification for a delivery support case. Return JSON {"intent":"prepaid|rto|handoff|unknown"}. Words were filtered. If unclear use unknown.',
                    },
                    {"role": "user", "content": " ".join(words)},
                ]
            )
            choice = (parse_json_object(result.text) or {}).get("intent")
            return choice if choice in ("prepaid", "rto", "handoff") else None
    except (SarvamError, ValueError, IndexError, AttributeError, TypeError, KeyError):
        return None


def conditional(text):
    return bool(
        re.search(
            r"\b(if|unless|but|wait|instead|maybe|except|agar|lekin|ruk)\b|अगर|लेकिन|ஆனால்|என்றால்", text, re.I
        )
    )
