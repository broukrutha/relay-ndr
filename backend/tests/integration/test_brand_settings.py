"""Brand settings saved from the desk change what Relay does, and the desk
counts write-back outcomes and safety guards from recorded events.
Synthetic data only."""

from __future__ import annotations

import re
from datetime import datetime, timedelta

import pytest
from sqlalchemy import func, select

from relay.conversation import languages, templates
from relay.core.clock import IST
from relay.db.models import BrandSetting, Conversation, Event, Message
from relay.simulators.faketms.transport import Fault, FaultRule
from tests.support.factories import say, seed_ndr, start

BRAND = "Acme Test"  # the synthetic factory's brand
ALL_ACTIONS = ["reattempt", "address", "prepaid", "rto"]
ALL_LANGUAGES = list(languages.supported())


def save(client, headers, brand=BRAND, **changes):
    body = {
        "display_name": None,
        "languages": ALL_LANGUAGES,
        "actions_enabled": ALL_ACTIONS,
        "reminder_minutes": 30,
        "quiet_start_hour": 0,
        "quiet_end_hour": 0,
    } | changes
    return client.put(f"/api/ops/brands/{brand}", json=body, headers=headers)


def item(body, brand=BRAND):
    [found] = [b for b in body["items"] if b["brand"] == brand]
    return found


def bot_templates(sf, cid):
    with sf() as db:
        return list(
            db.scalars(
                select(Message.template)
                .where(Message.conversation_id == cid, Message.actor == "bot")
                .order_by(Message.id)
            )
        )


def test_brand_settings_need_the_ops_token(client):
    assert client.get("/api/ops/brands").status_code == 401
    assert client.put(f"/api/ops/brands/{BRAND}", json={}).status_code == 401
    assert client.delete(f"/api/ops/brands/{BRAND}").status_code == 401


def test_brands_are_listed_with_defaults_then_saved_once_and_reset(client, fake, tenant_key, ops_headers, sf):
    start(client, tenant_key, seed_ndr(fake, tenant_key)["awb"])
    listed = item(client.get("/api/ops/brands", headers=ops_headers).json())
    assert listed["custom"] is False and listed["conversations"] == 1
    assert listed["settings"]["actions_enabled"] == ALL_ACTIONS and listed["settings"]["remind_by"] == "message"

    saved = save(
        client,
        ops_headers,
        display_name="  Acme   Fashion ",
        actions_enabled=["reattempt", "reattempt"],
        languages=["en"],
        reminder_minutes=45,
        quiet_start_hour=21,
        quiet_end_hour=9,
        remind_by="call",
    )
    assert saved.status_code == 200, saved.text
    assert item(saved.json()) == {
        "brand": BRAND,
        "conversations": 1,
        "custom": True,
        "settings": {
            "tone": "friendly",
            "display_name": "Acme Fashion",
            "languages": ["en"],
            "actions_enabled": ["reattempt"],
            "reminder_minutes": 45,
            "remind_by": "call",
            "quiet_start_hour": 21,
            "quiet_end_hour": 9,
            "photos": None,
        },
    }
    assert item(save(client, ops_headers, reminder_minutes=60).json())["settings"]["reminder_minutes"] == 60
    with sf() as db:  # one platform-wide row per brand, updated in place
        assert db.scalar(select(func.count()).select_from(BrandSetting).where(BrandSetting.brand == BRAND)) == 1

    reset = client.delete(f"/api/ops/brands/{BRAND}", headers=ops_headers)
    assert reset.status_code == 200 and item(reset.json())["custom"] is False


@pytest.mark.parametrize(
    "changes",
    [
        {"display_name": "Visit https://pay.example.invalid"},
        {"display_name": "acme.com"},
        {"display_name": "<b>Acme</b>"},
        {"display_name": "x" * 61},
        {"tone": "free-form"},
        {"languages": []},
        {"languages": ["fr"]},
        {"actions_enabled": ["refund"]},
        {"reminder_minutes": 1},
        {"remind_by": "sms"},
        {"quiet_start_hour": 24},
    ],
)
def test_unsafe_or_invalid_brand_settings_are_refused(client, ops_headers, changes):
    assert save(client, ops_headers, **changes).status_code == 422


@pytest.mark.parametrize("language", ["en", "hi", "hinglish", "ta"])
def test_concise_opening_keeps_the_brand_and_awb(client, fake, tenant_key, ops_headers, language):
    saved = save(client, ops_headers, tone="concise")
    assert item(saved.json())["settings"]["tone"] == "concise"
    awb = seed_ndr(fake, tenant_key, language=language)["awb"]
    _, opening = start(client, tenant_key, awb)
    assert opening[0].startswith(BRAND)
    assert awb[-4:] in opening[0]


