"""The desk reads an account's failed deliveries from the TMS, page by page."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update

from relay.db.models import Conversation, Event, Ndr, Tenant
from relay.integrations.tms.client import TmsClient, TmsRejected
from relay.ops import feed
from relay.simulators.faketms.transport import Fault, FaultRule
from tests.support.factories import say, seed_ndr, start

FEED = "/api/preview/feed"
ACCOUNT = "/api/preview/account"


@pytest.fixture
def public(settings, sf, clock, transport):
    from relay.api.app import create_app

    return TestClient(create_app(settings, session_factory=sf, clock=clock, public_demo=True, tms_transport=transport))


@pytest.fixture
def fill(fake, tenant_key):
    """`count` failed deliveries in the account of `tenant_key`."""

    def add(count: int, **about) -> list[dict]:
        return [seed_ndr(fake, tenant_key, phone=f"+9190000{n:05d}", **about) for n in range(count)]

    return add


@pytest.fixture
def desk(public, tenant_key) -> dict[str, str]:
    """The desk of the account whose key somebody gave."""
    opened = public.post(ACCOUNT, json={"tms_api_key": tenant_key})
    assert opened.status_code == 200, opened.text
    assert tenant_key not in opened.text
    return {"Authorization": "Bearer " + opened.json()["account"]}


def read(public, desk, clock=None) -> tuple[dict, int]:
    """Ask as the page does, waiting when told to. The last answer and the number of waits."""
    waits = 0
    for _ in range(60):
        said = public.post(FEED, headers=desk)
        assert said.status_code == 200, said.text
        said = said.json()
        if said["state"] == "done":
            return said, waits
        if said["wait_s"]:
            assert clock, "told to wait"
            waits += 1
            clock.advance(seconds=said["wait_s"])
    raise AssertionError("the import did not end")


def numbers(public, desk) -> dict:
    return public.get("/api/preview/metrics", headers=desk).json()


def feed_requests(fake) -> list:
    return [r for r in fake.request_log if r.method == "GET" and r.path == "/v1/ndr"]


def stored(sf) -> set[str]:
    with sf() as session:
        return set(session.scalars(select(Ndr.awb)))


def test_every_page_is_read_and_nobody_is_contacted(public, fill, desk, sf, fake):
    awbs = {n["awb"] for n in fill(120)}
    assert numbers(public, desk)["feed"] == {"state": "none"}
    before = len(feed_requests(fake))
    said, _ = read(public, desk)
    assert (said["read"], said["total"], said["waiting"], said["repeated"]) == (120, 120, 120, 0)
    assert len(feed_requests(fake)) - before == 3
    assert stored(sf) == awbs
    shown = numbers(public, desk)
    assert shown["total"] == 0 and shown["feed"]["waiting"] == 120


def test_the_import_stays_inside_the_limit_and_goes_on_after_the_wait(public, fill, desk, sf, fake, clock):
    fake.rate_limit_per_minute = 30
    awbs = {n["awb"] for n in fill(1200)}
    said, waits = read(public, desk, clock)
    assert said["waiting"] == 1200 and stored(sf) == awbs
    assert waits  # 24 pages do not fit into one minute's share
    assert all(r.status != 429 for r in fake.request_log)


def test_a_wait_leaves_requests_for_a_customer(public, fill, desk, fake, tenant_key, clock):
    fake.rate_limit_per_minute = 30
    [first, *_] = fill(1200)
    while not (said := public.post(FEED, headers=desk).json())["wait_s"]:
        pass
    assert said["state"] == "reading" and 0 < said["read"] < 1200
    cid, [opening] = start(public, tenant_key, first["awb"])  # the evaluator, with the same key
    assert opening and say(public, cid, "tomorrow evening")
    assert say(public, cid, "yes")
    assert [b["slot"] for b in fake.bookings(tenant_key, first["awb"])] == ["evening"]


@pytest.mark.parametrize("fault", [Fault.ERROR_500_BEFORE, Fault.NOT_SENT, Fault.RATE_LIMIT, Fault.COMMIT_THEN_TIMEOUT])
def test_a_page_that_fails_is_read_again(public, fill, desk, sf, transport, clock, fault):
    awbs = {n["awb"] for n in fill(120)}
    transport.add(FaultRule("GET", "/v1/ndr", fault, times=1, retry_after=1))
    said, _ = read(public, desk, clock)
    assert said["waiting"] == 120 and stored(sf) == awbs
    assert said["repeated"] == 1


def test_a_tms_that_is_down_keeps_what_was_read(public, fill, desk, sf, transport):
    fill(120)
    rule = FaultRule("GET", "/v1/ndr", Fault.ERROR_500_BEFORE, times=1000)
    transport.add(rule)
    failed = public.post(FEED, headers=desk)
    assert failed.status_code == 503 and "did not answer" in failed.json()["detail"]
    rule.times = 0
    assert read(public, desk)[0]["waiting"] == 120


def test_a_key_that_is_refused_is_not_tried_again(public, fill, desk, monkeypatch):
    fill(5)

    def refuse(self, **_):
        raise TmsRejected(401, "UNAUTHORIZED")

    monkeypatch.setattr(TmsClient, "list_ndrs", refuse)
    refused = public.post(FEED, headers=desk)
    assert refused.status_code == 409 and "no longer accepts the key" in refused.json()["detail"]


def test_two_windows_do_not_read_the_same_page(public, fill, desk, fake):
    fill(400)
    before = len(feed_requests(fake))
    with ThreadPoolExecutor(3) as pool:
        said = list(pool.map(lambda _: public.post(FEED, headers=desk).json(), range(3)))
    read(public, desk)
    assert {s["state"] for s in said} <= {"reading", "done"}
    # 8 pages, and at most two looks at the end by a window that asked after the first had finished
    assert len(feed_requests(fake)) - before <= 8 + 2 * 3


def test_a_step_that_died_gives_way(public, fill, desk, sf, clock):
    fill(60)
    with sf.begin() as session:
        session.execute(update(Tenant).values(feed={"page": 2, "total": 60, "requests": 1, "pages": 1, "tail": False,
                                                    "busy": clock.now().timestamp() + 45, "started": clock.now().timestamp()}))
    held = public.post(FEED, headers=desk).json()
    assert held["wait_s"] == 2 and held["read"] == 50
    clock.advance(seconds=46)
    assert public.post(FEED, headers=desk).json()["state"] == "done"


def test_a_delivery_settled_during_the_import_hides_no_other(public, fill, desk, sf, fake, tenant_key, monkeypatch):
    awbs = [n["awb"] for n in fill(150)]
    monkeypatch.setattr(feed, "STEP_S", 0.0)
    assert feed.advance(public.app.state.engine, _tenant(sf), step_s=0.0)["read"] == 0  # nothing fits
    said = feed.advance(public.app.state.engine, _tenant(sf), step_s=1e-9)
    engine = public.app.state.engine
    # Read exactly one page, then settle the first delivery: everything moves up by one.
    real = engine.tms_for_tenant

    def one_page(tenant):
        client = real(tenant)
        inner = client.list_ndrs

        def listed(**asked):
            page = inner(**asked)
            if asked["page"] == 1:
                next(n for n in fake._tenants[tenant_key].ndrs.values() if n["awb"] == awbs[0])["status"] = "closed"
            return page

        client.list_ndrs = listed
        return client

    monkeypatch.setattr(engine, "tms_for_tenant", one_page)
    said = feed.advance(engine, _tenant(sf), step_s=10)
    assert said["state"] == "done"
    assert stored(sf) == set(awbs)


def _tenant(sf) -> str:
    with sf() as session:
        return session.scalar(select(Tenant.id))


def test_a_second_look_finds_what_is_new_with_a_few_requests(public, fill, desk, sf, fake):
    fill(400)
    assert read(public, desk)[0]["waiting"] == 400
    [new] = fill(1)
    before = len(feed_requests(fake))
    said, _ = read(public, desk)
    assert said["waiting"] == 401 and new["awb"] in stored(sf)
    assert len(feed_requests(fake)) - before <= 3


def test_the_list_can_be_searched_and_filtered(public, fill, desk):
    fill(3, reason="ADDRESS_ISSUE", language="ta", brand="Brand A")
    [other] = fill(1, reason="CASH_NOT_READY", language="hi", brand="Brand B")
    read(public, desk)

    def found(**asked):
        said = public.get(FEED, headers=desk, params=asked)
        assert said.status_code == 200, said.text
        return said.json()

    assert found()["found"] == 4
    assert found(limit=2, offset=2)["found"] == 4 and len(found(limit=2, offset=3)["items"]) == 1
    assert found(language="ta")["found"] == found(reason="ADDRESS_ISSUE")["found"] == found(q="brand a")["found"] == 3
    [row] = found(q=other["awb"][-6:])["items"]
    assert (row["awb"], row["brand"], row["reason_code"]) == (other["awb"], "Brand B", "CASH_NOT_READY")
    assert found(q="%")["found"] == 0 and found(q="nothing\x00here")["found"] == 0
    assert not {"name", "phone", "address"} & set(row)


def test_chosen_customers_are_contacted_once_and_their_record_starts_with_the_import(public, fill, desk, sf, clock):
    fill(30, language="en")
    read(public, desk)
    clock.advance(minutes=4)
    rows = public.get(FEED, headers=desk, params={"limit": 3}).json()["items"]
    ids = [r["id"] for r in rows]
    with ThreadPoolExecutor(3) as pool:
        opened = list(pool.map(lambda _: public.post(FEED + "/contact", headers=desk, json={"ids": ids}).json()["opened"], range(3)))
    assert sum(map(len, opened)) == 3
    shown = public.get("/api/preview/conversations", headers=desk).json()
    assert shown["counts"]["all"] == 3
    assert {c["shipment"]["awb"] for c in shown["items"]} == {r["awb"] for r in rows}
    cid = next(cid for some in opened for cid in some)
    case = public.get(f"/api/preview/conversations/{cid}", headers=desk).json()
    assert [e["kind"] for e in case["timeline"]][:2] == ["ndr.ingested", "conversation.started"]
    assert case["messages"][0]["actor"] == "bot"
    totals = numbers(public, desk)
    # The clock of an imported backlog starts at the import, not at the failed attempt.
    assert totals["within_30m"] == totals["timed_contacts"] == 3 and totals["feed"]["waiting"] == 27
    # The pilot target is measured from the courier's attempt, including the untouched backlog.
    coverage = totals["outreach"]
    assert coverage["awaiting"] == coverage["overdue"] == 27
    assert coverage["late"] == 3 and coverage["on_time"] == 0 and coverage["measured"] == 30
    assert coverage["on_time_pct"] == 0
    with sf() as session:
        assert session.scalar(select(func.count()).select_from(Conversation)) == 3


def test_a_browser_reads_its_own_account_only(public, fill, desk, sf, fake):
    fill(5)
    read(public, desk)
    [row, *_] = public.get(FEED, headers=desk).json()["items"]
    mine = {"Authorization": "Bearer demo_" + "a" * 32}
    assert public.get(FEED, headers=mine).status_code == 404  # no account yet
    made = public.post("/api/preview/demo", headers=mine, json={"reason": "ADDRESS_ISSUE", "language": "en"})
    assert made.status_code == 200
    assert read(public, mine)[0]["waiting"] == 0  # its one shipment has a chat already
    assert public.get(FEED, headers=mine).json()["found"] == 0
    assert public.post(FEED + "/contact", headers=mine, json={"ids": [row["id"]]}).json()["opened"] == []
    assert public.get("/api/preview/conversations", headers=desk).json()["counts"]["all"] == 0
    assert public.post(FEED).status_code == public.get(FEED).status_code == 401


def test_limits(public, fill, desk, sf, monkeypatch):
    fill(5)
    monkeypatch.setattr(feed, "IMPORTS_A_DAY", 0)
    full = public.post(FEED, headers=desk)
    assert full.status_code == 409 and "tomorrow" in full.json()["detail"], "the desk stops instead of asking again"
    monkeypatch.undo()
    read(public, desk)
    ids = [r["id"] for r in public.get(FEED, headers=desk).json()["items"]]
    assert public.post(FEED + "/contact", headers=desk, json={"ids": ids * 5}).status_code == 422
    assert public.post(FEED + "/contact", headers=desk, json={"ids": []}).status_code == 422
    assert public.post(FEED + "/contact", headers=desk, json={"ids": ["x"]}).status_code == 422
    monkeypatch.setattr("relay.ops.practice.CHATS_PER_DESK", 3)
    assert public.post(FEED + "/contact", headers=desk, json={"ids": ids}).status_code == 429


def test_deliveries_nobody_was_contacted_about_are_not_kept(public, fill, desk, sf, clock):
    fill(10)
    read(public, desk)
    [row, *_] = public.get(FEED, headers=desk).json()["items"]
    [cid] = public.post(FEED + "/contact", headers=desk, json={"ids": [row["id"]]}).json()["opened"]
    engine = public.app.state.engine
    assert feed.forget(engine) == 0
    clock.advance(hours=feed.KEEP.total_seconds() / 3600 + 1)
    assert feed.forget(engine) == 9
    assert stored(sf) == {row["awb"]}
    with sf() as session:
        assert session.scalar(select(Tenant.feed)) is None
        assert session.get(Conversation, cid) and session.scalar(select(func.count()).select_from(Event))


# -- a desk opened with a TMS key ---------------------------------------------


def test_a_tms_key_opens_the_chats_the_evaluator_started_with_it(public, client, fill, desk, tenant_key, fake):
    [one, two] = fill(2)
    cid, _ = start(client, tenant_key, one["awb"])
    say(client, cid, "tomorrow evening")
    say(client, cid, "yes")
    shown = public.get("/api/preview/conversations", headers=desk).json()
    assert [c["conversation_id"] for c in shown["items"]] == [cid]
    kinds = {e["kind"] for e in public.get(f"/api/preview/conversations/{cid}", headers=desk).json()["timeline"]}
    assert {"action.verified", "conversation.started"} <= kinds
    assert public.get("/api/preview/metrics", headers=desk).json()["resolved"] == 1
    # Another account sees none of it.
    other = fake.create_tenant("other")
    stranger = {"Authorization": "Bearer " + public.post(ACCOUNT, json={"tms_api_key": other}).json()["account"]}
    assert public.get("/api/preview/conversations", headers=stranger).json()["counts"]["all"] == 0
    assert public.get(f"/api/preview/conversations/{cid}", headers=stranger).status_code == 404


def test_the_evaluator_may_play_a_customer_contacted_from_the_desk(public, fill, desk, tenant_key, fake):
    [ndr] = fill(1, language="en")
    read(public, desk)
    [row] = public.get(FEED, headers=desk).json()["items"]
    [cid] = public.post(FEED + "/contact", headers=desk, json={"ids": [row["id"]]}).json()["opened"]
    link = public.get(f"/api/preview/conversations/{cid}/link", headers=desk).json()["link"]
    again, [opening] = start(public, tenant_key, ndr["awb"])
    assert again == cid and opening
    say(public, cid, "tomorrow morning")
    say(public, cid, "yes")
    assert [b["slot"] for b in fake.bookings(tenant_key, ndr["awb"])] == ["morning"]
    assert public.get("/api/preview/conversations", headers=desk).json()["counts"]["all"] == 1
    # The customer's own link still opens the same chat.
    customer = {"Authorization": "Bearer " + link.rpartition(".")[2]}
    assert public.get("/api/chat/" + cid, headers=customer).status_code == 200


def test_a_test_shipment_is_made_in_the_account_that_was_opened(public, desk, tenant_key, fake):
    made = public.post("/api/preview/demo", headers=desk, json={"reason": "ADDRESS_ISSUE", "language": "ta"})
    assert made.status_code == 200, made.text
    assert len(fake._tenants[tenant_key].ndrs) == 1
    assert public.get("/api/preview/conversations", headers=desk).json()["counts"]["all"] == 1


@pytest.mark.parametrize("key", ["not-a-real-key", "tms_" + "0" * 40])
def test_a_wrong_key_opens_nothing(public, key, sf):
    refused = public.post(ACCOUNT, json={"tms_api_key": key})
    assert refused.status_code == 422 and "does not know this key" in refused.json()["detail"]
    with sf() as session:
        assert session.scalar(select(func.count()).select_from(Tenant)) == 0


def test_a_pass_ends_and_cannot_be_made_up(public, desk, clock):
    held = desk["Authorization"]
    tenant, until, seal = held.split(".")
    for forged in (
        ".".join([tenant, str(int(until) + 1), seal]),
        ".".join([tenant, until, "0" * 64]),
        ".".join([tenant[:-1] + ("0" if tenant[-1] != "0" else "1"), until, seal]),
        held + "0",
    ):
        assert public.get("/api/preview/conversations", headers={"Authorization": forged}).status_code == 401
    assert public.get("/api/preview/conversations", headers=desk).status_code == 200
    clock.advance(hours=13)
    assert public.get("/api/preview/conversations", headers=desk).status_code == 401


def test_keys_open_no_desk_when_the_evaluator_is_off(settings, sf, clock, transport, tenant_key):
    from dataclasses import replace

    from relay.api.app import create_app

    app = create_app(replace(settings, enable_eval_endpoints=False), session_factory=sf, clock=clock, public_demo=True,
                     tms_transport=transport)
    assert TestClient(app).post(ACCOUNT, json={"tms_api_key": tenant_key}).status_code == 404


def test_full_pilot_import_with_two_feed_errors_and_a_lost_booking_reply(
    public, fill, desk, sf, fake, transport, clock, tenant_key,
):
    """One key serves the operator's bulk import and the customer's live turn."""
    fake.rate_limit_per_minute = 30
    items = fill(2000, language="en")
    transport.add(FaultRule("GET", "/v1/ndr", Fault.ERROR_500_BEFORE, times=2))
    for _ in range(35):
        response = public.post(FEED, headers=desk)
        if response.status_code == 503:
            clock.advance(seconds=5)
            continue
        assert response.status_code == 200
        page = response.json()
        if page["read"] and page["wait_s"]:
            break
        clock.advance(seconds=page["wait_s"])
    else:
        pytest.fail("Import never yielded during pagination")
    assert 0 < page["read"] < 2000
    cid, _ = start(public, tenant_key, items[0]["awb"])
    say(public, cid, "kal shaam")
    transport.add(FaultRule("POST", "/reattempt", Fault.COMMIT_THEN_TIMEOUT))
    say(public, cid, "haan ji")
    clock.advance(seconds=60)
    read(public, desk, clock)
    stats = numbers(public, desk)
    assert transport.injected == [Fault.ERROR_500_BEFORE, Fault.ERROR_500_BEFORE, Fault.COMMIT_THEN_TIMEOUT]
    assert stored(sf) == {item["awb"] for item in items}
    assert [b["slot"] for b in fake.bookings(tenant_key)] == ["evening"]
    assert all(r.status != 429 for r in fake.request_log)
    assert stats["outreach"]["awaiting"] == 1999 and stats["total"] == 1
    assert stats["rescued_pct"] is None and stats["verified_reattempts"] == 1
