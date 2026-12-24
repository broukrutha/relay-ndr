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
from tests.support.factories import seed_ndr

START = datetime(2027, 1, 4, 10, 30, tzinfo=IST)  # Monday
FILES = os.getenv("RELAY_SAMPLE_FILE")


def replay(sample, engine, fake, sf, clock):
    clock.set(START)
    key = fake.create_tenant("replay")
    item = seed_ndr(fake, key, reason=sample["reason_code"], language=sample["language"])
    item["address"]["city"] = sample["city"]
    item["brand"] = sample["brand"]
    fake.seed_ndr(key, item)
    before = len(fake.request_log)
    cid, _ = engine.start_conversation(key, item["awb"])
    for turn in sample["customer_turns"]:
        engine.handle_customer_message(cid, turn)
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
    if len(writes) != 1 or writes[0].status >= 300:
        return "write_error", {}, requests
    req = writes[0]
    name = req.path.split("/")[-1]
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
def test_replay(engine, fake, sf, clock):
    samples = [
        json.loads(line) for line in Path(FILES).read_text(encoding="utf-8").splitlines() if line.strip()
    ]
    assert samples
    counts = defaultdict(Counter)
    for sample in samples:
        gold = sample.pop("gold")
        outcome, body, requests = replay(sample, engine, fake, sf, clock)
        result = score(gold, outcome, body, requests)
        for group in ("all", sample["language"], gold["action"]):
            counts[group][result] += 1
    with sf() as session:
        cost = metrics.totals(session, true())["cost_estimate"]
    print(json.dumps(counts, sort_keys=True))
    print(json.dumps(cost, sort_keys=True))
    accuracy = counts["all"]["pass"] / len(samples)
    assert accuracy >= float(os.getenv("RELAY_MIN_ACCURACY", "0.90"))
