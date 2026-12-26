"""STOP is read even when the customer has used up their messages for this minute."""

from __future__ import annotations

import pytest

from relay.api.routes.chat import MESSAGES_PER_MINUTE
from relay.core.capability import chat_key
from tests.support.factories import seed_ndr, start


@pytest.mark.parametrize("words", ["STOP", "please opt me out", "मैसेज मत भेजो", "enna contact panna vendam"])
def test_a_stop_is_read_after_too_many_messages(client, engine, fake, tenant_key, words):
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    login = {"Authorization": "Bearer " + chat_key(engine.vault, cid)}
    for n in range(MESSAGES_PER_MINUTE):
        assert client.post(f"/api/chat/{cid}", json={"text": f"hmm {n}", "ref": f"message-{n:04}"}, headers=login).status_code == 200
    assert client.post(f"/api/chat/{cid}", json={"text": "tomorrow evening", "ref": "message-late"}, headers=login).status_code == 429
    stopped = client.post(f"/api/chat/{cid}", json={"text": words, "ref": "message-stop"}, headers=login)
    assert stopped.status_code == 200
    assert [w.path.rsplit("/", 1)[-1] for w in fake.writes("")] == ["opt-out"]
