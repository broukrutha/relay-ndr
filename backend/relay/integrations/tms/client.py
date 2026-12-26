"""HTTP client for the Dellivery TMS.

Error classes say what the caller may safely assume:
- TmsNotSent:     the request never reached the TMS; nothing happened.
- TmsAmbiguous:   a write may or may not have been applied (timeout after
                  sending, dropped connection, 5xx on a write). Retry only
                  with the same Idempotency-Key and payload, after reconciling.
- TmsRateLimited: rejected before processing; retry after `retry_after`.
- TmsUnavailable: a read failed transiently.
- TmsRejected:    permanent 4xx; do not retry unchanged.

Exception messages never include request bodies, keys or customer data.

Response shapes follow the sandbox's published API. They are tolerant
of envelope differences until verified against the live sandbox docs.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import quote

import httpx

from relay.core.clock import Clock, SystemClock


def _seg(value: object) -> str:
    """One URL path segment. AWBs and PINs come from untrusted input, so "/",
    "?" or ".." must never reach the TMS as path syntax."""
    return quote(str(value), safe="")


class TmsError(Exception):
    pass


class TmsNotSent(TmsError):
    pass


class TmsAmbiguous(TmsError):
    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class TmsRateLimited(TmsError):
    def __init__(self, retry_after: float):
        super().__init__(f"rate limited, retry after {retry_after}s")
        self.retry_after = retry_after


class TmsUnavailable(TmsError):
    pass


class TmsRejected(TmsError):
    def __init__(self, status_code: int, code: str | None):
        super().__init__(f"rejected with HTTP {status_code} ({code or 'no code'})")
        self.status_code = status_code
        self.code = code


class TmsNotFound(TmsRejected):
    pass


@dataclass(frozen=True)
class WriteResult:
    status_code: int
    body: dict[str, Any]
    replayed: bool


@dataclass(frozen=True)
class NdrPage:
    items: list[dict[str, Any]]
    next_page: int | None
    total: int | None = None  # NDRs in the whole feed, when the TMS says so


def _retry_after(response: httpx.Response, clock: Clock) -> float:
    raw = response.headers.get("Retry-After", "")
    try:
        seconds = float(raw)
    except ValueError:
        try:
            # HTTP also allows a date. Use the same clock as the shared limit.
            seconds = (parsedate_to_datetime(raw) - clock.now()).total_seconds()
        except (ValueError, TypeError, OverflowError):
            return 2.0
    return min(86400.0, max(0.1, seconds)) if math.isfinite(seconds) else 86400.0


def _error_code(response: httpx.Response) -> str | None:
    try:
        body = response.json()
    except ValueError:
        return None
    if isinstance(body, dict):
        value = body.get("error") or body.get("code")
        if isinstance(value, dict):
            value = value.get("code")
        # Some upstream services put a sentence or even an address in the
        # code field. Only known identifiers may reach a stored rejection.
        if isinstance(value, str) and value in {
            "BAD_ADDRESS", "BAD_DATE", "BAD_MODE", "BAD_PINCODE", "BAD_SLOT",
            "NOT_ELIGIBLE", "NOT_FOUND", "NOT_SERVICEABLE", "OPTED_OUT",
            "RATE_LIMITED", "UNAUTHORIZED", "FORBIDDEN", "IDEMPOTENCY_CONFLICT",
        }:
            return value
    return None


def _items(body: Any) -> list[dict[str, Any]]:
    if isinstance(body, list):
        return body
    for key in ("items", "data", "ndrs", "results"):
        if isinstance(body.get(key), list):
            return [event for event in body[key] if isinstance(event, dict)]
    return []


def _next_page(body: Any) -> int | None:
    if not isinstance(body, dict):
        return None
    value = body.get("next_page")
    if value is None and isinstance(body.get("pagination"), dict):
        value = body["pagination"].get("next_page")
    return int(value) if value is not None else None


class TmsClient:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        *,
        http: httpx.Client | None = None,
        transport: httpx.BaseTransport | None = None,
        timeout: float = 10.0,
        reserve=None,
        hold_back=None,
        clock: Clock | None = None,
        test_tms=None,
    ):
        """`http` is a client shared with other tenants: it stays open on close.
        `test_tms` answers for the shipments of a demo account that the sandbox did not take."""
        self.clock = clock or SystemClock()
        self.reserve, self._hold_back = reserve, hold_back
        self._api_key, self._test_tms = api_key, test_tms
        self._base = base_url.rstrip("/")
        self._headers = {"Authorization": f"Bearer {api_key}", "Accept": "application/json"}
        self._shared = http is not None
        self._client = http or httpx.Client(
            base_url=self._base, headers=self._headers, timeout=timeout, transport=transport
        )

    def close(self) -> None:
        if not self._shared:
            self._client.close()

    def __enter__(self) -> TmsClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # -- transport -------------------------------------------------------
    def _send(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
        idempotency_key: str | None = None,
        spare: bool = False,
    ) -> httpx.Response:
        if self.reserve:
            self.reserve(spare or (path == "/v1/ndr" and "page" in (params or {})))
        is_write = method != "GET"
        headers = {**self._headers, "Idempotency-Key": idempotency_key} if idempotency_key else self._headers
        awb = (params or {}).get("awb") or path.removeprefix("/v1/shipments/")
        client = self._test_tms if self._test_tms and self._test_tms.holds(self._api_key, awb) else self._client
        try:
            response = client.request(method, self._base + path, params=params, json=json, headers=headers)
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as exc:
            raise TmsNotSent(f"{method}: not sent ({type(exc).__name__})") from None
        except httpx.TransportError as exc:
            if is_write:
                raise TmsAmbiguous(f"write outcome unknown ({type(exc).__name__})") from None
            raise TmsUnavailable(f"read failed ({type(exc).__name__})") from None

        status = response.status_code
        if status == 429:
            wait = _retry_after(response, self.clock)
            if self._hold_back:
                self._hold_back(wait)
            raise TmsRateLimited(wait)
        if 300 <= status < 400 or status >= 500:
            if is_write:
                raise TmsAmbiguous(f"write outcome unknown (HTTP {status})", status)
            raise TmsUnavailable(f"read failed (HTTP {status})")
        if status == 404:
            raise TmsNotFound(status, _error_code(response))
        if status >= 400:
            raise TmsRejected(status, _error_code(response))
        return response

    def _read_ndrs(self, params: dict[str, Any], patience_s: float = 5, tries: int = 3) -> Any:
        # Only feed reads retry here. The durable runner owns all write retries.
        # `patience_s` is how long a rate limit may take, all tries together.
        for attempt in range(tries):
            try:
                response = self._send("GET", "/v1/ndr", params=params)
                try:
                    return response.json()
                except ValueError:
                    raise TmsUnavailable("invalid NDR response") from None
            except TmsRateLimited as exc:
                if attempt == tries - 1 or exc.retry_after > patience_s:
                    raise
                patience_s -= exc.retry_after
                self.clock.sleep(exc.retry_after)
            except (TmsUnavailable, TmsNotSent):
                if attempt == tries - 1:
                    raise
                self.clock.sleep(min(2, 0.25 * 2**attempt))

    def _write(self, path: str, payload: dict[str, Any], idempotency_key: str) -> WriteResult:
        response = self._send("POST", path, json=payload, idempotency_key=idempotency_key)
        try:
            body = response.json() if response.content else {}
        except ValueError:
            body = {}
        # Live sandbox sends "Idempotent-Replay: true" (observed 2026-12-21).
        replayed = any(
            response.headers.get(name, "").lower() == "true" for name in ("Idempotent-Replay", "Idempotent-Replayed")
        )
        return WriteResult(response.status_code, body if isinstance(body, dict) else {}, replayed)

    # -- reads -----------------------------------------------------------
    def list_ndrs(self, *, status: str = "open", page: int = 1, per_page: int = 50) -> NdrPage:
        body = self._read_ndrs({"status": status, "page": page, "per_page": per_page})
        total = body.get("total") if isinstance(body, dict) else None
        return NdrPage(items=_items(body), next_page=_next_page(body), total=total if isinstance(total, int) else None)

    def find_ndrs_by_awb(self, awb: str, patience_s: float = 5, tries: int = 3) -> list[dict[str, Any]]:
        return _items(self._read_ndrs({"awb": awb}, patience_s, tries))

    def get_shipment(self, awb: str, *, spare: bool = False) -> dict[str, Any]:
        """`spare`: a read that can wait gives way when the key's minute is nearly used up."""
        return self._object(f"/v1/shipments/{_seg(awb)}", spare=spare)

    def shipment_now(self, awb: str) -> dict[str, Any]:
        return self._while_someone_waits(lambda: self.get_shipment(awb))

    def check_pincode(self, pincode: str) -> dict[str, Any]:
        return self._while_someone_waits(lambda: self._object(f"/v1/pincodes/{_seg(pincode)}"))

    def _while_someone_waits(self, read: Callable[[], dict[str, Any]]) -> dict[str, Any]:
        """A customer or an operator waits for this read, and about one read in six fails
        in the live sandbox: up to five quick tries before telling them, none after two seconds."""
        begun = time.monotonic()
        for attempt in range(5):
            try:
                return read()
            except (TmsUnavailable, TmsNotSent):
                if attempt == 4 or time.monotonic() - begun > 2:
                    raise
                self.clock.sleep(min(0.4, 0.2 * 2**attempt))
        raise AssertionError("unreachable")

    def _object(self, path: str, *, spare: bool = False) -> dict[str, Any]:
        try:
            body = self._send("GET", path, spare=spare).json()
        except ValueError:
            raise TmsUnavailable("Invalid TMS response") from None
        if not isinstance(body, dict):
            raise TmsUnavailable("Expected a TMS object")
        return body

    # -- writes ----------------------------------------------------------
    def move_to_test_tms(self, awb: str) -> bool:
        """The sandbox refuses the changes to a demo account's shipment: go on with it, as it
        stands, in Relay's own test TMS. False for everybody else, and when it cannot be read."""
        if self._test_tms is None or self._test_tms.holds(self._api_key, awb):
            return False
        try:
            shipment, ndrs = self.get_shipment(awb), self.find_ndrs_by_awb(awb)
        except TmsError:
            return False
        return shipment.get("awb") == awb and self._test_tms.take(self._api_key, shipment, ndrs)

    def reattempt(self, awb: str, payload: dict[str, Any], idempotency_key: str) -> WriteResult:
        return self._write(f"/v1/shipments/{_seg(awb)}/reattempt", payload, idempotency_key)

    def resolve(self, awb: str, kind: str, payload: dict, key: str) -> WriteResult:
        route = {"address": "address", "rto": "rto", "prepaid": "payment-mode"}[kind]
        return self._write(f"/v1/shipments/{_seg(awb)}/{route}", payload, key)

    def opt_out(self, awb: str, idempotency_key: str) -> WriteResult:
        return self._write(f"/v1/shipments/{_seg(awb)}/opt-out", {}, idempotency_key)


def shipment_timeline(body: dict[str, Any]) -> list[dict[str, Any]]:
    for key in ("timeline", "events", "history"):
        if isinstance(body.get(key), list):
            return body[key]
    return []
