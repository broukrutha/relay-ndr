""""Use my current location" fills in the address: street, landmark, city and PIN code. The map is a stand-in."""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from relay.api.app import create_app
from relay.db.models import Conversation, UsageRecord
from relay.integrations import maps
from tests.support.factories import practice_chat

HERE = {"lat": 12.93521, "lon": 77.62449}
STREET = {
    "category": "highway", "lat": "12.9353", "lon": "77.6245", "name": "MG Road",
    "address": {"house_number": "41", "road": "MG Road", "neighbourhood": "4th Block", "suburb": "Koramangala", "city": "Bengaluru",
                "state_district": "Bengaluru Urban", "postcode": "560034"},
}
BANK = {"category": "amenity", "lat": "12.9356", "lon": "77.6249", "name": "State Bank", "address": {"amenity": "State Bank", "road": "8th Main"}}


class Map(httpx.BaseTransport):
    def __init__(self):
        self.asked: list[httpx.Request] = []
        self.street, self.landmark = STREET, BANK

    def handle_request(self, request):
        self.asked.append(request)
        given = self.landmark if request.url.params.get("layer") == "poi" else self.street
        return given if isinstance(given, httpx.Response) else httpx.Response(200, json=given)


@pytest.fixture
def practice(settings, sf, clock, transport, monkeypatch):
    client = TestClient(create_app(replace(settings, maps_url="https://maps.example/reverse"), session_factory=sf, clock=clock, public_demo=True, tms_transport=transport))
    client.map = client.app.state.engine.map_transport = Map()
    client.waits = []
    monkeypatch.setattr(maps, "sleep", client.waits.append)
    maps.forget()
    return client


@pytest.fixture
def case(practice):
    cid, desk, _, send = practice_chat(practice, "ADDRESS_ISSUE", "en")
    link = practice.get(f"/api/preview/conversations/{cid}/link", headers=desk).json()["link"]
    mine = {"Authorization": "Bearer " + link.split("#")[1].split(".", 1)[1]}
    return {"cid": cid, "desk": desk, "mine": mine, "send": send}


def ask(practice, case, where=HERE):
    return practice.post(f"/api/chat/{case['cid']}/where", headers=case["mine"], json=where)


def test_the_address_comes_with_street_landmark_city_and_pin(practice, case):
    found = ask(practice, case).json()
    assert found["address"] == {"line1": "MG Road, 4th Block, Koramangala", "landmark": "State Bank", "city": "Bengaluru", "pincode": "560034"}
    assert found["delivers"] is True and len(found["digipin"]) == 10


def test_the_house_number_is_never_guessed(practice, case):
    assert "41" not in ask(practice, case).json()["address"]["line1"]


def test_the_map_gets_the_position_and_nothing_else(practice, case):
    ask(practice, case)
    street, landmark = practice.map.asked
    assert set(street.url.params) == {"format", "lat", "lon", "zoom", "addressdetails", "accept-language", "layer"}
    assert (street.url.params["lat"], street.url.params["lon"]) == ("12.93521", "77.62449")
    assert "Relay" in street.headers["user-agent"] and "referer" not in street.headers and not street.content


def test_a_building_at_the_door_is_named(practice, case):
    practice.map.street = {**STREET, "category": "building", "name": "Rose Residency", "lat": "12.93522", "lon": "77.6245", "address": {**STREET["address"], "building": "Rose Residency"}}
    assert ask(practice, case).json()["address"]["line1"].startswith("Rose Residency, MG Road")


@pytest.mark.parametrize("far", [{"lat": "12.9400"}, {"name": ""}, {"category": "highway"}])
def test_a_landmark_far_away_or_without_a_name_is_left_out(practice, case, far):
    practice.map.landmark = {**BANK, **far}
    assert ask(practice, case).json()["address"]["landmark"] == ""


