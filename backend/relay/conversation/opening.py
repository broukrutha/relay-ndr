"""Only local copy can open a reply. The model may select a feeling, never
invent a commitment. Unknown choices leave the ordinary response untouched.
"""
from __future__ import annotations

from datetime import datetime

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
# Older providers may return a sentence. Accept only an exact catalogue match
# and return the local string, never the provider's untrusted text.
_VARIANTS = {
    "en": ("I'm sorry to hear that, I hope she feels better.", "You're right, that must be frustrating.",
           "That sounds like a lot at once."),
    "te": ("పర్వాలేదు, అర్థమైంది.",),
}


def _normal(text: str) -> str:
    return canonical(text).strip().rstrip(".!।۔").casefold()


def checked(said: object, language: str, now: datetime, before: str = "") -> str | None:
    if not isinstance(said, str) or not said or len(said) > 130:
        return None
    local = _CHOICES.get(language, {})
    text = local.get(said)
    if not text:
        choices = (*local.values(), *_VARIANTS.get(language, ()))
        text = next((s for s in choices if _normal(s) == _normal(said)), None)
    return text if text and _normal(text) not in _normal(before) else None
