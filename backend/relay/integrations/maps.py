"""From a position to the address around it, for "Use my current location".

Asked only when somebody presses that button, and only with the position: no
name, phone number, shipment or order goes along. OpenStreetMap's public
Nominatim answers, or the Nominatim server that RELAY_MAPS_URL names, or none.

With RELAY_OLA_MAPS_KEY, the address forms ask Ola Maps first, and OpenStreetMap
when Ola has no street with a PIN code. Three of Ola's rules
(maps.olakrutrim.com, terms of 2026) shape this: its data stays away from AI
systems, so the chat never asks Ola; an address comes from one map, never from
a mixture of two; and "Ola Maps" is named where its answer is shown.

OpenStreetMap's public server allows one request a second for the whole
application, wants to know which application asks, and wants OpenStreetMap named
where its answer is shown (operations.osmfoundation.org/policies/nominatim).
Ola gives 100,000 requests a month without charge, so a day has 3,000. `_turn`
keeps both, across all instances, through the database.

What a map cannot know is left to the customer: the number of the house or flat
is never filled in, and the page asks to check the PIN code, because a map can
have the one next door.
"""

from __future__ import annotations

import logging
import math
import re
import ssl
import threading
from collections import OrderedDict
from datetime import timedelta
from time import sleep
from typing import NamedTuple

import httpx
from sqlalchemy import func, select, text
from sqlalchemy.exc import OperationalError

from relay.db.models import UsageRecord

log = logging.getLogger(__name__)
OLA_URL = "https://api.olamaps.io/places/v1/reverse-geocode"
QUEUE = "4s"  # who has to wait longer fills in the address by hand
TIMEOUT_S = 5.0
A_DEMO_A_DAY = 40
AT_THE_DOOR_M, NEAR_M = 35, 200
KEPT = 500


class Map(NamedTuple):
    provider: str  # as the usage records name it
    credit: str  # as the pages name it
    lock: int
    apart_s: float
    a_day: int


OSM = Map("map", "osm", 0x4D415053, 1.1, 2000)
OLA = Map("ola", "ola", 0x4D415054, 0.0, 3000)

_known: OrderedDict[tuple[bool, float, float], dict[str, str]] = OrderedDict()  # in memory only
_guard = threading.Lock()


def forget() -> None:
    _known.clear()


def first(settings) -> str:
    """Which map an address form asks first."""
    return "off" if not settings.maps_url else (OLA if settings.ola_maps_key else OSM).credit


def address_at(engine, tenant_id: str, lat: float, lon: float, *, demo: bool, chat: bool = False) -> dict[str, str] | None:
    """line1, landmark, city and pincode as far as the map knows them, and which `map` it was. Or None."""
    if not engine.settings.maps_url:
        return None
    ola = bool(engine.settings.ola_maps_key) and not chat
    spot = (ola, round(lat, 4), round(lon, 4))  # 11 metres
    with _guard:
        if spot in _known:
            _known.move_to_end(spot)
            return dict(_known[spot])
    found = (_ola(engine, tenant_id, lat, lon, demo) if ola else None) or _openstreetmap(engine, tenant_id, lat, lon, demo)
    if not found:
        return None
    with _guard:
        _known[spot] = found
        while len(_known) > KEPT:
            _known.popitem(last=False)
    return dict(found)


def _ola(engine, tenant_id: str, lat: float, lon: float, demo: bool) -> dict[str, str] | None:
    """One request brings the places around the position, each with its own address."""
    if not _turn(engine, tenant_id, demo, OLA):
        return None
    answer = _get(engine, OLA_URL, {"latlng": f"{round(lat, 5)},{round(lon, 5)}", "api_key": engine.settings.ola_maps_key})
    places = answer.get("results")
    places = sorted(((_away(p, lat, lon), i, p) for i, p in enumerate(places) if isinstance(p, dict)), key=lambda p: p[:2]) if isinstance(places, list) else []
    for metres, _, place in places:
        at = _parts(place)
        pincode = at.get("postal_code", "").replace(" ", "")
        line = [at.get(k, "") for k in ("street_address", "route", "neighborhood", "sublocality")]
        if metres <= NEAR_M and any(line) and re.fullmatch(r"[1-9]\d{5}", pincode):
            break
    else:
        return None  # OpenStreetMap may know more
    city = at.get("locality") or at.get("administrative_area_level_2", "")
    line1 = ", ".join(dict.fromkeys(p for p in line if p and p != city))[:160]
    said = {part.casefold() for part in (*line, city)}
    names = (_clean(str(p.get("name") or "").split(",")[0]) for metres, _, p in places if metres <= NEAR_M and "venue" in _words(p.get("layer")))
    return {"line1": line1, "landmark": next((n for n in names if n and n.casefold() not in said), ""), "city": city, "pincode": pincode, "map": OLA.credit}