def test_a_village_keeps_its_name_and_its_district(practice, case):
    practice.map.street = {"category": "place", "lat": "17.9", "lon": "79.5", "address": {"village": "Testpalli", "state_district": "Warangal", "postcode": "506 003"}}
    practice.map.landmark = {"error": "Unable to geocode"}
    address = ask(practice, case).json()["address"]
    assert (address["line1"], address["city"], address["pincode"]) == ("Testpalli", "Warangal", "506003")


@pytest.mark.parametrize("answer", [
    httpx.Response(200, json={"error": "Unable to geocode"}), httpx.Response(200, text="<html>629 Unknown Error</html>"), httpx.Response(503), httpx.Response(200, json=[1]),
])
def test_without_an_answer_the_exact_place_is_still_kept(practice, case, answer):
    practice.map.street = answer
    found = ask(practice, case)
    assert found.status_code == 200 and found.json()["address"] is None and len(found.json()["digipin"]) == 10


@pytest.mark.parametrize("where", [{"lat": 51.5, "lon": -0.12}, {"lat": 0, "lon": 0}, {"lat": "x", "lon": 77}, {}])
def test_only_places_in_india_are_looked_up(practice, case, where):
    assert ask(practice, case, where).status_code == 422
    assert not practice.map.asked


def test_one_request_a_second_for_everybody_together(practice, case, clock):
    ask(practice, case)
    assert practice.waits == [maps.OSM.apart_s], "the second question of the same customer waits"
    clock.advance(seconds=5)
    ask(practice, case, {"lat": 12.95, "lon": 77.6})
    assert practice.waits == [maps.OSM.apart_s] * 2


def test_the_same_place_is_asked_once(practice, case):
    ask(practice, case)
    ask(practice, case, {"lat": 12.935212, "lon": 77.624488})
    assert len(practice.map.asked) == 2


def test_a_demo_account_has_a_daily_limit(practice, case, sf, clock):
    with sf.begin() as session:
        tenant = session.get(Conversation, case["cid"]).tenant_id
        session.add_all(UsageRecord(tenant_id=tenant, provider="map", operation="map", units=1, unit="requests", created_at=clock.now() - timedelta(hours=1)) for _ in range(maps.A_DEMO_A_DAY))
    found = ask(practice, case).json()
    assert found["address"] is None and not practice.map.asked


def test_a_pin_the_courier_does_not_serve_is_said_at_once(practice, case, fake):
    fake.unserviceable_pincodes.add("509203")
    practice.map.street = {**STREET, "address": {**STREET["address"], "postcode": "509203"}}
    assert ask(practice, case).json()["delivers"] is False


def test_the_order_page_and_the_desk_ask_the_same(practice, case):
    awb = practice.get(f"/api/preview/conversations/{case['cid']}", headers=case["desk"]).json()["shipment"]["awb"]
    for path in (f"orders/{awb}/where", f"conversations/{case['cid']}/where"):
        answer = practice.post("/api/preview/" + path, headers=case["desk"], json=HERE)
        assert answer.status_code == 200 and answer.json()["address"]["city"] == "Bengaluru", answer.text


def test_only_the_customer_with_the_link_can_ask(practice, case):
    assert practice.post(f"/api/chat/{case['cid']}/where", json=HERE).status_code == 403


def test_a_brand_without_a_map_keeps_the_exact_place(practice, case):
    engine = practice.app.state.engine
    engine.settings = replace(engine.settings, maps_url="")
    assert ask(practice, case).json()["address"] is None and not practice.map.asked


def test_what_the_page_sends_is_read_as_a_complete_address(practice, case):
    found = ask(practice, case).json()
    a = found["address"]
    case["send"](f"Flat 4, {a['line1']}\nLandmark: {a['landmark']}\nCity: {a['city']}\nPIN {a['pincode']}\nDIGIPIN {found['digipin']}")
    chat = practice.get(f"/api/chat/{case['cid']}", headers=case["mine"]).json()
    said = chat["messages"][-1]["text"]
    assert all(x in said for x in ("Flat 4, MG Road, 4th Block, Koramangala", "State Bank", "Bengaluru", "560034", found["digipin"])), said