def test_the_customer_is_greeted_with_the_brand_display_name(client, fake, tenant_key, ops_headers):
    save(client, ops_headers, display_name="Acme Fashion")
    _, opening = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    assert "Acme Fashion" in opening[0]


def test_an_action_switched_off_for_the_brand_goes_to_the_team(client, fake, tenant_key, ops_headers, sf):
    save(client, ops_headers, actions_enabled=["address"])
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    say(client, cid, "tomorrow morning")
    say(client, cid, "yes")
    assert fake.writes("/reattempt") == []
    with sf() as db:
        assert db.get(Conversation, cid).escalation_reason == "brand_policy"


def test_a_language_not_enabled_for_actions_goes_to_the_team(client, fake, tenant_key, ops_headers, sf):
    save(client, ops_headers, languages=["en", "hinglish", "hi"])
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="ta")["awb"])
    say(client, cid, "நாளை காலை")
    say(client, cid, "ஆம்")
    assert fake.writes("/reattempt") == []
    with sf() as db:
        assert db.get(Conversation, cid).escalation_reason == "brand_policy"


def test_a_tenants_own_row_wins_over_the_platform_row(client, fake, tenant_key, ops_headers, sf, clock):
    save(client, ops_headers, actions_enabled=[])  # platform-wide: nothing automatic
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    with sf.begin() as db:
        db.add(
            BrandSetting(
                tenant_id=db.get(Conversation, cid).tenant_id,
                brand=BRAND,
                display_name="",
                actions_enabled=["reattempt"],
                languages=[],
                created_at=clock.now(),
                updated_at=clock.now(),
            )
        )
    say(client, cid, "tomorrow morning")
    say(client, cid, "yes")
    assert len(fake.bookings(tenant_key)) == 1


def test_the_brand_reminder_delay_is_used(client, fake, tenant_key, ops_headers, sf, clock):
    save(client, ops_headers, reminder_minutes=90)
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    with sf() as db:
        assert db.get(Conversation, cid).followup_due_at == clock.now() + timedelta(minutes=90)


def test_a_reminder_never_goes_out_in_quiet_hours(client, fake, tenant_key, ops_headers, sf, clock, engine):
    save(client, ops_headers, reminder_minutes=30, quiet_start_hour=21, quiet_end_hour=9)
    clock.set(datetime(2027, 1, 8, 20, 45, tzinfo=IST))
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    with sf() as db:
        assert db.get(Conversation, cid).followup_due_at == datetime(2027, 1, 9, 9, 0, tzinfo=IST)

    clock.set(datetime(2027, 1, 8, 23, 0, tzinfo=IST))
    engine.followups()
    assert "reminder" not in bot_templates(sf, cid)
    clock.set(datetime(2027, 1, 9, 9, 1, tzinfo=IST))
    engine.followups()
    assert bot_templates(sf, cid).count("reminder") == 1


def test_a_reminder_already_due_waits_when_quiet_hours_are_set_later(
    client, fake, tenant_key, ops_headers, sf, clock, engine
):
    clock.set(datetime(2027, 1, 8, 20, 45, tzinfo=IST))
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])  # due 21:15
    save(client, ops_headers, quiet_start_hour=21, quiet_end_hour=9)

    clock.set(datetime(2027, 1, 8, 21, 16, tzinfo=IST))
    engine.followups()
    with sf() as db:
        conv = db.get(Conversation, cid)
        assert conv.followup_due_at == datetime(2027, 1, 9, 9, 0, tzinfo=IST)
        assert conv.reminder_count == 0
        assert db.scalar(select(Event.detail).where(Event.conversation_id == cid, Event.kind == "message.deferred"))
    assert "reminder" not in bot_templates(sf, cid)

    clock.set(datetime(2027, 1, 9, 9, 0, tzinfo=IST))
    engine.followups()
    assert bot_templates(sf, cid).count("reminder") == 1


def test_quiet_hours_within_one_day_and_the_off_setting():
    from relay.conversation.engine import outside_quiet_hours

    lunch = BrandSetting(quiet_start_hour=13, quiet_end_hour=15)
    assert outside_quiet_hours(datetime(2027, 1, 8, 14, 10, tzinfo=IST), lunch) == datetime(2027, 1, 8, 15, 0, tzinfo=IST)
    assert outside_quiet_hours(datetime(2027, 1, 8, 15, 0, tzinfo=IST), lunch) == datetime(2027, 1, 8, 15, 0, tzinfo=IST)
    night = BrandSetting(quiet_start_hour=21, quiet_end_hour=9)
    assert outside_quiet_hours(datetime(2027, 1, 9, 2, 0, tzinfo=IST), night) == datetime(2027, 1, 9, 9, 0, tzinfo=IST)
    off = BrandSetting(quiet_start_hour=0, quiet_end_hour=0)
    at = datetime(2027, 1, 8, 23, 30, tzinfo=IST)
    assert outside_quiet_hours(at, off) == at and outside_quiet_hours(at, None) == at


