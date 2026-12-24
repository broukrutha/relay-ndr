"""What Relay writes around a conversation: the chat page, notifications and
emails. One file per language in words/, all with the same keys.

The replies themselves are in templates.py and packs/.
"""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path

from relay.conversation.languages import supported

WORDS = Path(__file__).with_name("words")


@cache
def phrases(language: str | None) -> dict[str, str]:
    code = language if language in supported() else "en"
    return json.loads((WORDS / f"{code}.json").read_text(encoding="utf-8"))


def phrase(key: str, language: str | None, **values: object) -> str:
    return phrases(language)[key].format(**values)
