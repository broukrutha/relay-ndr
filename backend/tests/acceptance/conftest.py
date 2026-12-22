"""Fixtures shared by the acceptance scenarios."""

from __future__ import annotations

import pytest


@pytest.fixture
def restart(new_engine):
    """A restarted worker process (own pool and worker id); pools are closed afterwards."""
    made = []

    def build(**overrides):
        engine = new_engine(**overrides)
        made.append(engine)
        return engine

    yield build
    for engine in made:
        bind = engine.sf.kw.get("bind")
        if bind is not None:
            bind.dispose()
