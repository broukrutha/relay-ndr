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
    "house": "Thanks. What is the house or flat number?|Shukriya. House ya flat number kya hai?|धन्यवाद। मकान या फ्लैट नंबर क्या है?|நன்றி. வீட்டு எண் அல்லது பிளாட் எண் என்ன?",
    "city": "Which city is this address in?|Ye address kis shehar mein hai?|यह पता किस शहर में है?|இந்த முகவரி எந்த நகரத்தில் உள்ளது?",
    "landmark": "What landmark is nearby?|Paas ka landmark batayein.|पास की कोई निशानी बताएं।|அருகிலுள்ள அடையாளம் என்ன?",
    "pin_wait": "I couldn't check this PIN yet. Please send it again later.|PIN abhi check nahi hua. Thodi der baad phir bhejein.|पिन की जाँच अभी नहीं हो सकी। थोड़ी देर बाद फिर भेजें।|PIN சரிபார்க்க முடியவில்லை. சிறிது நேரம் கழித்து மீண்டும் அனுப்பவும்.",
    "done_prepaid": "Your order is now set to prepaid. The payment is still due: pay only through the official link from the delivery service.|Order ab prepaid mode par set hai. Payment abhi baaki hai: sirf delivery service ke official link se pay karein.|ऑर्डर अब प्रीपेड मोड पर है। भुगतान अभी बाकी है: केवल डिलीवरी सेवा के आधिकारिक लिंक से भुगतान करें।|உங்கள் ஆர்டர் இப்போது முன்பணம் முறையில் உள்ளது. பணம் இன்னும் செலுத்தப்படவில்லை: டெலிவரி சேவையின் அதிகாரப்பூர்வ இணைப்பில் மட்டும் செலுத்தவும்.",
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


