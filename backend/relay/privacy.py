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
    (re.compile(r"(?:\+?91[\s-]?)?(?<!\d)[6-9]\d{9}(?!\d)"), "<phone>"),
    (re.compile(r"(?<!\d)\d{6}(?!\d)"), "<pincode>"),
    (re.compile(r"(?<!\d)\d{7,}(?!\d)"), "<digits>"),
    (re.compile(r"(?i)bearer\s+[\w.\-~+/]+=*"), "Bearer <redacted>"),
]


def redact(text: str) -> str:
    for pattern, replacement in _PATTERNS:
        text = pattern.sub(replacement, text)
    return text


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
