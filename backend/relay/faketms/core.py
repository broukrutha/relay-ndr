"""In-memory fake of the Dellivery TMS, for offline tests and local demos.

It models the behaviour the kick-off call describes:
- paginated NDR feed (50 per page), targeted lookup by AWB
- writes deduplicated ONLY when an Idempotency-Key header is sent;
  without a key a repeated reattempt books the courier twice
- optional 30 requests/minute/key rate limit with Retry-After
- shipment timeline that records each write

This is not the real TMS. Live behaviour must be confirmed in the sandbox.
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import threading
from collections import deque
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from relay.clock import IST, Clock

SLOTS = ("morning", "afternoon", "evening")


@dataclass
class _Tenant:
    name: str
    ndrs: dict[str, dict[str, Any]] = field(default_factory=dict)
    shipments: dict[str, dict[str, Any]] = field(default_factory=dict)
    idempotency: dict[str, tuple[str, int, dict[str, Any]]] = field(default_factory=dict)
    bookings: list[dict[str, Any]] = field(default_factory=list)
    opt_outs: list[str] = field(default_factory=list)
    hits: deque = field(default_factory=deque)


@dataclass
class LoggedRequest:
    key_tag: str
    method: str
    path: str
    idempotency_key: str | None
    payload: dict[str, Any] | None
    status: int
    at: datetime


class FakeTmsCore:
    def __init__(self, clock: Clock, *, rate_limit_per_minute: int | None = None):
        self.clock = clock
        self.rate_limit_per_minute = rate_limit_per_minute
        self._tenants: dict[str, _Tenant] = {}
        self._lock = threading.RLock()
        self.request_log: list[LoggedRequest] = []
        self.unserviceable_pincodes: set[str] = set()
        # Emulates an eventually consistent read model: the next N shipment
        # reads omit reattempt entries even though the write was applied.
        self.timeline_lag_reads = 0

    # -- test/demo helpers -------------------------------------------------
    def create_tenant(self, name: str) -> str:
        key = "tk_test_" + secrets.token_urlsafe(18)
        with self._lock:
            self._tenants[key] = _Tenant(name=name)
        return key

    def seed_ndr(self, api_key: str, ndr: dict[str, Any]) -> None:
        with self._lock:
            tenant = self._tenants[api_key]
            record = dict(ndr)
            record.setdefault("status", "open")
            tenant.ndrs[record["ndr_id"]] = record
            shipment = tenant.shipments.setdefault(
                record["awb"], {"awb": record["awb"], "status": "NDR", "timeline": []}
            )
            shipment["status"] = "NDR"
            shipment["timeline"].append(
                {
                    "at": record.get("attempted_at") or self._now_iso(),
                    "event": "DELIVERY_FAILED",
                    "ndr_id": record["ndr_id"],
                    "reason_code": record.get("reason_code"),
                }
            )

    def bookings(self, api_key: str, awb: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            items = self._tenants[api_key].bookings
            return [b for b in items if awb is None or b["awb"] == awb]

    def opt_outs(self, api_key: str) -> list[str]:
        with self._lock:
            return list(self._tenants[api_key].opt_outs)

    def writes(self, path_suffix: str) -> list[LoggedRequest]:
        return [r for r in self.request_log if r.method == "POST" and r.path.endswith(path_suffix)]

    # -- request handling --------------------------------------------------
    def handle(
        self,
        method: str,
        path: str,
        query: dict[str, str],
        headers: dict[str, str],
        body: dict[str, Any] | None,
    ) -> tuple[int, dict[str, str], dict[str, Any]]:
        with self._lock:
            status, extra_headers, payload = self._route(method, path, query, headers, body)
            auth = headers.get("authorization", "")
            tag = hashlib.sha256(auth.encode()).hexdigest()[:8]
            self.request_log.append(
                LoggedRequest(tag, method, path, headers.get("idempotency-key"), body, status, self.clock.now())
            )
            return status, extra_headers, payload

    def _route(self, method, path, query, headers, body):
        if method == "POST" and path == "/v1/sandbox/tenants":
            name = (body or {}).get("name") or "sandbox"
            return 201, {}, {"api_key": self.create_tenant(str(name)), "name": name}

        tenant = self._auth(headers)
        if tenant is None:
            return 401, {}, {"error": "unauthorized"}
        limited = self._rate_limit(tenant)
        if limited is not None:
            return 429, {"Retry-After": str(limited)}, {"error": "rate_limited"}

        if method == "GET" and path == "/v1/ndr":
            return self._list_ndrs(tenant, query)
        m = re.fullmatch(r"/v1/shipments/([^/]+)", path)
        if method == "GET" and m:
            shipment = tenant.shipments.get(m.group(1))
            if shipment is None:
                return 404, {}, {"error": "shipment_not_found"}
            view = json.loads(json.dumps(shipment))
            if self.timeline_lag_reads > 0:
                self.timeline_lag_reads -= 1
                view["timeline"] = [e for e in view["timeline"] if e.get("event") != "REATTEMPT_SCHEDULED"]
            return 200, {}, view
        m = re.fullmatch(r"/v1/pincodes/(\d+)", path)
        if method == "GET" and m:
            pin = m.group(1)
            if len(pin) != 6:
                return 422, {}, {"error": "invalid_pincode"}
            return 200, {}, {"pincode": pin, "serviceable": pin not in self.unserviceable_pincodes}
        m = re.fullmatch(r"/v1/shipments/([^/]+)/(reattempt|opt-out)", path)
        if method == "POST" and m:
            return self._write(tenant, m.group(1), m.group(2), headers.get("idempotency-key"), body or {})
        return 404, {}, {"error": "not_found"}

    def _auth(self, headers: dict[str, str]) -> _Tenant | None:
        auth = headers.get("authorization", "")
        if not auth.lower().startswith("bearer "):
            return None
        return self._tenants.get(auth[7:].strip())

    def _rate_limit(self, tenant: _Tenant) -> int | None:
        if not self.rate_limit_per_minute:
            return None
        now = self.clock.now()
        while tenant.hits and (now - tenant.hits[0]).total_seconds() >= 60:
            tenant.hits.popleft()
        if len(tenant.hits) >= self.rate_limit_per_minute:
            wait = 60 - (now - tenant.hits[0]).total_seconds()
            return max(1, int(wait + 0.999))
        tenant.hits.append(now)
        return None

    def _list_ndrs(self, tenant: _Tenant, query: dict[str, str]):
        items = list(tenant.ndrs.values())
        if "awb" in query:
            items = [n for n in items if n["awb"] == query["awb"]]
        if "status" in query:
            items = [n for n in items if n.get("status") == query["status"]]
        page = max(1, int(query.get("page", 1)))
        per_page = min(100, max(1, int(query.get("per_page", 50))))
        start = (page - 1) * per_page
        chunk = items[start : start + per_page]
        next_page = page + 1 if start + per_page < len(items) else None
        return 200, {}, {
            "items": json.loads(json.dumps(chunk)),
            "page": page,
            "per_page": per_page,
            "total": len(items),
            "next_page": next_page,
        }

    def _write(self, tenant: _Tenant, awb: str, op: str, key: str | None, body: dict[str, Any]):
        digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
        if key:
            stored = tenant.idempotency.get(key)
            if stored is not None:
                stored_digest, status, response = stored
                if stored_digest != digest:
                    return 422, {}, {"error": "idempotency_key_reused_with_different_payload"}
                return status, {"Idempotent-Replayed": "true"}, json.loads(json.dumps(response))

        status, response = self._apply(tenant, awb, op, body)
        if key and status < 500:
            tenant.idempotency[key] = (digest, status, response)
        return status, {}, response

    def _apply(self, tenant: _Tenant, awb: str, op: str, body: dict[str, Any]):
        shipment = tenant.shipments.get(awb)
        if shipment is None:
            return 404, {"error": "shipment_not_found"}
        if op == "opt-out":
            if awb not in tenant.opt_outs:
                tenant.opt_outs.append(awb)
            shipment["timeline"].append({"at": self._now_iso(), "event": "CUSTOMER_OPTED_OUT"})
            return 200, {"awb": awb, "opted_out": True}

        error = self._validate_reattempt(body)
        if error:
            return 422, {"error": error}
        if shipment["status"] not in ("NDR", "REATTEMPT_SCHEDULED"):
            return 409, {"error": "shipment_not_eligible"}
        booking = {
            "reattempt_id": "ra_" + secrets.token_hex(6),
            "awb": awb,
            "date": body["date"],
            "slot": body["slot"],
            "created_at": self._now_iso(),
        }
        tenant.bookings.append(booking)
        shipment["status"] = "REATTEMPT_SCHEDULED"
        shipment["scheduled_reattempt"] = {"date": body["date"], "slot": body["slot"]}
        shipment["timeline"].append(
            {
                "at": booking["created_at"],
                "event": "REATTEMPT_SCHEDULED",
                "date": body["date"],
                "slot": body["slot"],
                "reattempt_id": booking["reattempt_id"],
            }
        )
        for ndr in tenant.ndrs.values():
            if ndr["awb"] == awb and ndr.get("status") == "open":
                ndr["status"] = "actioned"
        return 201, {"reattempt_id": booking["reattempt_id"], "awb": awb, "date": body["date"], "slot": body["slot"], "status": "scheduled"}

    def _validate_reattempt(self, body: dict[str, Any]) -> str | None:
        try:
            requested = date.fromisoformat(str(body.get("date")))
        except ValueError:
            return "invalid_date"
        if body.get("slot") not in SLOTS:
            return "invalid_slot"
        today = self.clock.now().astimezone(IST).date()
        if requested < today or requested > today + timedelta(days=3) or requested.weekday() == 6:
            return "date_not_allowed"
        return None

    def _now_iso(self) -> str:
        return self.clock.now().astimezone(IST).isoformat()


def parse_at(value: str) -> datetime:
    return datetime.fromisoformat(value)
