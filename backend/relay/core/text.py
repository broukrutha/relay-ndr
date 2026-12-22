"""One form for text from any keyboard.

Phone keyboards type digits in the local script (५६००३४, ௫௬௦௦௩௪) and curly
apostrophes ("don’t"), and Urdu ends a sentence with "۔". Everything that
reads a customer message works on `canonical(text)`, so one rule covers every
keyboard. The message itself is stored and shown exactly as it was typed.
"""

from __future__ import annotations

import unicodedata

# First digit of each script's 0-9 run.
_DIGIT_ZEROS = (
    0x0966,  # Devanagari
    0x09E6,  # Bengali, Assamese
    0x0A66,  # Gurmukhi
    0x0AE6,  # Gujarati
    0x0B66,  # Odia
    0x0BE6,  # Tamil
    0x0C66,  # Telugu
    0x0CE6,  # Kannada
    0x0D66,  # Malayalam
    0x0660,  # Arabic-Indic
    0x06F0,  # Urdu (extended Arabic-Indic)
    0x1C50,  # Ol Chiki (Santali)
    0xABF0,  # Meetei Mayek (Manipuri)
    0xFF10,  # full width
)
_CANONICAL = {zero + i: str(i) for zero in _DIGIT_ZEROS for i in range(10)}
_CANONICAL |= dict.fromkeys(map(ord, "\u2019\u2018\u02bc\u02b9\u2032\u00b4\u0060\uff07"), "'")
_CANONICAL |= dict.fromkeys(map(ord, "\u2010\u2011\u2012\u2013\u2014\u2212"), "-")
_CANONICAL |= {
    ord("۔"): "।",  # Urdu full stop
    ord("॥"): "।",
    ord("؟"): "?",
    ord("،"): ",",
    ord("؛"): ";",
    0x00A0: " ",
    0x200B: " ",  # zero-width space
    0xFEFF: " ",
}


def canonical(text: str) -> str:
    """NFC text with ASCII digits, straight apostrophes and common punctuation."""
    return unicodedata.normalize("NFC", text).translate(_CANONICAL)
