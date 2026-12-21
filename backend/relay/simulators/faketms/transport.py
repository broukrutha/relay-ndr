"""httpx transports that put the fake TMS behind real HTTP semantics,
plus a fault injector that models the failures seen in production."""

from __future__ import annotations

import enum
import json
from dataclasses import dataclass
from urllib.parse import parse_qsl

import httpx

from relay.simulators.faketms.core import FakeTmsCore


def fake_tms_transport(core: FakeTmsCore) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        body = None
        if request.content:
            try:
                body = json.loads(request.content)
            except ValueError:
                return httpx.Response(400, json={"error": "invalid_json"})
        headers = {k.lower(): v for k, v in request.headers.items()}
        query = dict(parse_qsl(request.url.query.decode() if isinstance(request.url.query, bytes) else request.url.query))
        status, extra, payload = core.handle(request.method, request.url.path, query, headers, body)
        return httpx.Response(status, json=payload, headers=extra)

    return httpx.MockTransport(handler)


class Fault(enum.Enum):
    NOT_SENT = "not_sent"  # connection refused; TMS never sees the request
    ERROR_500_BEFORE = "error_500_before"  # TMS fails before applying
    COMMIT_THEN_TIMEOUT = "commit_then_timeout"  # TMS applies, response lost
    COMMIT_THEN_500 = "commit_then_500"  # TMS applies, then gateway returns 500
    RATE_LIMIT = "rate_limit"  # 429 with Retry-After, not applied
    COMMIT_THEN_CRASH = "commit_then_crash"  # TMS applies, our process dies before saving


class SimulatedCrash(BaseException):
    """Raised to emulate the worker process dying. BaseException so that
    application error handling cannot accidentally swallow it."""


@dataclass
class FaultRule:
    method: str
    path_suffix: str
    fault: Fault
    times: int = 1
    retry_after: int = 3


class FaultyTransport(httpx.BaseTransport):
    def __init__(self, inner: httpx.BaseTransport, rules: list[FaultRule] | None = None):
        self.inner = inner
        self.rules = list(rules or [])
        self.injected: list[Fault] = []

    def add(self, rule: FaultRule) -> None:
        self.rules.append(rule)

    def _match(self, request: httpx.Request) -> FaultRule | None:
        for rule in self.rules:
            if rule.times > 0 and request.method == rule.method and request.url.path.endswith(rule.path_suffix):
                rule.times -= 1
                return rule
        return None

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        rule = self._match(request)
        if rule is None:
            return self.inner.handle_request(request)
        self.injected.append(rule.fault)
        if rule.fault is Fault.NOT_SENT:
            raise httpx.ConnectError("simulated connection refused", request=request)
        if rule.fault is Fault.ERROR_500_BEFORE:
            return httpx.Response(500, json={"error": "internal"}, request=request)
        if rule.fault is Fault.RATE_LIMIT:
            return httpx.Response(
                429, json={"error": "rate_limited"}, headers={"Retry-After": str(rule.retry_after)}, request=request
            )
        response = self.inner.handle_request(request)  # the TMS commits the write here
        response.read()
        if rule.fault is Fault.COMMIT_THEN_TIMEOUT:
            raise httpx.ReadTimeout("simulated lost response", request=request)
        if rule.fault is Fault.COMMIT_THEN_500:
            return httpx.Response(500, json={"error": "gateway"}, request=request)
        if rule.fault is Fault.COMMIT_THEN_CRASH:
            raise SimulatedCrash("worker died after the TMS committed")
        return response