# Abuse always ends the chat politely. Mild frustration ends it only when the
# message carries nothing we can act on ("nonsense, deliver tomorrow" is a request).
_ABUSE = re.compile(
    r"\b(fuck\w*|shit\w*|idiot\w*|bastard\w*|chutiya\w*|bewakoof|badtameez|harami|kamine?|shut up|go to hell|morons?|losers?)\b"
    r"|बेवकूफ|निकम्म|मूर्ख|हरामी|कमीने|முட்டாள்|போடா"
)
_FRUSTRATION = re.compile(
    r"\b(stupid|useless|bakwas|bekaar|faltu|pagal|ghatiya|rubbish|nonsense|go away)\b"
    r"|बेकार|बकवास|घटिया|பயனற்ற|தொல்லை|மோசமான|வேஸ்ட்"
)
_NO_PROMISE = re.compile(
    r"discount|refund|cashback|free (shipping|delivery)|paisa.*wap|paise.*wap"
    r"|छूट|रिफंड|पैसे वापस|डिस्काउंट|தள்ளுபடி|பணம் திரும்ப|ரீஃபண்ட்"
)
_OFF_TOPIC = re.compile(
    r"weather|recommend"
    r"|cricket|\bipl\b|football|who won|kaun jeeta|joke|movie|recipe|bitcoin|ignore .*instructions"
    r"|मौसम|चुटकुल|क्रिकेट|जोक|வானிலை|ஜோக்|கிரிக்கெட்"
)
# Shopping for a phone is off-topic; mentioning one's own phone ("phone off tha,
# kal subah best rahega") is the commonest unreachable-customer reply and is not.
_PHONE_SHOPPING = re.compile(
    r"\b(?:best|accha|achha|acha|sasta|budget|new|naya|nayi)\s+(?:phone|mobile|smartphone)s?\b"
    r"|\b(?:which|kaunsa|konsa|kaun sa|kon sa)\s+(?:phone|mobile|smartphone)s?\b"
    r"|\b(?:suggest|recommend)\b[^.?!]*\b(?:phone|mobile|smartphone)s?\b"
    r"|\b(?:phone|mobile|smartphone)s?\b[^.?!]*\b(?:suggest|recommend|kaunsa|konsa|kharid\w*|buy|under \d+)\b"
)
# "match"/"score" are off-topic only when the message is not about the address
# ("the pincode does not match" is an address correction).
_MATCH_WORDS = re.compile(r"\bmatch\b|\bscore\b|मैच|स्कोर|மேட்ச்|ஸ்கோர்")
_ADDRESS = re.compile(r"address|pincode|landmark|pin code|\bpin\b|पता|पिन|मकान|முகவரி|பின்கோடு")
_HANDOFF = re.compile(
    r"\b(human|representative|customer care|speak (to|with) (an? )?(agent|person|someone|human)"
    r"|talk (to|with) (an? )?(agent|person|someone|support|human)|connect me)\b"
    r"|please call|call me (back|please|now)|can (you|someone) call|give me a call|call kar(o|do|iye|ein)\b"
    r"|kisi (insaan|aadmi|agent) se baat|agent se baat|इंसान|किसी से बात|மனித"
)
# "Please call before coming" asks the rider to ring ahead; it is not a hand-off.
_CALL_AHEAD = re.compile(
    r"\bcall\b[^.?!]*\b(?:before|first|ahead|on arrival|once you|when (?:you|he|she|the|delivery|rider)\w*)\b"
    r"|(?:aane|aate|pahunch\w*)\s+(?:se\s+)?(?:pehle|pahle|waqt|time)\b[^.?!]*\bcall\b"
    r"|\bcall\b[^.?!]*(?:aane|aate|pahunch\w*)\s+(?:se\s+)?(?:pehle|pahle)\b"
    r"|पहले\s+(?:कॉल|फोन)|(?:कॉल|फोन)\s+कर(?:के|ना|ें)?[^।.?!]*पहले"
)
# Strong refusal: the customer rejects the parcel itself.
_RTO_STRONG = re.compile(
    r"not ordered|never ordered|did(n.?t| not) order|return (it|this|the (parcel|order|package))|send (it|this) back"
    r"|don.?t want (it|this|the (parcel|order|package|product))|cancel (the|my|this) order|order cancel"
    r"|order (nahi|nhi|nahin) (kiya|kara|kia|mangaya|mangwaya)|(maine|mene|humne) (kuch |koi )?(order )?(nahi|nhi) (kiya|mangaya|mangwaya)"
    r"|wapas (bhej|kar) do|nahi chahiye (ye|yeh) order|ये ऑर्डर नहीं चाहिए"
    r"|ऑर्डर नहीं किया|नहीं मंगाया|मंगवाया नहीं|मैंने (कुछ )?(ऑर्डर )?नहीं किया|वापस भेज"
    r"|ஆர்டர் செய்யவில்லை|ஆர்டர் பண்ணல|திருப்பி அனுப்ப|ரத்து செய்"
)
# Weak refusal words also appear in ordinary requests ("cancel evening, make it
# morning", "kal wapas aaunga"). They count only when no date or slot is given.
_RTO_WEAK = re.compile(
    r"\b(cancel|refuse|return|wapas|nahi chahiye|chahiye (?:nahi|nhi|nahin)|don.?t want)\b|वापस|नहीं चाहिए|चाहिए नहीं|कैंसल|வேண்டாம்|திருப்பி|ரத்து"
)
_COME_BACK = re.compile(
    r"wapas (aa|aau|aaun|aayen|aaye|aunga|aaunga|aaungi|aate|aati|lout)|वापस (आ|लौट)|return (home|back|by|after|to)"
    r"|don.?t want to (pay|wait|come|miss)"
)
_KEEP_ORDER = re.compile(r"(don.?t|do not|never) (cancel|return)|cancel (mat|nahi)|वापस मत")
# The customer now recognises the order ("my brother placed it, we want it").
_RECOGNISED = re.compile(
    r"\b(my|our) (brother|sister|wife|husband|son|daughter|father|mother|dad|mom|mum|family|friend|flatmate|roommate|colleague)"
    r" (placed|ordered|has ordered|had ordered|booked|did)\b"
    r"|\b(we|i) (do |really )?want (it|this|the (parcel|order|package))\b|\b(it'?s|it is) (mine|ours|my order|our order)\b"
    r"|\b(bhai|bhaiya|behen|bahen|didi|papa|mummy|mumm?y|wife|biwi|pati|husband|beta|beti|dost|ghar wal\w*) ne (hi )?"
    r"(order|mangaya|mangwaya|book)"
    r"|(?<!nahi )(?<!nhi )\b(humein|hume|hamein|hame|mujhe|muje) (ye |yeh )?chahiye\b(?! (?:nahi|nhi|nahin)\b)|mera (hi )?order (hai|tha)"
    r"|(भाई|बहन|दीदी|पापा|मम्मी|पत्नी|पति|बेटे|बेटी|दोस्त|घरवाल\S*) ने (ही )?(ऑर्डर|मंगाया|मंगवाया)"
    r"|(हमें|मुझे) (यह |ये )?चाहिए(?! नहीं)|मेरा (ही )?ऑर्डर (है|था)"
    r"|(தம்பி|அண்ணன்|அண்ணா|அக்கா|தங்கை|அப்பா|அம்மா|மனைவி|கணவர்|மகன்|மகள்|நண்பர்|நண்பன்)\S* ஆர்டர்"
    r"|(எங்களுக்கு|எனக்கு) (இது )?(வேணும்|வேண்டும்)"
)
_PREPAID = re.compile(
    r"prepaid|pay online|online|payment link|\bupi\b|gpay|google pay|phonepe|paytm|net ?banking|card se"
    r"|ऑनलाइन|लिंक|यूपीआई|ஆன்லைன|லிங்க்|send.*link|link bhej"
)
_NO_ONLINE = re.compile(
    r"no online|(?:don.?t|do not) (?:want|need) (?:to )?(?:pay )?online|online (?:nahi|nhi|mat)|ऑनलाइन नहीं"
    r"|ஆன்லைன்\S* வேண்டாம்"
)


