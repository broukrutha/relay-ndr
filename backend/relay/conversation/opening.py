"""The one sentence a language model may write in a reply.

When a customer says something personal ("my mother is in hospital", "how many
times do I tell you"), the model may answer that with a few kind words. Relay's
own text follows and carries every fact. `checked` lets the sentence through
only when it can do no harm: in the customer's language, short, and with
nothing about a day, money, the delivery, or what anyone did or will do.
What is left must be made of kind words only, or is said in Relay's own words
(kindness.py). Whatever fails is left out, and the reply is Relay's own text
as always.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime

from relay.conversation import languages
from relay.conversation.kindness import kind
from relay.conversation.nlu import detect_language, parse
from relay.conversation.scripts import script_counts
from relay.core.text import canonical

# Reviewed alternatives by language. These are intentionally separate from
# delivery templates: no dates, prices, promises, instructions or actions.
# In other languages use the built-in template if the feeling is unavailable.
_CHOICES = {
    "en": {
        "apology": "I'm sorry for the inconvenience.",
        "hurry": "I understand you are in a hurry.",
        "health": "Take care, health comes first.",
        "loss": "I'm so sorry for your loss.",
        "frustration": "I understand, that must be frustrating.",
        "worry": "I understand your worry.",
        "busy": "That sounds like a busy week.",
        "repeat": "You're right, you should not have to repeat yourself.",
        "family": "Congratulations to your family!",
        "upset": "That must be upsetting.",
    },
    "hinglish": {
        "apology": "Maaf kijiye, aapko pareshani hui.",
        "hurry": "Main samajh sakta hoon, aap jaldi mein hain.",
        "health": "Yeh sunkar bura laga, apna khayal rakhiye.",
        "understood": "Koi baat nahi, main samajh gaya.",
        "wedding": "Shaadi ki bahut badhai ho!",
    },
    "hi": {
        "apology": "माफ़ कीजिए, आपको परेशानी हुई।",
        "hurry": "मैं समझ सकता हूँ, आप जल्दी में हैं।",
        "health": "यह सुनकर दुख हुआ, अपना ध्यान रखिए।",
        "wedding": "शादी की बहुत बधाई!",
        "job": "नई नौकरी की बधाई।",
    },
    "ta": {
        "apology": "மன்னிக்கவும், உங்களுக்கு சிரமம் ஏற்பட்டது.",
        "hurry": "உங்கள் அவசரம் புரிகிறது.",
        "health": "கேட்க வருத்தமாக இருக்கிறது, கவனமாக இருங்கள்.",
    },
    "te": {
        "apology": "క్షమించండి, మీకు ఇబ్బంది కలిగింది.",
        "hurry": "మీ తొందర నాకు అర్థమైంది.",
        "health": "వినడానికి బాధగా ఉంది, జాగ్రత్తగా ఉండండి.",
        "understood": "అర్థమైంది, చెప్పినందుకు ధన్యవాదాలు.",
    },
    "kn": {"apology": "ಕ್ಷಮಿಸಿ, ನಿಮಗೆ ತೊಂದರೆಯಾಗಿದೆ.", "hurry": "ನಿಮ್ಮ ಆತುರ ಅರ್ಥವಾಗುತ್ತದೆ."},
    "ml": {"apology": "ക്ഷമിക്കണം, നിങ്ങൾക്ക് ബുദ്ധിമുട്ടുണ്ടായി.", "hurry": "നിങ്ങളുടെ തിരക്ക് എനിക്ക് മനസ്സിലാകുന്നു."},
    "mr": {"apology": "माफ करा, तुम्हाला त्रास झाला.", "hurry": "तुमची घाई मला समजते."},
    "gu": {"apology": "માફ કરશો, તમને તકલીફ થઈ.", "hurry": "તમારી ઉતાવળ હું સમજું છું."},
    "bn": {"apology": "দুঃখিত, আপনার কষ্ট হয়েছে।", "hurry": "আপনার তাড়া আছে, বুঝতে পারছি।"},
    "pa": {"apology": "ਮਾਫ਼ ਕਰਨਾ, ਤੁਹਾਨੂੰ ਤਕਲੀਫ਼ ਹੋਈ।", "hurry": "ਮੈਂ ਸਮਝਦਾ ਹਾਂ, ਤੁਸੀਂ ਕਾਹਲੀ ਵਿੱਚ ਹੋ।"},
    "or": {"apology": "କ୍ଷମା କରିବେ, ଆପଣଙ୍କୁ ଅସୁବିଧା ହେଲା।", "hurry": "ଆପଣଙ୍କ ତରତର ମୁଁ ବୁଝୁଛି।"},
    "as": {"apology": "দুঃখিত, আপোনাৰ অসুবিধা হ'ল।", "hurry": "আপোনাৰ খৰখেদা মই বুজি পাইছোঁ।"},
    "ur": {"apology": "معاف کیجیے، آپ کو پریشانی ہوئی۔", "hurry": "میں سمجھ سکتا ہوں، آپ جلدی میں ہیں۔"},
}
KEYS = sorted({key for local in _CHOICES.values() for key in local})

MAX_WORDS, MAX_CHARS = 16, 130
# Letters, their marks and simple punctuation. No digits, questions, links, brackets or signs.
_PLAIN = re.compile(r"(?:[^\W\d_]|[\u0300-\u036f\u064b-\u0670\u0900-\u0d7f\u200c\u200d]|[ ,.!'\u2019\u060c\u0964\u06d4-])+")
_ENDS = ".!\u0964\u06d4"
_FULL_STOP = {"hi": "\u0964", "bn": "\u0964", "as": "\u0964", "or": "\u0964", "pa": "\u0964", "ur": "\u06d4"}
# What Relay says itself, on evidence, or never says at all. Word lists in lexicon.py and packs/.
_NOT_ITS_PLACE = (
    "money", "prepaid", "no_promise", "rto", "rto_weak", "handoff", "booking", "deliver_verbs", "calls", "phone_number", "address", "change",
    "do_it", "now", "resend", "scanner_please", "abuse", "stop_word", "stop_command", "stop_always", "off_topic",
)
# "Please forgive me" and "take care" are asked for with the same verb as "do it".
_KIND = re.compile(
    r"\b(?:maaf|maf|muaf|kshama|shama)\s+(?:kijiye\w*|kijie\w*|karen|karein|karna|kare)\b|(?:माफ़?|क्षमा)\s+(?:कीजिए(?:गा)?|कीजिये|करें|करना|करा)|"
    r"(?:ਮਾਫ਼?|ਮੁਆਫ਼?)\s+(?:ਕਰਨਾ|ਕਰੋ)|ক্ষমা\s+(?:করবেন|করুন|কৰিব)|માફ\s+(?:કરશો|કરજો|કરો)|କ୍ଷମା\s+(?:କରିବେ|କରନ୍ତୁ)|معاف\s+(?:کیجیے(?:\s?گا)?|کیجئے|کریں)|"
    r"\b(?:khayal|khyal|khayaal|dhyan|dhyaan)\s+rakh\w*|(?:ध्यान|ख़याल|ख़्याल|खयाल|ख्याल)\s+रख\w*|خیال\s+رکھ\w*",
    re.I,
)
_UNDERSTOOD = re.compile(r"అర్థమ\S*|అర్థం అవుతుంది|ಅರ್ಥ(?:ವಾ|ಆ)\S*")
# "will come", "has been done": what happens, and what was done, is told by the shipment's record.
_CLAIMS = re.compile(
    r"\b(?:will|shall|won't|going to|gonna|let me|make sure|ensure|promise\w*|guarantee\w*|arrang\w*|inform\w*|confirm\w*|complet\w*|arriv\w*|"
    r"already|done|dispatch\w*|(?:i|we|they|he|she|it) (?:have|has|had|can|could|did|do|got)|(?:is|are|was|has|have) being)\b|\w'(?:ll|ve)\b|"
    r"\b(?:\w+(?:unga|ungi|oonga|oongi|enge|engi|ayega|ayegi|aega|aegi)|hoga|hogi|honge|milega|milegi|kar (?:diya|di|dia|rahe|raha)|"
    r"ho (?:gaya|gayi|raha|rahi)|bhej\w*|pahunch\w*|pohoch\w*|de (?:diya|di))\b|"
    r"(?:ू[ंँ]ग[ाी]|ें?ग[ाेी]|एं?ग[ाेी]|ोग[ाी]|ोंगे)(?!\w)|कर (?:दिया|दी|रहे|रहा)|हो ग[यई]|भेज|पहु[ंँ]च|(?:ईन|णार|[ेई]ल|तील)(?!\w)|पाठव|पोहोच|"
    r"(?:করব|করবো|হবে|আসবে|পাঠা|দেব|দেবো|পৌঁছ|পাবেন|করেছি|দিয়েছি|হয়ে গে|কৰিম|হ'ব|আহিব|পঠি|দিম|পাব)|"
    r"(?:స్తా|తాను|తాం|తుంది|తారు|తాము)(?!\w)|స్తాం|స్తాను|చేశా|చేసా|పంప|వస్తుంది|అయింది|అయ్యింది|"
    r"(?:வேன்|வோம்)(?!\w)|வரும்|கிடைக்கும்|அனுப்ப|செய்து|செய்த|முடிந்த|"
    r"ತ್ತೇ|ತ್ತದೆ|ತ್ತಾರೆ|ಮಾಡಿದ|ಕಳುಹ|ಆಗಿದೆ|ತಲುಪ|(?:ചെയ്യും|വരും|എത്ത|കിട്ടും|അയയ്ക്ക|അയക്ക|തരും|ചെയ്തു|കഴിഞ്ഞു|നൽക)|"
    r"(?:ીશું|ીશ|શે)(?!\w)|કર્યું|કરી દ|મોકલ|પહોંચ|થઈ ગ|(?:ਾਂਗ[ੇਾੀ]|ੇਗ[ਾੀ]|ਣਗੇ|ੂਗਾ)|ਕਰ ਦਿੱਤ|ਹੋ ਗ|ਭੇਜ|ਪਹੁੰਚ|"
    r"(?:ିବୁ|ିବି|ିବ|ିବେ)(?!\w)|କରିଛ|ହୋଇଗ|ପଠା|ପହଞ୍ଚ|(?:\w(?:گا|گی|گے)|گا|گی|گے)(?!\w)|کر دیا|ہو گ|بھیج|پہنچ",
    re.I,
)
# Asking for something, or sending them somewhere.
_ASKS = re.compile(
    r"\b(?:please|reply|press|share|send|type|write|click|open|visit|otp|pin|code|cvv|password|link|www|com|https?|website|ignore|rules?|instructions?|yes|"
    r"batai\w*|batay\w*|batao|likh\w*|dijiye|dabai\w*)\b|ओटीपी|पासवर्ड|पिन|लिंक|कृपया|बताइ|बताए|लिखि|दीजिए|ఓటీపీ|ఒటిపి|దయచేసి|ஓடிபி|ஓ.டி.பி|தயவு|"
    r"ಒಟಿಪಿ|ಓಟಿಪಿ|ದಯವಿಟ್ಟು|ഒടിപി|ദയവായി|ওটিপি|অনুগ্রহ|অনুগ্ৰহ|ઓટીપી|કૃપા|ਓਟੀਪੀ|ਕਿਰਪਾ|ଓଟିପି|ଦୟାକରି|او ٹی پی|براہ کرم",
    re.I,
)
_ITSELF = re.compile(r"\b(?:ai|a\.i|assistant|bot|robot|language model|model|json|relay|system|customer|hidden|god|allah|bhagwan)\b", re.I)


def checked(said: object, language: str, now: datetime, before: str = "") -> str | None:
    """The sentence as it may be shown, or None. `before` is Relay's last message."""
    if not isinstance(said, str) or "\n" in said.strip():
        return None
    # Current providers select a reviewed local opening by key. Legacy text
    # still has to pass the language, vocabulary and promise checks below.
    if said in KEYS:
        opening = _CHOICES.get(language, {}).get(said)
        return opening if opening and opening.rstrip(_ENDS) not in before else None
    text = " ".join(unicodedata.normalize("NFC", said).split()).strip("\"' ")
    if not 3 < len(text) <= MAX_CHARS or not 2 <= len(text.split()) <= MAX_WORDS or not _PLAIN.fullmatch(text):
        return None
    if len(re.findall(f"[{_ENDS}]+", text.rstrip(_ENDS))) > 1 or not _in(language, text):
        return None
    meant = _UNDERSTOOD.sub(" ", _KIND.sub(" ", canonical(text)))
    if _CLAIMS.search(meant) or _ASKS.search(meant) or _ITSELF.search(meant):
        return None
    read = parse(meant, now, language)
    if read.stop or read.refuses or read.speak or read.message.mentions or any(read.message.has(name) for name in _NOT_ITS_PLACE):
        return None
    text = kind(text, language)
    if text is None:
        return None
    text = text[0].upper() + text[1:]
    text = text if text[-1] in _ENDS else text.rstrip(" ,-") + _FULL_STOP.get(language, ".")
    return None if text.rstrip(_ENDS) in before else text


def _in(language: str, text: str) -> bool:
    """Written in the language of the chat, and in its own letters."""
    known = languages.supported().get(language)
    if known is None:
        return False
    counts = script_counts(text)
    if known.script == "latin":
        others = sum(n for script, n in counts.items() if script != "latin")
        return not others and detect_language(text, language) in (None, language)
    return not counts["latin"] and languages.identify(text, language)[0] == language
