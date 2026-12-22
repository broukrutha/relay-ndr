"""Language tags used across RELAY and their Sarvam (BCP-47) codes.

RELAY tags are short and stable (`en`, `hinglish`, `hi`, `ta`, `te`, ...).
`hinglish` is Hindi in Latin script: Sarvam speaks it as hi-IN with
`output_script="roman"`.

Script detection is deterministic and offline (Unicode blocks), so a
customer writing in Telugu script is recognised even with no provider.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Language:
    tag: str
    sarvam: str
    name: str
    native_name: str
    script: str  # ISO 15924
    tts: bool  # Sarvam TTS (bulbul) supports it
    stt: bool  # Sarvam STT (saaras) supports it


LANGUAGES: dict[str, Language] = {
    lang.tag: lang
    for lang in (
        Language("en", "en-IN", "English", "English", "Latn", True, True),
        Language("hinglish", "hi-IN", "Hinglish", "Hinglish", "Latn", True, True),
        Language("hi", "hi-IN", "Hindi", "हिन्दी", "Deva", True, True),
        Language("ta", "ta-IN", "Tamil", "தமிழ்", "Taml", True, True),
        Language("te", "te-IN", "Telugu", "తెలుగు", "Telu", True, True),
        Language("kn", "kn-IN", "Kannada", "ಕನ್ನಡ", "Knda", True, True),
        Language("ml", "ml-IN", "Malayalam", "മലയാളം", "Mlym", True, True),
        Language("mr", "mr-IN", "Marathi", "मराठी", "Deva", True, True),
        Language("gu", "gu-IN", "Gujarati", "ગુજરાતી", "Gujr", True, True),
        Language("bn", "bn-IN", "Bengali", "বাংলা", "Beng", True, True),
        Language("pa", "pa-IN", "Punjabi", "ਪੰਜਾਬੀ", "Guru", True, True),
        Language("or", "od-IN", "Odia", "ଓଡ଼ିଆ", "Orya", True, True),
        Language("ur", "ur-IN", "Urdu", "اردو", "Arab", False, True),
        Language("as", "as-IN", "Assamese", "অসমীয়া", "Beng", False, True),
    )
}

# Sarvam code -> RELAY tag (hi-IN maps to Devanagari Hindi; Hinglish is decided by script)
FROM_SARVAM = {lang.sarvam: lang.tag for lang in LANGUAGES.values() if lang.tag != "hinglish"}

# Unicode blocks -> RELAY tag. Devanagari is ambiguous (Hindi/Marathi); Hindi is the default.
_SCRIPT_BLOCKS: tuple[tuple[int, int, str], ...] = (
    (0x0900, 0x097F, "hi"),
    (0x0980, 0x09FF, "bn"),
    (0x0A00, 0x0A7F, "pa"),
    (0x0A80, 0x0AFF, "gu"),
    (0x0B00, 0x0B7F, "or"),
    (0x0B80, 0x0BFF, "ta"),
    (0x0C00, 0x0C7F, "te"),
    (0x0C80, 0x0CFF, "kn"),
    (0x0D00, 0x0D7F, "ml"),
    (0x0600, 0x06FF, "ur"),
)


def script_language(text: str) -> str | None:
    """The language whose script dominates `text`, or None for Latin/other.
    Needs at least two letters of a script so a stray character does not flip it."""
    counts: dict[str, int] = {}
    for ch in text:
        cp = ord(ch)
        for lo, hi, tag in _SCRIPT_BLOCKS:
            if lo <= cp <= hi:
                counts[tag] = counts.get(tag, 0) + 1
                break
    if not counts:
        return None
    tag, n = max(counts.items(), key=lambda kv: kv[1])
    return tag if n >= 2 else None


def to_sarvam(tag: str | None) -> str:
    lang = LANGUAGES.get(tag or "en")
    return lang.sarvam if lang else "en-IN"


def supported(tag: str | None) -> bool:
    return (tag or "") in LANGUAGES


def speaks(tag: str | None) -> bool:
    """Whether Sarvam has a voice for the language."""
    lang = LANGUAGES.get(tag or "")
    return bool(lang and lang.tts)
