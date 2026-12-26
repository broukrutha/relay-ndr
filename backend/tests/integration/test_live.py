"""Pages are told about a change when it happens, and only about that."""

from __future__ import annotations

import asyncio
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, func, select, text

from relay.api.app import create_app
from relay.core.capability import chat_key
from relay.core.clock import SystemClock
from relay.db.models import Message
from relay.db.session import make_session_factory, snapshot
from relay.live import presence
from relay.live.pulse import LAST, Pulse
from relay.live.updates import pack
from tests.support.factories import practice_chat, say, seed_ndr, start

OPS = {"Authorization": "Bearer ops-test-token"}


@pytest.fixture
def public(settings, sf, clock, transport):
    app = create_app(settings, session_factory=sf, clock=clock, public_demo=True, tms_transport=transport)
    with TestClient(app) as client:
        yield client


@pytest.fixture
def chat(client, engine, fake, tenant_key):
    cid, _ = engine.start_conversation(tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"], channel="chat")
    return cid, {"Authorization": "Bearer " + chat_key(engine.vault, cid)}


def held(client, path, headers, **params):
    """Ask for updates in the background; result() gives (response, seconds it took)."""
    def ask():
        began = time.monotonic()
        response = client.get(path, headers=headers, params={"wait": 10, **params})
        return response, time.monotonic() - began

    pool = ThreadPoolExecutor(1)
    future = pool.submit(ask)
    time.sleep(0.8)  # it is waiting now
    assert not future.done()
    return future


def test_a_waiting_chat_gets_an_operator_reply_at_once(client, chat):
    cid, me = chat
    client.post(f"/api/ops/conversations/{cid}/takeover", headers=OPS, json={})
    first = client.get(f"/api/chat/{cid}/updates", headers=me).json()
    waiting = held(client, f"/api/chat/{cid}/updates", me, since=first["version"])
    client.post(f"/api/ops/conversations/{cid}/reply", headers=OPS, json={"text": "Hello, this is the team."})
    response, took = waiting.result(5)
    assert response.json()["chat"]["messages"][-1]["text"] == "Hello, this is the team."
    assert took < 2.5


def test_a_waiting_desk_sees_the_customer_write_type_and_ask_for_a_person(client, chat):
    cid, me = chat
    params = {"case": cid, "view": "active"}
    now = client.get("/api/ops/updates", headers=OPS, params=params).json()
    assert set(now) == {"version", "queue", "metrics", "case"}

    waiting = held(client, "/api/ops/updates", OPS, since=now["version"], **params)
    client.post(f"/api/chat/{cid}/presence", headers=me, json={"typing": True})
    typing = waiting.result(5)[0].json()
    assert set(typing) == {"version", "case"} and typing["case"]["customer"]["typing"]

    waiting = held(client, "/api/ops/updates", OPS, since=typing["version"], **params)
    client.post(f"/api/chat/{cid}", headers=me, json={"text": "I want to talk to a person"})
    asked = waiting.result(5)[0].json()
    assert asked["case"]["state"] == "escalated"
    assert asked["queue"]["counts"]["needs"] == 1 and asked["queue"]["items"] == []  # it left this tab
    assert asked["metrics"]["escalated"] == 1 and asked["queue"]["counts"]["waiting"] == 1
    client.post(f"/api/ops/conversations/{cid}/takeover", headers=OPS, json={})
    taken = client.get("/api/ops/updates", headers=OPS).json()  # an operator has it: still work, no longer news
    assert taken["metrics"]["escalated"] == 1 and taken["queue"]["counts"] == {**asked["queue"]["counts"], "waiting": 0}


def test_nothing_new_is_an_empty_answer(client, chat):
    cid, me = chat
    version = client.get(f"/api/chat/{cid}/updates", headers=me).json()["version"]
    for wait in (0, 0.6):
        quiet = client.get(f"/api/chat/{cid}/updates", headers=me, params={"since": version, "wait": wait})
        assert quiet.status_code == 204 and quiet.content == b"" and quiet.headers["cache-control"] == "no-store"
    assert client.get(f"/api/chat/{cid}/updates", headers=me, params={"since": "junk,chat:0"}).status_code == 200


def test_another_chat_does_not_end_the_wait(client, chat, engine, fake, tenant_key):
    cid, me = chat
    other, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    version = client.get(f"/api/chat/{cid}/updates", headers=me).json()["version"]
    waiting = held(client, f"/api/chat/{cid}/updates", me, since=version, wait=2)
    say(client, other, "tomorrow morning")
    response, took = waiting.result(5)
    assert response.status_code == 204 and took > 1.9


def test_a_practice_desk_hears_only_its_own_shipments(public, chat):
    cid, desk, _, send = practice_chat(public, "CUSTOMER_NOT_REACHABLE", "en")
    version = public.get("/api/preview/updates", headers=desk).json()["version"]
    waiting = held(public, "/api/preview/updates", desk, since=version)
    _, _, _, stranger = practice_chat(public, "CUSTOMER_NOT_REACHABLE", "en", browser="b" * 32)
    stranger("tomorrow morning")
    time.sleep(0.7)
    assert not waiting.done()
    send("tomorrow morning")
    assert waiting.result(5)[0].json()["queue"]["items"][0]["conversation_id"] == cid


def test_updates_need_the_same_key_as_everything_else(client, public, chat):
    cid, me = chat
    for path, headers, code in (
        (f"/api/chat/{cid}/updates", {}, 403), (f"/api/chat/{cid}/updates", OPS, 403),
        ("/api/ops/updates", {}, 401), ("/api/ops/updates", me, 401), ("/api/preview/updates", OPS, 401),
    ):
        assert public.get(path, headers=headers).status_code == code, path
    assert client.post(f"/api/chat/{cid}/presence", json={"typing": True}).status_code == 403
    for bad in ({"wait": 26}, {"wait": -1}, {"seen": -1}, {"since": "x" * 300}, {"wait": "nan"}):
        assert client.get(f"/api/chat/{cid}/updates", headers=me, params=bad).status_code == 422, bad


# -- presence ------------------------------------------------------------------

def test_seen_online_and_typing(client, chat, sf, clock):
    cid, me = chat
    see = lambda: client.get(f"/api/ops/conversations/{cid}", headers=OPS).json()  # noqa: E731
    assert see()["customer"] == {"online": False, "typing": None, "seen": 0, "last": None}
    newest = see()["messages"][-1]["id"]
    client.get(f"/api/chat/{cid}/updates", headers=me, params={"seen": 10**15})  # a browser cannot claim more
    assert see()["customer"] == {"online": True, "typing": None, "seen": newest, "last": None}
    client.post(f"/api/chat/{cid}/presence", headers=me, json={"typing": True})
    assert see()["customer"]["typing"]
    clock.advance(seconds=7)
    assert see()["customer"] == {"online": True, "typing": None, "seen": newest, "last": None}
    client.get(f"/api/chat/{cid}/updates", headers=me, params={"seen": 1})  # reading never goes backwards
    assert see()["customer"]["seen"] == newest
    client.post(f"/api/chat/{cid}/presence", headers=me, json={"left": True})
    gone = see()["customer"]
    assert not gone["online"] and gone["last"]


def test_the_customer_sees_when_a_person_has_read_and_is_typing(client, chat):
    cid, me = chat
    see = lambda: client.get(f"/api/chat/{cid}", headers=me).json()  # noqa: E731
    client.post(f"/api/chat/{cid}", headers=me, json={"text": "hello there"})
    assert see()["read"] == see()["messages"][-1]["id"] and see()["agent"] is None  # Relay reads at once
    client.post(f"/api/ops/conversations/{cid}/takeover", headers=OPS, json={})
    client.post(f"/api/chat/{cid}", headers=me, json={"text": "are you a person?"})
    sent = see()["messages"][-1]["id"]
    assert see()["read"] < sent
    client.get("/api/ops/updates", headers=OPS, params={"case": cid, "seen": sent})
    client.post(f"/api/ops/conversations/{cid}/presence", headers=OPS, json={"typing": True})
    assert see()["read"] == sent and see()["agent"]["online"] and see()["agent"]["typing"]
    client.post(f"/api/ops/conversations/{cid}/reply", headers=OPS, json={"text": "Yes, how can I help?"})
    client.post(f"/api/ops/conversations/{cid}/release", headers=OPS, json={})
    assert see()["agent"] is None


@pytest.mark.parametrize("side", ["customer", "desk"])
def test_a_closed_page_is_gone_although_its_request_is_still_held(client, chat, sf, clock, side):
    cid, me = chat
    headers, page, mine = {
        "customer": (me, f"/api/chat/{cid}", {}),
        "desk": (OPS, f"/api/ops/conversations/{cid}", {"case": cid}),
    }[side]
    path = f"/api/chat/{cid}/updates" if side == "customer" else "/api/ops/updates"

    def online():
        with sf() as session:
            return presence.view(session, clock, cid, side)["online"]

    version = client.get(path, headers=headers, params=mine).json()["version"]
    waiting = held(client, path, headers, since=version, seen=1, wait=2, **mine)
    for _ in range(40):
        if online():
            break
        time.sleep(0.05)
    assert online()
    client.post(page + "/presence", headers=headers, json={"left": True})  # wakes the held request
    waiting.result(5)
    assert not online()


def test_checking_in_does_not_wake_the_other_side(sf, clock, chat):
    cid, _ = chat

    def changed():
        with sf() as db:
            return db.scalar(text("SELECT changed_at FROM presence"))

    presence.here(sf, clock, cid, "customer", 1)
    before = changed()
    for _ in range(4):
        clock.advance(seconds=20)
        presence.here(sf, clock, cid, "customer", 1)
    assert changed() == before
    clock.advance(seconds=60)  # was away, is back
    presence.here(sf, clock, cid, "customer", 1)
    assert changed() > before


# -- the pulse -------------------------------------------------------------------

def _listen(pulse, act, *, concerns=lambda change: True, seconds=1.5):
    async def run():
        with pulse.listen(concerns) as ear:
            assert await ear.wait(3)  # baseline
            await asyncio.get_running_loop().run_in_executor(None, act)
            return await ear.wait(seconds)

    return asyncio.run(run())


def _event(db, cid, kind="test"):
    return db.execute(text(
        "INSERT INTO events (tenant_id, conversation_id, kind, actor, detail, created_at)"
        " SELECT tenant_id, id, :kind, 'system', '{}', now() FROM conversations WHERE id = :cid RETURNING id"
    ), {"cid": cid, "kind": kind}).scalar_one()


def test_a_transaction_that_commits_late_is_still_heard(sf, chat):
    """Its event id is smaller than one already seen, so "id > last" would miss it."""
    cid, _ = chat
    pulse = Pulse(sf, gap_s=0.1)
    slow = sf()
    early = _event(slow, cid)
    with sf.begin() as quick:
        assert _event(quick, cid) > early
    assert _listen(pulse, slow.commit)
    slow.close()


def test_a_rolled_back_change_and_silence_wake_nobody(sf, chat):
    cid, _ = chat

    def undo():
        with sf() as db:
            _event(db, cid)
            db.rollback()

    assert not _listen(Pulse(sf, gap_s=0.1), undo, seconds=0.8)


def test_a_burst_larger_than_one_look_wakes_everyone(sf, chat):
    cid, _ = chat

    def many():
        with sf.begin() as db:
            for _ in range(LAST + 5):
                _event(db, cid)

    assert _listen(Pulse(sf, gap_s=0.1), many, concerns=lambda change: False)


def test_the_pulse_recovers_from_a_lost_connection_and_rests_without_listeners(sf, chat):
    cid, _ = chat
    pulse = Pulse(sf, gap_s=0.05, linger_s=0.2)

    def cut_then_write():
        with sf.begin() as db:
            db.execute(text(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity"
                " WHERE pid <> pg_backend_pid() AND datname = current_database() AND query LIKE '%FROM presence%'"
            ))
        time.sleep(0.3)
        with sf.begin() as db:
            _event(db, cid)

    assert _listen(pulse, cut_then_write, seconds=3)
    time.sleep(0.6)
    assert not pulse._running and "relay-pulse" not in {t.name for t in threading.enumerate() if not t.daemon}
    assert not _listen(pulse, lambda: None, seconds=0.3)  # and starts again


def test_a_look_at_nothing_new_sends_almost_nothing(sf, chat, database_url):
    """An open page looks three times a second. The free database counts what it
    sends, and a hundred rows each time would use it up in 85 hours a month."""
    cid, _ = chat

    def write(times=1):
        with sf.begin() as db:
            for _ in range(times):
                _event(db, cid)

    write(LAST)
    own, sent = make_session_factory(database_url), []  # nobody else looks through this one
    event.listen(own.kw["bind"], "after_cursor_execute", lambda connection, cursor, *_: sent.append(cursor.rowcount))
    pulse = Pulse(own, gap_s=0.02)
    assert not _listen(pulse, lambda: None, seconds=0.5)
    assert len(sent) > 8 and sum(sent) < LAST + 5 + len(sent)  # the rows once, then one line for each look
    assert _listen(pulse, write)  # and a change is heard as before


def test_eighty_open_chats_wait_on_one_connection(settings, database_url, transport, chat, engine):
    """Held requests must not use up threads or database connections."""
    cid, me = chat
    sf = make_session_factory(database_url)
    app = create_app(settings, session_factory=sf, clock=SystemClock(), tms_transport=transport)
    with TestClient(app) as client:
        version = client.get(f"/api/chat/{cid}/updates", headers=me).json()["version"]
        with ThreadPoolExecutor(80) as pool:
            asked = [
                pool.submit(client.get, f"/api/chat/{cid}/updates", headers=me, params={"since": version, "wait": 12})
                for _ in range(80)
            ]
            time.sleep(2)
            assert sf.kw["bind"].pool.checkedout() == 1
            assert not any(a.done() for a in asked)
            began = time.monotonic()
            client.post(f"/api/ops/conversations/{cid}/takeover", headers=OPS, json={})
            assert all(a.result(8).json()["chat"]["human_takeover"] for a in asked)
            assert time.monotonic() - began < 6


# -- small rules --------------------------------------------------------------------

def test_a_flood_of_messages_is_stopped(client, chat, clock):
    cid, me = chat
    send = lambda: client.post(f"/api/chat/{cid}", headers=me, json={"text": "hm"}).status_code  # noqa: E731
    assert [send() for _ in range(21)] == [200] * 20 + [429]
    clock.advance(seconds=61)
    assert send() == 200


def test_an_operator_reply_sent_twice_is_stored_once(client, chat):
    cid, me = chat
    client.post(f"/api/ops/conversations/{cid}/takeover", headers=OPS, json={})
    for _ in range(2):
        body = {"text": "On it.", "ref": "r" * 32}
        assert client.post(f"/api/ops/conversations/{cid}/reply", headers=OPS, json=body).status_code == 200
    assert [m["text"] for m in client.get(f"/api/chat/{cid}", headers=me).json()["messages"]].count("On it.") == 1


def test_pack_sends_only_what_differs():
    import json

    first = json.loads(pack({"a": {"n": 1}, "b": [1]}))
    assert first["a"] == {"n": 1} and first["b"] == [1]
    assert pack({"a": {"n": 1}, "b": [1]}, first["version"]) is None
    second = json.loads(pack({"a": {"n": 2}, "b": [1]}, first["version"]))
    assert set(second) == {"version", "a"}


def test_writing_ends_with_the_message_it_announced(client, chat):
    cid, me = chat
    customer = lambda: client.get(f"/api/ops/conversations/{cid}", headers=OPS).json()["customer"]  # noqa: E731
    client.post(f"/api/chat/{cid}/presence", headers=me, json={"typing": True})
    assert customer()["typing"]
    client.post(f"/api/chat/{cid}", headers=me, json={"text": "I want to talk to a person"})
    assert not customer()["typing"] and customer()["online"]
    client.post(f"/api/chat/{cid}/presence", headers=me, json={"typing": True})
    assert customer()["typing"]  # the next message, a moment later

    team = lambda: client.get(f"/api/chat/{cid}", headers=me).json()["agent"]  # noqa: E731
    client.post(f"/api/ops/conversations/{cid}/takeover", headers=OPS, json={"agent": "Meera"})
    client.post(f"/api/ops/conversations/{cid}/presence", headers=OPS, json={"typing": True})
    assert team()["typing"]
    client.post(f"/api/ops/conversations/{cid}/reply", headers=OPS, json={"text": "Hello, how can I help?", "agent": "Meera"})
    assert not team()["typing"] and team()["online"]
    assert customer()["typing"]  # a reply says nothing about the other side


def test_a_long_message_keeps_showing_as_being_written(client, chat, clock):
    """Each signal reaches the open page, which drops the line 6.5 s after the last one."""
    cid, me = chat
    write = lambda: client.post(f"/api/chat/{cid}/presence", headers=me, json={"typing": True})  # noqa: E731
    look = lambda since: client.get("/api/ops/updates", headers=OPS, params={"case": cid, "since": since})  # noqa: E731
    write()
    first = look("").json()
    assert first["case"]["customer"]["typing"]
    assert look(first["version"]).status_code == 204
    clock.advance(seconds=3)
    write()
    again = look(first["version"])
    assert again.status_code == 200 and again.json()["case"]["customer"]["typing"]


def test_one_update_shows_one_moment(client, chat, sf):
    """Rows, totals and the open case are separate queries; a change between two must not split them."""
    cid, me = chat
    count = select(func.count()).select_from(Message).where(Message.conversation_id == cid)
    with snapshot(sf) as session:
        before = session.scalar(count)
        assert client.post(f"/api/chat/{cid}", headers=me, json={"text": "hello there"}).status_code == 200
        assert session.scalar(count) == before
    with snapshot(sf) as session:
        assert session.scalar(count) > before