def test_the_desk_counts_write_outcomes_and_safety_guards(client, fake, transport, tenant_key, ops_headers):
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    say(client, cid, "tomorrow morning")
    transport.add(FaultRule("POST", "/reattempt", Fault.COMMIT_THEN_TIMEOUT))
    say(client, cid, "yes")  # applied, reply lost, found in the timeline
    say(client, cid, "STOP")
    say(client, cid, "hello?")  # held: the customer opted out

    other, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, reason="ADDRESS_ISSUE", language="en")["awb"])
    say(client, other, "my card number is 4111 1111 1111 1111")

    stats = client.get("/api/ops/metrics", headers=ops_headers).json()
    assert stats["writes"]["verified"] >= 2  # the booking and the opt-out
    assert stats["writes"]["needs_person"] == 0 and stats["writes"]["failed"] == 0
    assert stats["safety"]["lost_responses_recovered"] == 1
    assert stats["safety"]["messages_held"] >= 1
    assert stats["safety"]["payment_data_masked"] == 1
    assert len(fake.bookings(tenant_key)) == 1


# ---- What the brand has switched off is not offered ----

ASKS = {
    "prepaid": ("CUSTOMER_NOT_REACHABLE", "I will pay online"),
    "rto": ("CUSTOMER_REFUSED", "I don't want it, return it"),
    "address": ("CUSTOMER_NOT_REACHABLE", "My address is wrong"),
    "reattempt": ("CUSTOMER_NOT_REACHABLE", "tomorrow evening"),
}


@pytest.mark.parametrize("off", ALL_ACTIONS)
def test_a_change_the_brand_switched_off_goes_to_the_team_before_a_yes_is_asked(
    client, fake, tenant_key, ops_headers, sf, off
):
    save(client, ops_headers, actions_enabled=[x for x in ALL_ACTIONS if x != off])
    reason, words = ASKS[off]
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en", reason=reason)["awb"])
    [reply] = say(client, cid, words)
    assert "passed this to our delivery team" in reply
    assert bot_templates(sf, cid)[1:] == ["handoff"]
    with sf() as db:
        conv = db.get(Conversation, cid)
        assert (conv.state, conv.escalation_reason) == ("escalated", "brand_policy")
    [again] = say(client, cid, "yes")
    assert ("Tell me a day" in again) == (off != "reattempt") and again != reply and fake.writes("") == []


def test_an_address_the_team_must_correct_is_not_collected_piece_by_piece(client, fake, tenant_key, ops_headers, sf):
    save(client, ops_headers, actions_enabled=["reattempt"])
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en", reason="ADDRESS_ISSUE")["awb"])
    say(client, cid, "House 14, 5th Main")
    assert bot_templates(sf, cid) == ["opener_address", "handoff"]


@pytest.mark.parametrize("language", ALL_LANGUAGES)
def test_paying_online_is_not_offered_when_the_brand_switched_it_off(
    client, fake, tenant_key, ops_headers, sf, language
):
    save(client, ops_headers, actions_enabled=["reattempt", "address", "rto"])
    cid, [opening] = start(client, tenant_key, seed_ndr(fake, tenant_key, language=language, reason="COD_NOT_READY")["awb"])
    assert bot_templates(sf, cid) == ["opener_cash"]
    offer = re.split(r"(?<=[.!।۔])\s+", templates.texts(language)["opener_prepaid"])[-1].split("(")[0].strip()
    assert len(offer) > 10 and offer not in opening and "{" not in opening
    with sf() as db:  # it asks for a day, and a day is what it can take
        conv = db.get(Conversation, cid)
        assert (conv.state, conv.workflow) == ("opened", "reattempt")


def test_a_cash_order_is_booked_when_paying_online_is_switched_off(client, fake, tenant_key, ops_headers):
    save(client, ops_headers, actions_enabled=["reattempt"])
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en", reason="COD_NOT_READY")["awb"])
    say(client, cid, "tomorrow evening")
    say(client, cid, "yes")
    assert len(fake.bookings(tenant_key)) == 1
