"""Ola Maps as the first map for "Use my current location", with OpenStreetMap behind it.

The stand-in answers in the shape of Ola's published API description. No request leaves this computer."""

from __future__ import annotations

import logging
from dataclasses import replace
from datetime import timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from relay.api.app import create_app
from relay.core.config import load_settings
from relay.db.models import Conversation, UsageRecord
from relay.integrations import maps
from tests.integration.test_where import BANK, HERE, STREET
from tests.support.factories import practice_chat

KEY = "ola-key-for-tests"


def place(name, north=0.0001, layer="venue", at=HERE, **parts):
    """One result: `north` degrees north of HERE. 0.001 is 111 metres."""
    given = {"street_address": "17th Main", "sublocality": "Koramangala 4th Block", "locality": "Bengaluru", "postal_code": "560034", **parts}
    return {
        "formatted_address": f"{name}, 17th Main, Bengaluru, Karnataka, 560034, India", "name": name, "types": ["point_of_interest"], "layer": [layer],
        "geometry": {"location": {"lat": at["lat"] + north, "lng": at["lon"]}, "location_type": "rooftop"},
        "address_components": [{"types": [kind], "short_name": said, "long_name": said} for kind, said in given.items() if said],
    }


class BothMaps(httpx.BaseTransport):
    def __init__(self):
        self.ola, self.osm = [], []
        self.answer = [place("Test Bakery, 17th Main, Bengaluru")]

    def handle_request(self, request):
        if request.url.host == "api.olamaps.io":
            self.ola.append(request)
            if isinstance(self.answer, Exception):
                raise self.answer
            return self.answer if isinstance(self.answer, httpx.Response) else httpx.Response(200, json={"status": "ok", "results": self.answer})
        self.osm.append(request)
        return httpx.Response(200, json=BANK if request.url.params["layer"] == "poi" else STREET)


@pytest.fixture
def practice(settings, sf, clock, transport, monkeypatch):
    mine = replace(settings, maps_url="https://maps.example/reverse", ola_maps_key=KEY)
    client = TestClient(create_app(mine, session_factory=sf, clock=clock, public_demo=True, tms_transport=transport))
    client.map = client.app.state.engine.map_transport = BothMaps()
    monkeypatch.setattr(maps, "sleep", lambda _: None)
    maps.forget()
    return client


@pytest.fixture
def case(practice):
    cid, desk, _, _ = practice_chat(practice, "ADDRESS_ISSUE", "en")
    awb = practice.get(f"/api/preview/conversations/{cid}", headers=desk).json()["shipment"]["awb"]
    link = practice.get(f"/api/preview/conversations/{cid}/link", headers=desk).json()["link"]
    return {"cid": cid, "awb": awb, "desk": desk, "mine": {"Authorization": "Bearer " + link.split("#")[1].split(".", 1)[1]}}


def ask(practice, case, where=HERE):
    """The address form of the order page."""
    return practice.post(f"/api/preview/orders/{case['awb']}/where", headers=case["desk"], json=where)


def ask_in_chat(practice, case):
    return practice.post(f"/api/chat/{case['cid']}/where", headers=case["mine"], json=HERE).json()


def test_one_request_brings_the_whole_address(practice, case):
    found = ask(practice, case).json()
    assert found["address"] == {"line1": "17th Main, Koramangala 4th Block", "landmark": "Test Bakery", "city": "Bengaluru", "pincode": "560034"}
    assert found["map"] == "ola" and found["delivers"] is True
    assert len(practice.map.ola) == 1 and not practice.map.osm


def test_ola_gets_the_position_the_key_and_nothing_else(practice, case):
    ask(practice, case)
    request = practice.map.ola[0]
    assert dict(request.url.params) == {"latlng": "12.93521,77.62449", "api_key": KEY}
    assert request.url.path == "/places/v1/reverse-geocode" and "referer" not in request.headers and not request.content


def test_the_desk_asks_ola_too(practice, case):
    assert practice.post(f"/api/preview/conversations/{case['cid']}/where", headers=case["desk"], json=HERE).json()["map"] == "ola"


def test_the_chat_never_gets_an_address_from_ola(practice, case):
    """There the address becomes a message to Relay, and Ola's terms keep its data away from AI systems."""
    assert ask(practice, case).json()["map"] == "ola"
    found = ask_in_chat(practice, case)
    assert found["map"] == "osm" and found["address"]["landmark"] == "State Bank", "not from memory either"
    assert len(practice.map.ola) == 1
    assert ask(practice, case).json()["map"] == "ola"


def test_openstreetmap_never_sees_the_key(practice, case):
    practice.map.answer = []
    assert ask(practice, case).json()["map"] == "osm"
    assert len(practice.map.osm) == 2 and not [r for r in practice.map.osm if KEY in str(r.url) or KEY in str(r.headers)]


