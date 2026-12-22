"""The same 30 acceptance scenarios in every language that has a language pack.

acceptance.csv asks for English, Hinglish, Hindi and Tamil (test_acceptance.py).
Relay speaks more languages than that, and one engine serves them all, so each
one has to pass the same scenarios with the same assertions. The customer's
side is in turns/<code>.json.
"""

from __future__ import annotations

import inspect

import pytest
from sqlalchemy import select

from relay.conversation.languages import packs
from relay.db.models import Conversation
from tests.acceptance import test_acceptance as acceptance
from tests.acceptance.utterances import MORE_LANGS, NO_CUSTOMER_TURNS, U, t
from tests.acceptance.vocabulary import script_problem

SCENARIOS = {
    int(name.split("_")[1]): function
    for name, function in vars(acceptance).items()
    if name.startswith("test_") and name.split("_")[1].isdigit()
}


@pytest.mark.parametrize("number", sorted(SCENARIOS))
@pytest.mark.parametrize("lang", MORE_LANGS)
def test_scenario(lang, number, request, sf):
    scenario = SCENARIOS[number]
    fixtures = [name for name in inspect.signature(scenario).parameters if name != "lang"]
    scenario(lang, **{name: request.getfixturevalue(name) for name in fixtures})
    with sf() as session:
        assert set(session.scalars(select(Conversation.language))) == {lang}, "the chat changed its language"


def test_every_language_pack_has_every_scenario():
    assert set(MORE_LANGS) == set(packs())
    assert set(SCENARIOS) == set(range(1, 31))
    for lang in MORE_LANGS:
        for key in U:
            assert script_problem(t(key, lang), lang) != "another script is mixed in", (lang, key)
    assert {int(key.split(".")[0]) for key in U} | NO_CUSTOMER_TURNS == set(SCENARIOS)
