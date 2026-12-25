"""The word lists of a language become search patterns when its first message is read.
On a new server process that customer would wait for it, so it is done beforehand."""

from __future__ import annotations

import sys
from datetime import datetime

from relay.conversation import intents, questions
from relay.conversation.languages import supported
from relay.conversation.nlu import parse
from relay.core.clock import IST


def warm_up() -> None:
    now, turns = datetime.now(IST), sys.getswitchinterval()
    sys.setswitchinterval(0.0005)  # requests that arrive meanwhile get their turn ten times as often
    try:
        for language in supported():
            for text in ("hello", "yes, tomorrow evening", "house 5, near the temple, 411014"):
                said = parse(text, now, language)
                intents.intent(said)
                questions.topic(said)
    finally:
        sys.setswitchinterval(turns)
