"""From a position to the address around it, for "Use my current location".

Asked only when somebody presses that button, and only with the position: no
name, phone number, shipment or order goes along. OpenStreetMap's public
Nominatim answers unless RELAY_MAPS_URL names a server of your own.

The public server allows one request a second for the whole application, wants
to know which application asks, and wants OpenStreetMap named where its answer
is shown (operations.osmfoundation.org/policies/nominatim). `_turn` keeps the
pace across all instances, through the database.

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

import httpx
from sqlalchemy import func, select, text
from sqlalchemy.exc import OperationalError

from relay.db.models import UsageRecord

log = logging.getLogger(__name__)
APART_S = 1.1
QUEUE = "4s"  # who has to wait longer fills in the address by hand
TIMEOUT_S = 5.0
A_DAY, A_DEMO_A_DAY = 2000, 40
AT_THE_DOOR_M, NEAR_M = 35, 200
KEPT = 500
_LOCK = 0x4D415053
_known: OrderedDict[tuple[float, float], dict[str, str]] = OrderedDict()  # in memory only
_guard = threading.Lock()


def forget() -> None:
    _known.clear()


def address_at(engine, tenant_id: str, lat: float, lon: float, *, demo: bool) -> dict[str, str] | None:
    """line1, landmark, city and pincode as far as the map knows them, or None."""
    if not engine.settings.maps_url:
        return None
    spot = (round(lat, 4), round(lon, 4))  # 11 metres
    with _guard:
        if spot in _known:
            _known.move_to_end(spot)
            return dict(_known[spot])

    def ask(layer: str) -> dict:
        if not _turn(engine, tenant_id, demo):
            return {}
        try:
            with httpx.Client(timeout=TIMEOUT_S, transport=engine.map_transport) as client:
                answer = client.get(engine.settings.maps_url, headers={"User-Agent": "Relay delivery support"}, params={
                    "format": "jsonv2", "lat": round(lat, 5), "lon": round(lon, 5), "zoom": 18, "addressdetails": 1, "accept-language": "en", "layer": layer,
                })
            found = answer.json() if answer.status_code == 200 else {}
        except (httpx.HTTPError, ssl.SSLError, ValueError) as problem:
            log.warning("The map did not answer: %s", type(problem).__name__)
            return {}
        return found if isinstance(found, dict) and isinstance(found.get("address"), dict) else {}

    street = ask("address")
    if not street:
        return None
    landmark = ask("poi")
    at = street["address"]
    building = _name(street) if street.get("category") == "building" and _metres(street, lat, lon) <= AT_THE_DOOR_M else ""
    town = _clean(at.get("city") or at.get("town"))
    small = _clean(at.get("village") or at.get("hamlet"))
    parts = [building, *(_clean(at.get(k)) for k in ("road", "neighbourhood", "suburb")), *([] if town else [small])]
    found = {
        "line1": ", ".join(dict.fromkeys(p for p in parts if p))[:160],
        "landmark": _name(landmark) if landmark.get("category") != "highway" and _metres(landmark, lat, lon) <= NEAR_M else "",
        "city": town or _clean(at.get("state_district") or at.get("county")) or small,
        "pincode": re.sub(r"\D", "", str(at.get("postcode") or ""))[:6],
    }
    with _guard:
        _known[spot] = found
        while len(_known) > KEPT:
            _known.popitem(last=False)
    return dict(found)


def _turn(engine, tenant_id: str, demo: bool) -> bool:
    """Waits until this application may ask again. False when the day's requests are used up or too many wait."""
    try:
        with engine.sf.begin() as db:
            db.execute(text(f"SET LOCAL lock_timeout = '{QUEUE}'"))
            db.execute(select(func.pg_advisory_xact_lock(_LOCK)))
            now = engine.clock.now()
            today = [UsageRecord.operation == "map", UsageRecord.created_at > now - timedelta(days=1)]
            last, used = db.execute(select(func.max(UsageRecord.created_at), func.count()).where(*today)).one()
            if used >= A_DAY or (demo and db.scalar(select(func.count()).where(*today, UsageRecord.tenant_id == tenant_id)) >= A_DEMO_A_DAY):
                return False
            wait = APART_S - (now - last).total_seconds() if last else 0
            if wait > 0:
                sleep(wait)
            db.add(UsageRecord(tenant_id=tenant_id, provider="map", operation="map", units=1, unit="requests", created_at=now + timedelta(seconds=max(wait, 0))))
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
