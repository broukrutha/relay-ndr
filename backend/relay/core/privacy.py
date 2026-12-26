"""Redaction for anything that leaves the process: logs, traces, model prompts.

Policy: the application never logs message text or request bodies. This
filter is a second line of defence that masks phone numbers, pincodes,
emails and long digit runs, also spelled out in words, if one slips into a
log record or into the text of an exception.
"""

from __future__ import annotations

import logging
import re
import traceback

from relay.core.spelled import ROW, short_row_after
from relay.core.text import canonical


def spoken_digits(text: str) -> bool:
    return bool(ROW.search(canonical(text)))


_PATTERNS = [
    (re.compile(r"(?<![\d.])-?\d{1,3}\.\d{3,}\s*[,;]\s*-?\d{1,3}\.\d{3,}"), "<location>"),
    (re.compile(r"(?i)\bdigi\s?pin\b\W{0,4}[2-9CFJKLMPT][2-9CFJKLMPT\s-]{8,12}"), "<location>"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"), "<email>"),
    (re.compile(r"(?:\+?91[\s-]?)?(?<!\d)[6-9]\d{4}[\s-]?\d{5}(?!\d)"), "<phone>"),
    (re.compile(r"(?<!\d)\d{6}(?!\d)"), "<pincode>"),
    (re.compile(r"(?<!\d)\d{7,}(?!\d)"), "<digits>"),
    (ROW, "<digits>"),
    (re.compile(r"(?i)bearer\s+[\w.\-~+/]+=*"), "Bearer <redacted>"),
]


# Record ids (random UUIDs) carry no personal data; masking digit runs inside
# them would only break the audit trail, so they are left as they are.
_UUID = re.compile(r"(\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b)")


def local_voice_only(actor: str, template: str | None, text: str) -> bool:
    """Free-form replies, address read-backs and the delivery person's name stay on the device."""
    return actor != "bot" or not template or template in ("confirm_address", "courier_known") or redact(text) != text


def _redact_part(text: str) -> str:
    for pattern, replacement in _PATTERNS:
        text = pattern.sub(replacement, text)
    return text


def redact(text: str) -> str:
    parts = _UUID.split(text)
    return "".join(part if i % 2 else _redact_part(part) for i, part in enumerate(parts))


# Payment secrets a customer may type into chat, in any script Relay reads.
# Relay never asks for them; they are masked before a message is stored,
# parsed or shown to anyone.
def _words(latin: str, indian: str) -> str:
    """English words as whole words; Indian-script ones may carry endings."""
    return rf"(?:\b(?:{latin})\b|{'|'.join(w.replace('_', r'[ .-]?') for w in indian.split())})"


_CARD = _words(
    r"card|debit|credit|visa|master\s*card|rupay|amex",
    "कार्ड डेबिट क्रेडिट কার্ড কাৰ্ড ডেবিট ক্রেডিট ਕਾਰਡ ਡੈਬਿਟ ਕ੍ਰੈਡਿਟ કાર્ડ ડેબિટ ક્રેડિટ କାର୍ଡ ଡେବିଟ କ୍ରେଡିଟ கார்ட் டெபிட் கிரெடிட் "
    "కార్డ్ కార్డు డెబిట్ క్రెడిట్ ಕಾರ್ಡ್ ಡೆಬಿಟ್ ಕ್ರೆಡಿಟ್ കാർഡ് ഡെബിറ്റ് ക്രെഡിറ്റ് کارڈ ڈیبٹ کریڈٹ",
)
_ATM = _words(r"atm", "एटीएम এটিএম ਏਟੀਐਮ એટીએમ ଏଟିଏମ ஏடிஎம் ఏటీఎం ಎಟಿಎಂ എടിഎം اے_ٹی_ایم")
_CVV = _words(r"cvv2?|cvc", "सी_वी_वी সি_ভি_ভি ਸੀ_ਵੀ_ਵੀ સી_વી_વી ସି_ଭି_ଭି சி_வி_வி సీ_వీ_వీ సి_వి_వి ಸಿ_ವಿ_ವಿ സി_വി_വി سی_وی_وی")
_OTP = _words(
    r"otp|one[\s-]?time[\s-]?password",
    "ओ_टी_पी ও_টি_পি ਓ_ਟੀ_ਪੀ ઓ_ટી_પી ଓ_ଟି_ପି ஓ_டி_பி ஒ_டி_பி ఓ_టీ_పీ ఓ_టి_పి ఒ_టి_పి ಒ_ಟಿ_ಪಿ ಓ_ಟಿ_ಪಿ ഒ_ടി_പി او_ٹی_پی",
)
_UPI = _words(r"upi", "यू_पी_आई ইউ_পি_আই ਯੂ_ਪੀ_ਆਈ યુ_પી_આઈ યુ_પી_આઇ ୟୁ_ପି_ଆଇ யு_பி_ஐ யூ_பி_ஐ యూ_పీ_ఐ యు_పి_ఐ ಯು_ಪಿ_ಐ യു_പി_ഐ یو_پی_آئی")
_PIN = r"(?:pin\b|पिन|पीन|পিন|ਪਿੰਨ|ਪਿਨ|પિન|ପିନ|பின்|పిన్|ಪಿನ್|പിൻ|پن)"
_EXPIRY = _words(
    r"exp(?:iry)?|valid\s*(?:thru|till|upto)",
    "एक्सपायर এক্সপায়ার মেয়াদ ਐਕਸਪਾਇਰ એક્સપાયર ଏକ୍ସପାଇର எக்ஸ்பைர காலாவதி ఎక్స్‌పైర ఎక్స్పైర ಎಕ್ಸ್‌ಪೈರ ಎಕ್ಸ್ಪೈರ എക്സ്പയറ എക്സ്‌പയറ ایکسپائر",
)
_CARD_CONTEXT = re.compile(rf"(?i){_CARD}|{_ATM}")
_DIGIT_RUN = re.compile(r"(?<!\d)(?:\d[ -]?){11,18}\d(?!\d)")  # 12-19 digits, single spaces or dashes
_OF = r"[\s-]?(?:[^\s\d,.;:!?।()/-]{1,4}\s)?"  # "ATM ka PIN"; a comma ends it ("near SBI ATM, PIN 560034")
_SMALL = r"(?:\W{0,3}(?:is|the|my|ye|yeh|hai|mera|meri|यह|ये|है|मेरा|मेरी)\b){0,3}\W{0,3}"
_SECRET_FIELDS = tuple(
    re.compile(rf"(?i)(?P<before>{before})(?P<secret>{secret})(?P<after>{after})")
    for before, secret, after in (
        (rf"{_CVV}\D{{0,12}}", r"\d{3,4}(?!\d)", ""),
        (rf"{_OTP}\D{{0,16}}", r"\d{4,8}(?!\d)", ""),
        ("", r"(?<!\d)\d{4,8}(?!\d)", rf"{_SMALL}{_OTP}"),  # "482913 is my OTP"
        (rf"(?:(?:{_UPI}|{_CARD}){_OF}{_PIN}|\bm[\s-]?pin\b)\D{{0,12}}", r"\d{4,6}(?!\d)", ""),
        # an ATM is also a landmark: six digits after it are a postal PIN
        (rf"{_ATM}{_OF}{_PIN}\D{{0,12}}", r"\d{4}(?!\d)", ""),
        (rf"{_EXPIRY}\D{{0,8}}", r"\d{1,2}\s*/\s*\d{2,4}", ""),
    )
)
# "my OTP is four five six seven"
_SPELLED_SECRETS = (
    short_row_after(rf"(?:{_CVV}|{_OTP})\D{{0,16}}?"),
    short_row_after(rf"(?:(?:{_UPI}|{_CARD}|{_ATM}){_OF}{_PIN}|\bm[\s-]?pin\b)\D{{0,12}}?"),
    short_row_after(rf"{_CARD}[\s-]?(?:number|no|num|नंबर|नम्बर)?\D{{0,12}}?(?={ROW.pattern.removeprefix('(?i)')})"),
)


def _luhn(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch) * (2 if i % 2 else 1)
        total += d - 9 if d > 9 else d
    return total % 10 == 0


def mask_payment_data(text: str) -> tuple[str, bool]:
    """Mask card numbers, CVV, OTP, UPI/ATM PIN and expiry dates.

    A 12-19 digit run counts as a card number when the message talks about a
    card, or when it is a Luhn-valid 15-16 digit number. Returns the masked
    text and whether anything was masked; a text without secrets comes back
    exactly as it was typed. A six-digit postal PIN is untouched."""
    typed, text = text, canonical(text)
    found = False

    def card(match: re.Match) -> str:
        nonlocal found
        digits = re.sub(r"\D", "", match.group())
        if _CARD_CONTEXT.search(text) or (len(digits) in (15, 16) and _luhn(digits)):
            found = True
            return "[card number removed]"
        return match.group()

    out = _DIGIT_RUN.sub(card, text)
    for pattern in _SECRET_FIELDS:
        out, count = pattern.subn(lambda m: f"{m['before']}[removed]{m['after']}", out)
        found = found or count > 0
    for pattern in _SPELLED_SECRETS:
        out, count = pattern.subn(lambda m: f"{m['before']}[removed]", out)
        found = found or count > 0
    return (out, True) if found else (typed, False)


class RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:  # noqa: BLE001 - never let logging crash the app
            message = str(record.msg)
        # Logging formatters append the raw exception *after* message filters.
        # Retain the class for diagnosis, never exception text, SQL or values.
        if record.exc_info:
            kind = getattr(record.exc_info[0], "__name__", "Exception")
            frames = " > ".join(
                f"{frame.f_code.co_name}:{line}" for frame, line in traceback.walk_tb(record.exc_info[2])
            )
            message = f"{message} ({kind}) Traceback {frames}"
            record.exc_info = None
        record.exc_text = None
        record.msg = redact(message)
        record.args = None
        if record.stack_info:
            record.stack_info = redact(record.stack_info)
        return True


def configure_logging(level: int = logging.INFO) -> None:
    root = logging.getLogger()
    if not any(isinstance(f, RedactingFilter) for f in root.filters):
        root.addFilter(RedactingFilter())
    # The web server prints an unhandled exception through its own logger.
    servers = [logging.getLogger(name) for name in ("uvicorn", "uvicorn.error", "uvicorn.access")]
    for handler in [*root.handlers, *(h for server in servers for h in server.handlers)]:
        if not any(isinstance(f, RedactingFilter) for f in handler.filters):
            handler.addFilter(RedactingFilter())
    root.setLevel(level)
    # These print every request URL. For a push notification the URL is the
    # private address of somebody's browser; for the TMS it holds the AWB.
    for client in ("httpx", "httpcore"):
        logging.getLogger(client).setLevel(logging.WARNING)


def mask_awb(awb: str) -> str:
    return f"…{awb[-4:]}" if len(awb) > 4 else awb
