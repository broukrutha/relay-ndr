"""A customer message can arrive twice: the reply to the first delivery is
lost, and the customer presses Send again. The private chat sends a ref with
each message and reuses it for a resend, so the message is processed once.
The evaluator routes take only {"text"} and are unchanged."""

import threading

import pytest
from sqlalchemy import func, select

from relay.core.capability import chat_key
from relay.db.models import Action, Event, Message
from tests.support.factories import seed_ndr, start

REF = "3f9c2a1b7d4e4f0a9b8c7d6e5f4a3b2c"


def _open(client, engine, fake, tenant_key):
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key)["awb"])
    headers = {"Authorization": "Bearer " + chat_key(engine.vault, cid)}
    return cid, lambda body: client.post("/api/chat/" + cid, headers=headers, json=body)


def _count(sf, cid, actor):
    with sf() as db:
        return db.scalar(
            select(func.count()).select_from(Message).where(Message.conversation_id == cid, Message.actor == actor)
        )


def test_a_resent_message_is_processed_once(client, engine, fake, tenant_key, sf):
    cid, send = _open(client, engine, fake, tenant_key)
    first = send({"text": "tomorrow evening", "ref": REF})
    again = send({"text": "tomorrow evening", "ref": REF})
    assert first.status_code == again.status_code == 200
    assert again.json()["chat"]["messages"] == first.json()["chat"]["messages"]
    assert _count(sf, cid, "customer") == 1
    with sf() as db:
        kinds = db.scalars(select(Event.kind).where(Event.conversation_id == cid)).all()
    assert kinds.count("message.received") == 1 and kinds.count("message.duplicate_ignored") == 1


def test_resending_yes_after_a_lost_reply_books_once_and_shows_the_booking(client, engine, fake, tenant_key, sf):
    cid, send = _open(client, engine, fake, tenant_key)
    send({"text": "tomorrow evening", "ref": "a" * 32})
    send({"text": "yes", "ref": "b" * 32})  # imagine this reply never reached the phone
    shown = send({"text": "yes", "ref": "b" * 32}).json()["chat"]["messages"]
    assert len(fake.writes("/reattempt")) == 1
    assert sum(m["actor"] == "customer" and m["text"] == "yes" for m in shown) == 1
    assert shown[-1]["actor"] == "bot"  # the booking reply from the first delivery


def test_two_deliveries_at_the_same_moment_store_one_message(client, engine, fake, tenant_key, sf):
    cid, send = _open(client, engine, fake, tenant_key)
    send({"text": "tomorrow evening", "ref": "c" * 32})
    barrier, errors = threading.Barrier(2), []

    def deliver():
        try:
            barrier.wait()
            engine.handle_customer_message(cid, "yes", ref="d" * 32)
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=deliver) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    assert _count(sf, cid, "customer") == 2
    assert len(fake.writes("/reattempt")) == 1
    with sf() as db:
        assert db.scalar(select(func.count()).select_from(Action)) == 1


def test_the_same_words_with_a_new_ref_are_a_new_message(client, engine, fake, tenant_key, sf):
    cid, send = _open(client, engine, fake, tenant_key)
    send({"text": "hello", "ref": "e" * 32})
    send({"text": "hello", "ref": "f" * 32})
    send({"text": "hello"})
    assert _count(sf, cid, "customer") == 3


@pytest.mark.parametrize("ref", ["short", "has space here!", "x" * 65, "../../etc/passwd", "<script>1</script>"])
def test_malformed_refs_are_refused(client, engine, fake, tenant_key, sf, ref):
    cid, send = _open(client, engine, fake, tenant_key)
    assert send({"text": "hello", "ref": ref}).status_code == 422
    assert _count(sf, cid, "customer") == 0


def test_the_evaluator_contract_is_unchanged(client, fake, tenant_key, sf):
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key)["awb"])
    for _ in range(2):
        r = client.post(f"/api/eval/conversations/{cid}/messages", json={"text": "hello", "ref": REF})
        assert r.status_code == 200 and set(r.json()) == {"messages"}
    assert _count(sf, cid, "customer") == 2