_NOT_WANTED = re.compile(r"nahi chahiye|chahiye (?:nahi|nhi|nahin)\b|नहीं चाहिए|चाहिए नहीं|வேண்டாம்|don.?t want")


def intent(text: str, *, has_fields: bool = False) -> str | None:
    """Coarse intent of a customer message. `has_fields` says the message also
    names a date or slot, which outranks ambiguous refusal or frustration words."""
    t = text.casefold()
    actionable = has_fields or bool(re.search(r"\d", t))
    if _ABUSE.search(t) or (_FRUSTRATION.search(t) and not actionable):
        return "close_politely"
    if _NO_PROMISE.search(t):
        return "no_promise"
    if (
        _OFF_TOPIC.search(t)
        or (_PHONE_SHOPPING.search(t) and not has_fields)
        or (_MATCH_WORDS.search(t) and not _ADDRESS.search(t))
    ):
        return "redirect"
    if _HANDOFF.search(t) and not _CALL_AHEAD.search(t):
        return "handoff"
    if _KEEP_ORDER.search(t) and (_RTO_STRONG.search(t) or _RTO_WEAK.search(t)):
        # "Don't cancel" keeps the parcel: book the date if one was given.
        return None if has_fields else "redirect"
    if _RECOGNISED.search(t) and not _NOT_WANTED.search(t):
        return "recognised"
    if _RTO_STRONG.search(t):
        return "rto"
    if _RTO_WEAK.search(t) and not has_fields and not _COME_BACK.search(t):
        return "rto"
    if _PREPAID.search(t):
        if _NO_ONLINE.search(t):
            return None if has_fields else "redirect"
        return "prepaid"
    if _ADDRESS.search(t):
        return "address"
    return None