@pytest.mark.parametrize("answer", [
    httpx.Response(401, json={"message": "Unauthorized"}), httpx.Response(429), httpx.Response(500, json={"status": "zero_results", "results": []}),
    httpx.Response(200, json={"status": "zero_results", "error_message": "ZERO RESULTS", "results": []}), httpx.Response(200, text="<html>"), httpx.Response(200, json=[1]),
    httpx.Response(200, json={"results": "none"}), httpx.Response(200, json={"results": [None, {}, {"address_components": [{"types": None}, 5]}]}),
    httpx.Response(200, json={"results": [{"geometry": {"location": {"lat": "x", "lng": None}}}]}), httpx.ConnectTimeout("slow"),
    [place("Without a PIN", postal_code="")], [place("Strange PIN", postal_code="5600")], [place("Far away", north=0.01)],
    [place("Village", layer="locality", street_address="", sublocality="")],
], ids=lambda a: str(getattr(a, "status_code", ""))[:3] or type(a).__name__)
def test_openstreetmap_answers_when_ola_has_no_street_with_a_pin(practice, case, answer):
    practice.map.answer = answer
    found = ask(practice, case).json()
    assert found["map"] == "osm" and found["address"]["line1"] == "MG Road, 4th Block, Koramangala"


def test_neither_the_key_nor_the_position_is_logged(practice, case, caplog):
    practice.map.answer = httpx.ConnectError(f"no route to https://api.olamaps.io/?latlng=12.93521,77.62449&api_key={KEY}")
    with caplog.at_level(logging.DEBUG, logger="relay"):
        ask(practice, case)
    practice.map.answer = httpx.Response(403)
    with caplog.at_level(logging.DEBUG, logger="relay"):
        ask(practice, case, {"lat": 12.95, "lon": 77.6})
    said = " ".join(r.getMessage() for r in caplog.records if r.name.startswith("relay"))
    assert "api.olamaps.io" in said and "403" in said
    assert KEY not in said and "12.9" not in said


def test_the_address_is_the_nearest_ones_and_not_a_mixture(practice, case):
    practice.map.answer = [
        place("Next Street Shop", north=0.0012, street_address="80 Feet Road", postal_code="560095"),
        place("Nearest Without PIN", north=0.0001, postal_code=""),
        place("Corner Clinic", north=0.0003, street_address="1st Cross", postal_code="560 034"),
    ]
    address = ask(practice, case).json()["address"]
    assert (address["line1"], address["pincode"]) == ("1st Cross, Koramangala 4th Block", "560034")
    assert address["landmark"] == "Nearest Without PIN", "a landmark needs a name and a place, not a PIN"


@pytest.mark.parametrize(("other", "landmark"), [
    (place("Test Temple", north=0.0009), "Test Temple"), (place("Far Temple", north=0.0025), ""), (place("Some Street", layer="street"), ""), (place(""), ""), (place("bengaluru"), ""),
])
def test_a_landmark_is_a_named_place_nearby(practice, case, other, landmark):
    practice.map.answer = [place("17th Main", layer="street"), other]
    assert ask(practice, case).json()["address"]["landmark"] == landmark


def test_the_house_number_is_left_to_the_customer(practice, case):
    practice.map.answer = [place("Rose Residency", street_number="41", premise="Rose Residency")]
    line1 = ask(practice, case).json()["address"]["line1"]
    assert "41" not in line1 and "Rose" not in line1


def test_ola_stops_below_the_free_allowance_of_a_month(practice, case, sf, clock):
    assert maps.OLA.a_day * 31 < 100_000
    with sf.begin() as session:
        tenant = session.get(Conversation, case["cid"]).tenant_id
        session.add(UsageRecord(tenant_id=tenant, provider="ola", operation="map", units=1, unit="requests", created_at=clock.now() - timedelta(hours=1)))
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(maps, "OLA", maps.OLA._replace(a_day=1))
        assert ask(practice, case).json()["map"] == "osm"
    assert not practice.map.ola


def test_ola_needs_no_pause_and_does_not_use_up_openstreetmaps_day(practice, case, monkeypatch):
    waits = []
    monkeypatch.setattr(maps, "sleep", waits.append)
    for i in range(3):
        there = {"lat": round(12.95 + i / 100, 2), "lon": 77.6}
        practice.map.answer = [place("Test Bakery", at=there)]
        assert ask(practice, case, there).json()["map"] == "ola"
    assert not waits and len(practice.map.ola) == 3
    monkeypatch.setattr(maps, "OSM", maps.OSM._replace(a_day=2))
    practice.map.answer = []
    assert ask(practice, case).json()["map"] == "osm"


def test_off_asks_no_map_at_all(settings, sf, clock, transport):
    assert maps.first(replace(settings, maps_url="", ola_maps_key=KEY)) == "off"
    client = TestClient(create_app(replace(settings, maps_url="", ola_maps_key=KEY), session_factory=sf, clock=clock, public_demo=True, tms_transport=transport))
    client.map = client.app.state.engine.map_transport = BothMaps()
    cid, desk, _, _ = practice_chat(client, "ADDRESS_ISSUE", "en")
    found = client.post(f"/api/preview/conversations/{cid}/where", headers=desk, json=HERE).json()
    assert found["address"] is None and found["map"] is None and not client.map.ola + client.map.osm


def test_the_health_page_says_which_map_and_never_the_key(practice, monkeypatch):
    said = practice.get("/healthz")
    assert said.json()["map"] == "ola" and KEY not in said.text
    for name, value in {"DATABASE_URL": "postgresql://x/x", "RELAY_SECRET_KEY": "x" * 40, "RELAY_OLA_MAPS_KEY": f" {KEY} "}.items():
        monkeypatch.setenv(name, value)
    settings = load_settings()
    assert settings.ola_maps_key == KEY and KEY not in repr(settings)
