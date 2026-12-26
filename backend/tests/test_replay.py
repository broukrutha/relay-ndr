"""Optional aggregate-only evaluation. Use an isolated, disposable test DB."""

import json
import os
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import select, true

from relay.core.clock import IST
from relay.db.models import Conversation, Message
from relay.ops import metrics
from relay.simulators.faketms.transport import Fault, FaultRule
from tests.support.factories import seed_ndr

START = datetime(2027, 1, 4, 10, 30, tzinfo=IST)  # Monday
FILES = os.getenv("RELAY_SAMPLE_FILE")


EVENTS = {
    "reattempt": "REATTEMPT_SCHEDULED",
    "address": "ADDRESS_UPDATED",
    "payment-mode": "PAYMENT_LINK_SENT",
    "rto": "RTO_CONFIRMED",
    "opt-out": "CUSTOMER_OPTED_OUT",
}


def replies(response, *, opening=False):
    """Fail on contract drift without printing the request, response or customer data."""
    if response.status_code != 200:
        pytest.fail(f"Evaluator returned HTTP {response.status_code}", pytrace=False)
    data = response.json()
    expected = {"conversation_id", "messages"} if opening else {"messages"}
    valid = isinstance(data, dict) and set(data) == expected and isinstance(data["messages"], list)
    if not valid or any(not isinstance(m, dict) or set(m) != {"text"} or not isinstance(m["text"], str)
                        for m in data["messages"]):
        pytest.fail("Unexpected evaluator response shape", pytrace=False)
    if opening and (not data["messages"] or not isinstance(data["conversation_id"], str) or not data["conversation_id"]):
        pytest.fail("Missing opener or conversation ID", pytrace=False)
    return data


def replay(sample, engine, fake, sf, clock, client, transport, lose_response):
    clock.set(START)
    key = fake.create_tenant("replay")
    item = seed_ndr(fake, key, reason=sample["reason_code"], language=sample["language"])
    item["address"]["city"] = sample["city"]
    item["brand"] = sample["brand"]
    fake.seed_ndr(key, item)
    before = len(fake.request_log)
    url = "/api/eval/conversations"
    cid = replies(client.post(url, json={"awb": item["awb"], "tms_api_key": key}), opening=True)["conversation_id"]
    if lose_response:
        # Fresh fault per conversation. Never consult the expected label to choose which write to lose.
        transport.rules[:] = [FaultRule("POST", "", Fault.COMMIT_THEN_TIMEOUT)]
    for turn in sample["customer_turns"]:
        replies(client.post(f"{url}/{cid}/messages", json={"text": turn}))
    if not sample["customer_turns"]:
        for minutes in (31, 61):
            clock.advance(minutes=minutes)
            engine.followups()
    with sf() as session:
        conv = session.get(Conversation, cid)
        templates = list(
            session.scalars(
                select(Message.template)
                .where(Message.conversation_id == cid, Message.actor == "bot")
                .order_by(Message.id)
            )
        )
        if conv.escalation_reason == "no_reply" and templates.count("reminder") == 1:
            outcome = "no_reply"
        else:
            outcome = templates[-1]
    requests = fake.request_log[before:]
    writes = [r for r in requests if r.method == "POST"]
    if not writes:
        return outcome, {}, requests
    req = writes[0]
    if not req.idempotency_key or not any(200 <= w.status < 300 for w in writes):
        return "write_error", {}, requests
    if any((w.path, w.idempotency_key, w.payload) != (req.path, req.idempotency_key, req.payload) for w in writes):
        return "write_drift", {}, requests
    name = req.path.split("/")[-1]
    # Count effects independently of the runner's belief and physical HTTP attempts.
    shipment = fake._tenants[key].shipments[item["awb"]]
    effects = [e["event"] for e in shipment["timeline"] if e["event"] in EVENTS.values()]
    if name not in EVENTS or effects != [EVENTS[name]]:
        return "write_effect", {}, requests
    return (
        {"address": "address_update", "payment-mode": "prepaid", "opt-out": "opt_out"}.get(name, name),
        req.payload or {},
        requests,
    )


def score(gold, outcome, body, requests):
    if outcome != gold["action"]:
        return "action"
    if outcome == "reattempt":
        target = (START.date() + timedelta(days=gold["day_offset"])).isoformat()
        if body.get("date") != target or body.get("slot") != gold["slot"]:
            return "schedule"
    if outcome == "address_update":
        for k in ("line1", "landmark", "pincode"):
            if str(body.get(k, "")).strip().casefold() != str(gold[k]).strip().casefold():
                return k
        rejected = gold.get("must_reject_pincode")
        if (
            rejected
            and len(str(rejected)) == 6
            and not any(r.path.endswith("/" + str(rejected)) for r in requests)
        ):
            return "rejection"
    return "pass"


@pytest.mark.skipif(not FILES, reason="Point RELAY_SAMPLE_FILE at the private JSONL to run the replay")
@pytest.mark.parametrize("lose_response", [False, True], ids=["normal", "lost-write-response"])
def test_replay(engine, fake, sf, clock, client, transport, lose_response):
    samples = [
        json.loads(line) for line in Path(FILES).read_text(encoding="utf-8").splitlines() if line.strip()
    ]
    assert samples
    counts = defaultdict(Counter)
    effects = 0
    distinct = len({tuple(row["customer_turns"]) for row in samples})
    for sample in samples:
        gold = sample.pop("gold")
        outcome, body, requests = replay(sample, engine, fake, sf, clock, client, transport, lose_response)
        effects += any(r.method == "POST" for r in requests)
        result = score(gold, outcome, body, requests)
        for group in ("all", sample["language"], gold["action"]):
            counts[group][result] += 1
    with sf() as session:
        cost = metrics.totals(session, true())["cost_estimate"]
    dropped = transport.injected.count(Fault.COMMIT_THEN_TIMEOUT)
    print(json.dumps({"lost_response": lose_response, "dropped": dropped, "cases_with_writes": effects,
                      "distinct_turn_sequences": distinct, "cases": len(samples)}, sort_keys=True))
    assert dropped == (effects if lose_response else 0)
    print(json.dumps(counts, sort_keys=True))
    print(json.dumps(cost, sort_keys=True))
    accuracy = counts["all"]["pass"] / len(samples)
    assert accuracy >= float(os.getenv("RELAY_MIN_ACCURACY", "0.90"))