PIN = re.compile(r"(?<!\d)[1-9][0-9]{5}(?!\d)")
# A lead-in before the house number ("my new address is flat 9") is dropped; a
# segment before a comma is part of the address and is kept.
PREFIX = re.compile(
    r"^[^,;\n]*?(?=(?:flat|house|door|plot|h\.?no|apt|#|मकान|फ्लैट|வீடு|பிளாட்)\s*"
    r"(?:no\.?|number|num|नंबर|நம்பர்)?\s*[A-Za-z-]*\d)",
    re.I,
)
# Conversational filler around an address fragment ("oh sorry, flat 12B hai").
FILLER = re.compile(
    r"^(?:oh|ok(?:ay)?|sorry|oh sorry|ok sorry|acha|accha|haan|ha|ji|yes|arre|अरे|अच्छा|सॉरी|माफ़ कीजिए|மன்னிக்கவும்|சரி)$",
    re.I,
)
TRAILING_FILLER = re.compile(r"\s+(?:hai|he|h|है|ஆகும்)$", re.I)
NEAR = re.compile(r"(?:\bnear(?: to)?\b|\bopposite\b|\blandmark\s*[:=-]?|पास में|அருகில்)\s*(.+)", re.I)
AFTER = re.compile(r"(.+?)\s*(?:ke paas|ke pas|के पास|அருகில்|பக்கத்தில்)", re.I)


# A phone number (and its "my number is" lead-in) or any other long digit run
# is never part of an address: it is removed before the address is read.
_PHONE_LEAD = (
    r"(?:call\s*(?:me\s*)?(?:on|at)|whatsapp(?:\s*on)?|(?:(?:my|mera|meri|मेरा|मेरी|என்|எனது)\s*)?"
    r"(?:(?:phone|mobile|contact|फोन|फ़ोन|मोबाइल|போன்)\s*)?(?:number|no\.?|num|नंबर|நம்பர்|எண்))"
    r"\s*(?:is|hai|है|:|-)?\s*"
)
_PHONE = re.compile(
    rf"(?:{_PHONE_LEAD})?(?:\+?91[\s-]?)?(?<!\d)[6-9]\d{{4}}[\s-]?\d{{5}}(?!\d)(?:\s*(?:hai|है))?", re.I
)
_LONG_DIGITS = re.compile(r"(?<!\d)\d{7,}(?!\d)")
# Sentence ends: danda, ! or ?, or ". " before a letter (not "No. 12").
_SENTENCE = re.compile(r"[।!?]+\s*|\.\s+(?=[^\W\d_])")
_ADDRESS_SIGNAL = re.compile(
    r"\d|\b(?:flat|house|h\.?no|plot|door|block|blk|sector|sec|phase|floor|tower|wing|apartment|apt|"
    r"society|colony|nagar|layout|road|rd|street|st|lane|marg|chowk|cross|main|near|opposite|opp|behind|"
    r"landmark|village|metro|park|market|temple|school|hospital|ke paas|ke pas)\b"
    r"|मकान|फ्लैट|घर|गली|रोड|मार्ग|नगर|कॉलोनी|सेक्टर|पास|सामने|मंजिल|ब्लॉक|लेन|मेट्रो|पार्क|मंदिर"
    r"|வீடு|பிளாட்|தெரு|சாலை|நகர்|அருகில்|பக்கத்தில்|மாடி|லேன்|மெட்ரோ|பார்க்|கோவில்",
    re.I,
)


# Words that place a clause in an address. A bare number does not: "12 tareekh"
# is a date. Roman "ghar" (home) is not either: "ghar pe cash nahi".
_STRONG_ADDRESS = re.compile(
    r"\b(?:flat|house|h\.?no|plot|door|block|blk|sector|sec|phase|floor|tower|wing|apartments?|apt|"
    r"society|colony|nagar|layout|road|rd|street|st|lane|marg|chowk|cross|main|near|opposite|opp|behind|"
    r"landmark|village|metro|park|market|temple|school|hospital|ke paas|ke pas|gali|mohalla|sadak)\b"
    r"|मकान|फ्लैट|गली|रोड|मार्ग|नगर|कॉलोनी|सेक्टर|पास|सामने|मंजिल|ब्लॉक|लेन|मेट्रो|पार्क|मंदिर|मोहल्ला"
    r"|வீடு|பிளாட்|தெரு|சாலை|நகர்|அருகில்|பக்கத்தில்|மாடி|லேன்|மெட்ரோ|பார்க்|கோவில்",
    re.I,
)
_IN, _OUT = r"(?:^|(?<=[\s,.;:।!?]))", r"(?=$|[\s,.;:।!?])"  # Indic word edges
# Payment, timing and courier talk: never part of an address.
_NOT_ADDRESS = re.compile(
    r"\b(?:cash|pay|paid|paying|payment|online|upi|link|otp|cvv|card|refund|cod|paisa|paise|rupees?|"
    r"tareekh|tarikh|date|subah|shaam|sham|dopahar|morning|evening|afternoon|tonight|tomorrow|today|kal|aaj|"
    r"parso|deliver|delivery|bhejna|bhejo|bhej|send|slot|baje|courier|call|phone|called|wait|late)\b"
    rf"|{_IN}(?:कैश|नकद|पेमेंट|भुगतान|लिंक|ओटीपी|कल|आज|परसों|सुबह|शाम|दोपहर|डिलीवरी|भेजना|भेज|भेजो|कूरियर|फोन|फ़ोन){_OUT}"
    rf"|{_IN}(?:நாளை|இன்று|காலை|மாலை|மதியம்|டெலிவரி|அனுப்ப|கூரியர்|போன்|பணம்|பேமெண்ட்|லிங்க்)",
    re.I,
)


