"""In-memory fake of the Dellivery TMS, for offline tests and local demos.

Shapes follow what the live sandbox returned on 2026-12-21 (shape probes on
owned sandbox tenants, no customer data):
- list envelope {data, page, per_page, total, next_page}; lookup by AWB
- reattempt -> 200 with a shipment view {awb, status, next_attempt, ...}
- writes deduplicated ONLY when an Idempotency-Key header is sent; a replay
  carries "Idempotent-Replay: true". The same key with a DIFFERENT payload
  replays the original response without applying the new one (live does
  not reject it). Without a key, or with a new key, a repeated reattempt
  books the courier twice
- timeline entries {at, event, detail}; a re-attempt's detail is
  "YYYY-MM-DD slot: note"
- errors {"error": {"code", "message"}}; reattempt after opt-out -> 409
- address: 422 BAD_PINCODE (not 6 digits) / NOT_SERVICEABLE; success echoes
  the address into an ADDRESS_UPDATED timeline detail and the NDR stays open
- payment-mode prepaid -> payment_mode PREPAID_PENDING, a payment link and a
  PAYMENT_LINK_SENT event; any other mode -> 422 BAD_MODE
- rto -> status RTO_CONFIRMED, NDR closed; a LATER re-attempt is still
  accepted and flips the shipment back (live hazard observed 2026-12-22)
- optional 30 requests/minute/key rate limit with Retry-After

Not reproduced: the live service's random 5xx (use FaultyTransport) and any
behaviour not yet observed. This is not the real TMS.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
import secrets
import threading
from collections import deque
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from relay.core.clock import IST, Clock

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


STORED = ("ndrs", "shipments", "idempotency", "bookings", "opt_outs")  # what an account keeps


class FakeTmsCore:
    def __init__(self, clock: Clock, *, rate_limit_per_minute: int | None = None, awb_prefix: str = "SBX"):
        self.clock = clock
        self.awb_prefix = awb_prefix
        self.rate_limit_per_minute = rate_limit_per_minute
        self._tenants: dict[str, _Tenant] = {}
        self._lock = threading.RLock()
        self.request_log: list[LoggedRequest] = []
        self.unserviceable_pincodes: set[str] = set()
        # Emulates an eventually consistent read model: the next N shipment
        # reads omit reattempt entries even though the write was applied.
        self.timeline_lag_reads = 0
        self.shipment_lag_reads = 0
        self.keeps_streets = True  # off where the state is stored (stored.py)

    # -- test/demo helpers -------------------------------------------------
    def create_tenant(self, name: str, *, api_key: str | None = None) -> str:
        key = api_key or "tk_test_" + secrets.token_hex(16)
        with self._lock:
            self._tenants[key] = _Tenant(name=name)
        return key

    def load(self, api_key: str, state: dict[str, Any] | None) -> None:
        """An account as `dump` gave it, or a new one."""
        kept = {name: copy.deepcopy(state[name]) for name in STORED} if state else {}
        self._tenants[api_key] = _Tenant(name="stored", **kept)

    def dump(self, api_key: str) -> dict[str, Any]:
        """Everything about an account that must outlive this process, as JSON."""
        tenant = self._tenants[api_key]
        return {name: getattr(tenant, name) for name in STORED}

    def seed_ndr(self, api_key: str, ndr: dict[str, Any]) -> None:
        with self._lock:
            tenant = self._tenants[api_key]
            record = dict(ndr)
            record.setdefault("status", "open")
            tenant.ndrs[record["ndr_id"]] = record
            shipment = tenant.shipments.setdefault(
                record["awb"],
                {
                    "awb": record["awb"],
                    "brand": record.get("brand"),
                    "status": "NDR",
                    "payment_mode": record.get("payment_mode", "COD"),
                    "next_attempt": None,
                    "opted_out": False,
                    "timeline": [],
                },
            )
            shipment["status"] = "NDR"
            shipment["timeline"].append(
                {
                    "at": record.get("attempted_at") or self._now_iso(),
                    "event": "DELIVERY_FAILED",
                    "detail": str(record.get("reason_code") or ""),
                }
            )

    def adopt(self, api_key: str, shipment: dict[str, Any], ndrs: list[dict[str, Any]]) -> None:
        """A shipment of another TMS, as that one shows it."""
        with self._lock:
            tenant = self._tenants[api_key]
            tenant.shipments.setdefault(shipment["awb"], copy.deepcopy(shipment))
            for ndr in ndrs:
                tenant.ndrs.setdefault(ndr["ndr_id"], copy.deepcopy(ndr))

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
            key = self.create_tenant(str(name))
            return 201, {}, {"tenant_id": "tn_" + key[-8:], "api_key": key, "ndr_events": 0}

        tenant = self._auth(headers)
        if tenant is None:
            return 401, {}, _err("UNAUTHORIZED", "missing or invalid API key")
        limited = self._rate_limit(tenant)
        if limited is not None:
            return 429, {"Retry-After": str(limited)}, _err("RATE_LIMITED", "too many requests")

        if method == "GET" and path == "/v1/ndr":
            return self._list_ndrs(tenant, query)
        m = re.fullmatch(r"/v1/shipments/([^/]+)", path)
        if method == "GET" and m:
            shipment = tenant.shipments.get(m.group(1))
            if shipment is None:
                return 404, {}, _err("NOT_FOUND", "shipment not found")
            view = json.loads(json.dumps(shipment))
            # Lag only hides a write that exists: reads made before any re-attempt
            # (such as Relay's pre-write check) see nothing to hide.
            if (self.timeline_lag_reads or self.shipment_lag_reads) and any(e.get("event") == "REATTEMPT_SCHEDULED" for e in view["timeline"]):
                view["timeline"] = [e for e in view["timeline"] if e.get("event") != "REATTEMPT_SCHEDULED"]
                if self.shipment_lag_reads:
                    self.shipment_lag_reads -= 1
                    view |= {"status": "NDR", "next_attempt": None}
                else:
                    self.timeline_lag_reads -= 1
            return 200, {}, view
        m = re.fullmatch(r"/v1/pincodes/([^/]+)", path)
        if method == "GET" and m:
            pin = m.group(1)
            valid = bool(re.fullmatch(r"[1-9]\d{5}", pin))
            return 200, {}, {"pincode": pin, "valid": valid,
                             "serviceable": valid and pin not in self.unserviceable_pincodes}
        if method == "POST" and path == "/v1/sandbox/ndr":
            return self._sandbox_ndr(tenant, body or {})
        m = re.fullmatch(r"/v1/shipments/([^/]+)/(reattempt|opt-out|address|rto|payment-mode)", path)
        if method == "POST" and m:
            return self._write(tenant, m.group(1), m.group(2), headers.get("idempotency-key"), body or {})
        return 404, {}, _err("NOT_FOUND", "no such route")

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
            "data": json.loads(json.dumps(chunk)),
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
                # Live behaviour: a reused key replays the ORIGINAL response even
                # when the payload differs. The new payload is silently ignored.
                _digest, status, response = stored
                return status, {"Idempotent-Replay": "true"}, json.loads(json.dumps(response))

        status, response = self._apply(tenant, awb, op, body)
        if key and status < 500:
            tenant.idempotency[key] = (digest, status, response)
        return status, {}, response

    def _apply(self, tenant: _Tenant, awb: str, op: str, body: dict[str, Any]):
        shipment = tenant.shipments.get(awb)
        if shipment is None:
            return 404, _err("NOT_FOUND", "shipment not found")
        if op == "opt-out":
            if awb not in tenant.opt_outs:
                tenant.opt_outs.append(awb)
            shipment["opted_out"] = True
            shipment["timeline"].append({"at": self._now_iso(), "event": "CUSTOMER_OPTED_OUT", "detail": ""})
            return 200, self._view(shipment)

        if shipment.get("opted_out"):
            return 409, _err("OPTED_OUT", "customer opted out")
        if op in ("address", "payment-mode", "rto"):
            detail = ""
            if op == "address":
                pin = str(body.get("pincode") or "")
                if not re.fullmatch(r"[1-9]\d{5}", pin):
                    return 422, _err("BAD_PINCODE", "pincode must be 6 digits")
                if pin in self.unserviceable_pincodes:
                    return 422, _err("NOT_SERVICEABLE", "pincode not serviceable")
                if not all(body.get(k) for k in ("line1", "landmark", "city")):
                    return 422, _err("BAD_ADDRESS", "incomplete address")
                kept = ("line1", "landmark", "city", "pincode") if self.keeps_streets else ("city", "pincode")
                shipment["address"] = {k: body[k] for k in kept}
                event = "ADDRESS_UPDATED"
                # Live echoes the new address into the timeline detail; the NDR stays open.
                detail = f"{body['line1']}, {body['city']} {pin}" if self.keeps_streets else f"{body['city']} {pin}"
            elif op == "payment-mode":
                if body.get("mode") != "prepaid":
                    return 422, _err("BAD_MODE", "invalid mode")
                shipment["payment_mode"] = "PREPAID_PENDING"
                shipment["payment_link"] = "https://pay.example.invalid/" + secrets.token_hex(6)
                event = "PAYMENT_LINK_SENT"
            else:
                shipment["status"] = "RTO_CONFIRMED"
                event = "RTO_CONFIRMED"
                for ndr in tenant.ndrs.values():
                    if ndr["awb"] == awb:
                        ndr["status"] = "closed"
            shipment["timeline"].append({"event": event, "at": self._now_iso(), "detail": detail})
            return 200, self._view(shipment)
        error = self._validate_reattempt(body)
        if error:
            return 422, _err("BAD_DATE" if error != "invalid_slot" else "BAD_SLOT", error)
        # Live accepted a re-attempt after RTO_CONFIRMED (observed 2026-12-22) and
        # flipped the shipment back; only Relay's own pre-write check prevents it.
        if shipment["status"] not in ("NDR", "REATTEMPT_SCHEDULED", "RTO_CONFIRMED"):
            return 409, _err("NOT_ELIGIBLE", "shipment not eligible")
        now = self._now_iso()
        tenant.bookings.append({"awb": awb, "date": body["date"], "slot": body["slot"], "created_at": now})
        shipment["status"] = "REATTEMPT_SCHEDULED"
        shipment["next_attempt"] = {"date": body["date"], "slot": body["slot"]}
        note = str(body.get("note") or "").strip()
        detail = f"{body['date']} {body['slot']}" + (f": {note}" if note else "")
        shipment["timeline"].append({"at": now, "event": "REATTEMPT_SCHEDULED", "detail": detail})
        for ndr in tenant.ndrs.values():
            if ndr["awb"] == awb and ndr.get("status") == "open":
                ndr["status"] = "actioned"
        return 200, self._view(shipment)

    def _view(self, shipment: dict[str, Any]) -> dict[str, Any]:
        keys = ("awb", "status", "next_attempt", "payment_mode", "payment_link", "address", "opted_out")
        return json.loads(json.dumps({k: shipment.get(k) for k in keys}))

    def _sandbox_ndr(self, tenant: _Tenant, body: dict[str, Any]):
        n = len(tenant.ndrs) + 1
        suffix = secrets.token_hex(3).upper()
        ndr = {
            "ndr_id": f"{self.awb_prefix}-NDR-{suffix}{n:03d}",
            "awb": f"{self.awb_prefix}{suffix}{n:04d}",
            "reason_code": body.get("reason_code") or "CUSTOMER_NOT_REACHABLE",
            "brand": "Demo Store",
            "items": [{"sku": "TEST-KURTA-1", "name": "Test Kurta", "qty": 1}],
            "payment_mode": "COD",
            "cod_amount": 399,
            "customer": {"preferred_language": body.get("language"),
                         "name": body.get("customer_name") or "Test Customer"},
            "address": {"city": body.get("city") or "Hyderabad", "pincode": "500081"},
            "attempt_no": 1,
            "attempted_at": self._now_iso(),
            "status": "open",
        }
        self.seed_ndr(next(k for k, t in self._tenants.items() if t is tenant), ndr)
        return 201, {}, json.loads(json.dumps(ndr))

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


def _err(code: str, message: str) -> dict[str, Any]:
    return {"error": {"code": code, "message": message}}


def parse_at(value: str) -> datetime:
    return datetime.fromisoformat(value)
