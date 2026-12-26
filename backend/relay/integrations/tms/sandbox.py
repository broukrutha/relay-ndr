"""The TMS's self-service test routes: a tenant of our own, and shipments made
to order. Used by practice desks and by the desk's test shipments, never for
real customers. The sandbox fails some requests on purpose, so creation is
retried: a shipment made twice has no effect on anyone.
"""

from __future__ import annotations

import time
from typing import Any

import httpx

ATTEMPTS = 5


class SandboxError(Exception):
    """The sandbox did not answer usefully. The text never quotes its reply."""


class SandboxKeyRefused(SandboxError):
    """The sandbox no longer knows this tenant."""


class Sandbox:
    def __init__(self, base_url: str, *, transport: httpx.BaseTransport | None = None, timeout: float = 8.0, attempts: int = ATTEMPTS):
        self._attempts = attempts
        self._http = httpx.Client(base_url=base_url.rstrip("/"), timeout=timeout, transport=transport)

    def __enter__(self) -> Sandbox:
        return self

    def __exit__(self, *_: object) -> None:
        self._http.close()

    def _post(self, path: str, body: dict[str, Any], key: str | None = None) -> dict[str, Any]:
        headers = {"Authorization": f"Bearer {key}"} if key else None
        problem = "no answer"
        for attempt in range(self._attempts):
            if attempt:
                time.sleep(0.15 * 2 ** (attempt - 1))
            try:
                response = self._http.post(path, json=body, headers=headers)
            except httpx.TransportError as exc:
                problem = type(exc).__name__
                continue
            if response.status_code in (401, 403):
                raise SandboxKeyRefused("HTTP 401")
            if response.status_code == 429 or response.status_code >= 500:
                problem = f"HTTP {response.status_code}"
                continue
            try:
                answer = response.json()
            except ValueError:
                problem = "not JSON"
                continue
            if response.status_code >= 400 or not isinstance(answer, dict):
                raise SandboxError(f"HTTP {response.status_code}")
            return answer
        raise SandboxError(problem)

    def tenant(self, name: str) -> str:
        """A new tenant; returns its API key."""
        key = self._post("/v1/sandbox/tenants", {"name": name}).get("api_key")
        if not isinstance(key, str) or not key:
            raise SandboxError("no key in the answer")
        return key

    def shipment(self, key: str, reason: str, language: str) -> dict[str, Any]:
        """A synthetic shipment with one failed delivery, in the shape of the NDR feed."""
        item = self._post("/v1/sandbox/ndr", {"reason_code": reason, "language": language}, key)
        if not item.get("awb") or not item.get("ndr_id"):
            raise SandboxError("no shipment in the answer")
        return item