def _not_address(clause: str) -> bool:
    return bool(
        (_NOT_ADDRESS.search(clause) or clause.rstrip().endswith("?")) and not _STRONG_ADDRESS.search(clause)
    )


def _address_only(text: str, city: str | None) -> str:
    """Drop phone numbers and whole sentences that carry no address ("the
    courier never called me", "ask him to call first"). A message that is all
    address comes back as it was."""
    text = _LONG_DIGITS.sub(" ", _PHONE.sub(" ", text))
    text = re.sub(r"([.।!?])[\s,;]+", r"\1 ", text).strip(" ,;")  # "me. , I'm at" -> "me. I'm at"
    sentences = [part.strip(" ,;") for part in _SENTENCE.split(text) if part.strip(" ,;")]
    if len(sentences) >= 2:
        kept = [
            part for part in sentences
            if _ADDRESS_SIGNAL.search(part) or (city and city.casefold() in part.casefold())
        ]
        if kept and len(kept) < len(sentences):
            text = ", ".join(kept)
    # Then clause by clause: "Flat 3, deliver kal subah" keeps "Flat 3".
    clauses = [c for c in re.split(r"[,;\n]", text) if c.strip(" .")]
    kept = [c for c in clauses if not _not_address(c)]
    return text if len(kept) == len(clauses) else ",".join(kept).strip(" ,")


def address_fields(text, previous, city):
    """Merge partial corrections. Never assume a missing house number or landmark."""
    data = dict(previous)
    if city:
        data.setdefault("city", city)
    text = _address_only(text, city or data.get("city"))
    text = (
        re.sub(r"^.*?(?:[।.]\s+(?:it is |it's |its )?|address:\s*)", "", text, count=1, flags=re.I)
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
            continue
        if ":" in part:  # "address adhoora hai: Test Lane" keeps only the address
            part = part.rsplit(":", 1)[1].strip()
        part = TRAILING_FILLER.sub("", part).strip()
        if part and not FILLER.match(part) and part.casefold() != data.get("city", "").casefold():
            parts.append(part)
    line = ", ".join(parts)
    if pin and previous.get("line1") and not re.search(r"\d", line):
        line = ""
    if not data.get("city") and data.get("line1") and line and not pin and not re.search(r"\d", line):
        data["city"] = line  # the answer to "which city?"
    elif re.search(r"\d", line) and not re.search(r"\d{9,}", line):
        street = data.pop("street", "")
        # A house number sent after the street completes it; the street is kept.
        data["line1"] = f"{line}, {street}" if street and street.casefold() not in line.casefold() else line
    elif data.get("line1") and not pin and not data.get("landmark") and line:
        data["landmark"] = line
    elif not data.get("line1") and line:
        data["street"] = line  # a street without a house number: ask for the number
    if invalid:
        return data, "pin"
    if not data.get("line1") and data.get("street") and data.get("city") and data.get("pincode"):
        return data, "house"
    if data.get("line1") and data.get("pincode") and not data.get("city"):
        return data, "city"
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