def _parts(place: dict) -> dict[str, str]:
    """{"postal_code": "560095", "locality": "Bengaluru", …}; the first of each kind counts."""
    parts: dict[str, str] = {}
    given = place.get("address_components")
    for part in given if isinstance(given, list) else []:
        if isinstance(part, dict):
            for kind in _words(part.get("types")):
                parts.setdefault(kind, _clean(part.get("long_name") or part.get("short_name")))
    return parts


def _words(given: object) -> list[str]:
    return [word for word in given if isinstance(word, str)] if isinstance(given, list) else []


def _openstreetmap(engine, tenant_id: str, lat: float, lon: float, demo: bool) -> dict[str, str] | None:
    """Two requests: the street, and a place that people know."""

    def ask(layer: str) -> dict:
        if not _turn(engine, tenant_id, demo, OSM):
            return {}
        found = _get(engine, engine.settings.maps_url, {
            "format": "jsonv2", "lat": round(lat, 5), "lon": round(lon, 5), "zoom": 18, "addressdetails": 1, "accept-language": "en", "layer": layer,
        })
        return found if isinstance(found.get("address"), dict) else {}

    street = ask("address")
    if not street:
        return None
    landmark = ask("poi")
    at = street["address"]
    building = _name(street) if street.get("category") == "building" and _metres(street, lat, lon) <= AT_THE_DOOR_M else ""
    town = _clean(at.get("city") or at.get("town"))
    small = _clean(at.get("village") or at.get("hamlet"))
    parts = [building, *(_clean(at.get(k)) for k in ("road", "neighbourhood", "suburb")), *([] if town else [small])]
    return {
        "line1": ", ".join(dict.fromkeys(p for p in parts if p))[:160],
        "landmark": _name(landmark) if landmark.get("category") != "highway" and _metres(landmark, lat, lon) <= NEAR_M else "",
        "city": town or _clean(at.get("state_district") or at.get("county")) or small,
        "pincode": re.sub(r"\D", "", str(at.get("postcode") or ""))[:6],
        "map": OSM.credit,
    }


def _get(engine, url: str, params: dict) -> dict:
    """The answer, or {}. The address of a request holds the position and may hold a key, so it is never logged."""
    try:
        with httpx.Client(timeout=TIMEOUT_S, transport=engine.map_transport) as client:
            answer = client.get(url, headers={"User-Agent": "Relay delivery support"}, params=params)
        if answer.status_code != 200:
            log.warning("The map at %s answered %s", httpx.URL(url).host, answer.status_code)
            return {}
        found = answer.json()
    except (httpx.HTTPError, ssl.SSLError, ValueError) as problem:
        log.warning("The map at %s did not answer: %s", httpx.URL(url).host, type(problem).__name__)
        return {}
    return found if isinstance(found, dict) else {}


def _turn(engine, tenant_id: str, demo: bool, of: Map) -> bool:
    """Waits until this application may ask again. False when the day's requests are used up or too many wait."""
    try:
        with engine.sf.begin() as db:
            db.execute(text(f"SET LOCAL lock_timeout = '{QUEUE}'"))
            db.execute(select(func.pg_advisory_xact_lock(of.lock)))
            now = engine.clock.now()
            today = [UsageRecord.operation == "map", UsageRecord.provider == of.provider, UsageRecord.created_at > now - timedelta(days=1)]
            last, used = db.execute(select(func.max(UsageRecord.created_at), func.count()).where(*today)).one()
            if used >= of.a_day or (demo and db.scalar(select(func.count()).where(*today, UsageRecord.tenant_id == tenant_id)) >= A_DEMO_A_DAY):
                return False
            wait = of.apart_s - (now - last).total_seconds() if last else 0
            if wait > 0:
                sleep(wait)
            db.add(UsageRecord(tenant_id=tenant_id, provider=of.provider, operation="map", units=1, unit="requests", created_at=now + timedelta(seconds=max(wait, 0))))
    except OperationalError:
        return False
    return True


def _clean(value: object) -> str:
    return re.sub(r"[\s,;:<>]+", " ", value).strip()[:70] if isinstance(value, str) else ""


def _name(place: dict) -> str:
    return _clean(place.get("name"))


def _metres(place: dict, lat: float, lon: float) -> float:
    try:
        north, east = float(place["lat"]) - lat, (float(place["lon"]) - lon) * math.cos(math.radians(lat))
    except (KeyError, TypeError, ValueError):
        return math.inf
    return math.hypot(north, east) * 111_320


def _away(place: dict, lat: float, lon: float) -> float:
    """Ola's places keep their position under geometry.location, as lat and lng."""
    shape = place.get("geometry")
    at = shape.get("location") if isinstance(shape, dict) else None
    return _metres({"lat": at.get("lat"), "lon": at.get("lng")}, lat, lon) if isinstance(at, dict) else math.inf
