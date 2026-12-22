"""Redaction for anything that leaves the process: logs, traces, model prompts.

Policy: the application never logs message text or request bodies. This
filter is a second line of defence that masks phone numbers, pincodes,
emails and long digit runs if one slips into a log record.
"""

from __future__ import annotations

import logging
import re

_PATTERNS = [
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"), "<email>"),
    (re.compile(r"(?:\+?91[\s-]?)?(?<!\d)[6-9]\d{4}[\s-]?\d{5}(?!\d)"), "<phone>"),
    (re.compile(r"(?<!\d)\d{6}(?!\d)"), "<pincode>"),
    (re.compile(r"(?<!\d)\d{7,}(?!\d)"), "<digits>"),
    (re.compile(r"(?i)bearer\s+[\w.\-~+/]+=*"), "Bearer <redacted>"),
]


# Record ids (random UUIDs) carry no personal data; masking digit runs inside
# them would only break the audit trail, so they are left as they are.
_UUID = re.compile(r"(\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b)")


def _redact_part(text: str) -> str:
    for pattern, replacement in _PATTERNS:
        text = pattern.sub(replacement, text)
    return text


def redact(text: str) -> str:
    parts = _UUID.split(text)
    return "".join(part if i % 2 else _redact_part(part) for i, part in enumerate(parts))


# Payment secrets a customer may type into chat. Relay never asks for them;
# they are masked before a message is stored, parsed or shown to anyone.
_CARD_CONTEXT = re.compile(r"(?i)\b(?:card|debit|credit|visa|master\s*card|rupay|amex|atm)\b")
_DIGIT_RUN = re.compile(r"(?<!\d)(?:\d[ -]?){11,18}\d(?!\d)")  # 12-19 digits, single spaces or dashes
_SECRET_FIELDS = (
    re.compile(r"(?i)\b(cvv2?|cvc)\b(\W{0,5})(\d{3,4})(?!\d)"),
    re.compile(r"(?i)\b(otp|one[\s-]?time[\s-]?password)\b(\D{0,12})(\d{4,8})(?!\d)"),
    re.compile(r"(?i)\b((?:upi|atm|card|m)[\s-]?pin)\b(\D{0,12})(\d{4,6})(?!\d)"),
    re.compile(r"(?i)\b(exp(?:iry)?|valid\s*(?:thru|till|upto))\b(\W{0,5})(\d{1,2}\s*/\s*\d{2,4})"),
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
    text and whether anything was masked. A six-digit postal PIN is untouched."""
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
        out, count = pattern.subn(lambda m: f"{m.group(1)}{m.group(2)}[removed]", out)
        found = found or count > 0
    return out, found


class RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:  # noqa: BLE001 - never let logging crash the app
            message = str(record.msg)
        record.msg = redact(message)
        record.args = None
        return True


def configure_logging(level: int = logging.INFO) -> None:
    root = logging.getLogger()
    if not any(isinstance(f, RedactingFilter) for f in root.filters):
        root.addFilter(RedactingFilter())
    for handler in root.handlers:
        if not any(isinstance(f, RedactingFilter) for f in handler.filters):
            handler.addFilter(RedactingFilter())
    root.setLevel(level)


def mask_awb(awb: str) -> str:
    return f"…{awb[-4:]}" if len(awb) > 4 else awb
