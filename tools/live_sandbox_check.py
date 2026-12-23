"""Live check of every write path against the REAL TMS sandbox, not a mock.

Each scenario creates its own sandbox tenant and its own synthetic NDR with
POST /v1/sandbox/ndr: no seeded AWB is used. RELAY runs in-process (the same
engine and evaluator routes the grader calls) on a disposable database.

Scenarios: re-delivery booked once (a second "yes" sends nothing), a lost
response reconciled from the live timeline, address correction, an invalid
PIN refused before any write, switch to prepaid, return to origin, STOP, and
two shipments changed elsewhere between the proposal and the "yes" (returned;
opted out), where RELAY must not write. Then the same four changes made by an
operator on the desk, for a customer who asked for a person.

Prints statuses and counts only: no keys, no request or response bodies, no
customer data. Each tenant stays far below 30 requests a minute.

Usage (DATABASE_URL must point at a disposable database; RELAY_SECRET_KEY set):
  python tools/live_sandbox_check.py --tms https://<sandbox-host>

Only run against the sandbox you are authorised to use.
"""

from __future__ import annotations

import argparse
import os
import secrets
import ssl
import sys
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httpx

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import select  # noqa: E402

from relay.api.app import create_app  # noqa: E402
from relay.core.config import load_settings  # noqa: E402
from relay.db.models import Action, Conversation, Message  # noqa: E402
from relay.db.session import make_session_factory  # noqa: E402
from relay.integrations.tms.client import TmsClient  # noqa: E402

WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday")


def real_transport() -> httpx.HTTPTransport:
    """A plain transport that still honours the environment's proxy and CA."""
    ctx = ssl.create_default_context(cafile=os.environ.get("SSL_CERT_FILE") or None)
    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    return httpx.HTTPTransport(verify=ctx, proxy=proxy)


class Recorder(httpx.BaseTransport):
    """Forwards every request to the real TMS and keeps (method, route, status).
    With drop=<route>, the first POST to that route is delivered and applied,
    then its response is thrown away (a read timeout)."""

    def __init__(self, inner: httpx.BaseTransport, drop: str | None = None):
        self.inner, self.drop, self.dropped, self.log = inner, drop, 0, []

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        response = self.inner.handle_request(request)
        route = request.url.path.rsplit("/", 1)[-1] if request.method == "POST" else "read"
        self.log.append((request.method, route, response.status_code))
        if self.drop and request.method == "POST" and route == self.drop and not self.dropped:
            response.read()
            response.close()
            self.dropped += 1
            raise httpx.ReadTimeout("check: response lost after the TMS applied the write", request=request)
        return response

    def posts(self, route: str) -> list[int]:
        return [status for method, r, status in self.log if method == "POST" and r == route]


@dataclass
class Result:
    name: str
    checks: list[tuple[str, bool]] = field(default_factory=list)
    facts: list[str] = field(default_factory=list)

    def check(self, label: str, ok: bool) -> None:
        self.checks.append((label, bool(ok)))

    @property
    def ok(self) -> bool:
        return bool(self.checks) and all(ok for _, ok in self.checks)


class Sandbox:
    def __init__(self, base_url: str, settings, sf):
        self.base_url, self.settings, self.sf = base_url, settings, sf
        self.tms = httpx.Client(base_url=base_url, timeout=30, transport=real_transport())
        self.read_retries = 0

    def tenant(self, name: str) -> str:
        r = self.tms.post("/v1/sandbox/tenants", json={"name": name})
        r.raise_for_status()
        return r.json()["api_key"]

    def ndr(self, key: str, reason: str, language: str = "en") -> str:
        r = self.tms.post("/v1/sandbox/ndr", headers={"Authorization": f"Bearer {key}"},
                          json={"reason_code": reason, "language": language, "customer_name": "Check Test"})
        r.raise_for_status()
        return r.json()["awb"]

    def shipment(self, key: str, awb: str) -> dict:
        """This tool's own read of the result. The sandbox injects random 500s
        on reads; one here says nothing about Relay, so it is read again and
        the retry is counted in the summary."""
        for attempt in range(4):
            r = self.tms.get(f"/v1/shipments/{awb}", headers={"Authorization": f"Bearer {key}"})
            if r.status_code < 500 or attempt == 3:
                break
            self.read_retries += 1
            time.sleep(0.5 * 2**attempt)
        r.raise_for_status()
        return r.json()

    def out_of_band(self, key: str) -> TmsClient:
        """A second client, standing in for another system changing the shipment."""
        return TmsClient(self.base_url, key, transport=real_transport(), timeout=30)

    def app(self, recorder: Recorder) -> TestClient:
        return TestClient(create_app(self.settings, session_factory=self.sf, tms_transport=recorder))


def target_day() -> str:
    """A weekday within the booking window: never Sunday, never just after midnight."""
    today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    target = today + timedelta(days=2 if today.weekday() == 5 else 1)
    return WEEKDAYS[target.weekday()]


def converse(client: TestClient, awb: str, key: str, turns: list[str]) -> tuple[str, list[list[str]]]:
    r = client.post("/api/eval/conversations", json={"awb": awb, "tms_api_key": key})
    r.raise_for_status()
    cid = r.json()["conversation_id"]
    return cid, [say(client, cid, text) for text in turns]


def say(client: TestClient, cid: str, text: str) -> list[str]:
    r = client.post(f"/api/eval/conversations/{cid}/messages", json={"text": text})
    r.raise_for_status()
    return [m["text"] for m in r.json()["messages"]]


def actions(sf, cid: str) -> list[Action]:
    with sf() as db:
        return list(db.scalars(select(Action).where(Action.conversation_id == cid).order_by(Action.created_at)))


def conversation(sf, cid: str) -> Conversation:
    with sf() as db:
        return db.get(Conversation, cid)


def bot_templates(sf, cid: str) -> list[str]:
    with sf() as db:
        return list(db.scalars(select(Message.template).where(
            Message.conversation_id == cid, Message.actor == "bot").order_by(Message.id)))


def timeline(shipment: dict, event: str) -> list[dict]:
    return [e for e in shipment.get("timeline") or [] if e.get("event") == event]


def describe(action: Action | None) -> str:
    if action is None:
        return "no action"
    source = (action.evidence or {}).get("source")
    return f"{action.kind}: {action.status}, attempts={action.attempt_count}, evidence={source}"


# ---------------------------------------------------------------------- scenarios

def booked_once(box: Sandbox) -> Result:
    res, rec = Result("re-delivery booked once; a second yes sends nothing"), Recorder(real_transport())
    key = box.tenant("relay-check-reattempt")
    awb = box.ndr(key, "CUSTOMER_NOT_REACHABLE")
    with box.app(rec) as client:
        cid, _ = converse(client, awb, key, [f"{target_day()} evening", "yes", "yes"])
    [action] = actions(box.sf, cid) or [None]
    live = box.shipment(key, awb)
    res.check("one re-attempt POST, accepted", rec.posts("reattempt") and all(200 <= s < 300 for s in rec.posts("reattempt"))
              and len(rec.posts("reattempt")) == 1)
    res.check("action verified", action is not None and action.status == "verified")
    res.check("exactly one REATTEMPT_SCHEDULED in the live timeline", len(timeline(live, "REATTEMPT_SCHEDULED")) == 1)
    res.check("customer told 'booked' once", bot_templates(box.sf, cid).count("booked") == 1)
    res.facts += [describe(action), f"live status={live.get('status')}"]
    return res


def lost_response(box: Sandbox) -> Result:
    res, rec = Result("lost response: applied by the TMS, reply dropped, reconciled"), Recorder(real_transport(), drop="reattempt")
    key = box.tenant("relay-check-lost")
    awb = box.ndr(key, "CUSTOMER_NOT_REACHABLE")
    with box.app(rec) as client:
        cid, _ = converse(client, awb, key, [f"{target_day()} morning", "yes"])
    [action] = actions(box.sf, cid) or [None]
    live = box.shipment(key, awb)
    res.check("the response was dropped after the TMS applied it", rec.dropped == 1)
    res.check("not sent a second time", len(rec.posts("reattempt")) == 1)
    res.check("verified from the live timeline", action is not None and action.status == "verified"
              and (action.evidence or {}).get("source") == "timeline_reconcile")
    res.check("exactly one REATTEMPT_SCHEDULED in the live timeline", len(timeline(live, "REATTEMPT_SCHEDULED")) == 1)
    res.facts.append(describe(action))
    return res


def address(box: Sandbox) -> Result:
    res, rec = Result("address correction"), Recorder(real_transport())
    key = box.tenant("relay-check-address")
    awb = box.ndr(key, "ADDRESS_ISSUE")
    with box.out_of_band(key) as tms:
        pin = next((p for p in ("500081", "560034", "110001", "400001") if tms.check_pincode(p).get("serviceable")), None)
    res.check("a serviceable synthetic PIN was found", pin is not None)
    if pin is None:
        return res
    with box.app(rec) as client:
        cid, _ = converse(client, awb, key, [f"Flat 12B, Test Lane 4, near Green Park Metro, {pin}", "yes"])
    [action] = actions(box.sf, cid) or [None]
    live = box.shipment(key, awb)
    res.check("one address POST, accepted", len(rec.posts("address")) == 1 and 200 <= rec.posts("address")[0] < 300)
    res.check("action applied", action is not None and action.status in ("verified", "acknowledged"))
    res.check("ADDRESS_UPDATED in the live timeline", len(timeline(live, "ADDRESS_UPDATED")) == 1)
    res.facts += [describe(action), f"replies: {' -> '.join(bot_templates(box.sf, cid))}",
                  f"pincode reads: {[st for m, r, st in rec.log if m == 'GET']}"]
    return res


def invalid_pin(box: Sandbox) -> Result:
    res, rec = Result("invalid PIN refused before any write"), Recorder(real_transport())
    key = box.tenant("relay-check-pin")
    awb = box.ndr(key, "ADDRESS_ISSUE")
    with box.app(rec) as client:
        cid, _ = converse(client, awb, key, ["Flat 12B, Test Lane 4, near Green Park Metro, 999999"])
    res.check("no address POST", rec.posts("address") == [])
    res.check("customer asked for the PIN again", bot_templates(box.sf, cid)[-1:] == ["pin"])
    res.facts.append(f"last template={bot_templates(box.sf, cid)[-1:]}")
    return res


def prepaid(box: Sandbox) -> Result:
    res, rec = Result("switch to prepaid"), Recorder(real_transport())
    key = box.tenant("relay-check-prepaid")
    awb = box.ndr(key, "COD_NOT_READY")
    with box.app(rec) as client:
        cid, _ = converse(client, awb, key, ["cash nahi hai, online pay kar dunga, link bhej do", "yes"])
    [action] = actions(box.sf, cid) or [None]
    live = box.shipment(key, awb)
    res.check("one payment-mode POST, accepted", len(rec.posts("payment-mode")) == 1
              and 200 <= rec.posts("payment-mode")[0] < 300)
    res.check("action applied", action is not None and action.status in ("verified", "acknowledged"))
    # Live shape: payment_mode becomes PREPAID_PENDING; status stays NDR.
    res.check("live payment_mode PREPAID_PENDING with a payment link", live.get("payment_mode") == "PREPAID_PENDING"
              and bool(live.get("payment_link")))
    res.check("PAYMENT_LINK_SENT in the live timeline", len(timeline(live, "PAYMENT_LINK_SENT")) == 1)
    res.facts += [describe(action), f"live status={live.get('status')} payment_mode={live.get('payment_mode')}"]
    return res


def rto(box: Sandbox) -> Result:
    res, rec = Result("return to origin"), Recorder(real_transport())
    key = box.tenant("relay-check-rto")
    awb = box.ndr(key, "CUSTOMER_REFUSED")
    with box.app(rec) as client:
        cid, _ = converse(client, awb, key, ["I don't want it, please return it", "yes"])
    [action] = actions(box.sf, cid) or [None]
    live = box.shipment(key, awb)
    res.check("one RTO POST, accepted", len(rec.posts("rto")) == 1 and 200 <= rec.posts("rto")[0] < 300)
    res.check("action applied", action is not None and action.status in ("verified", "acknowledged"))
    res.check("live status RTO_CONFIRMED", live.get("status") == "RTO_CONFIRMED")
    res.facts += [describe(action), f"live status={live.get('status')}"]
    return res


def stop(box: Sandbox) -> Result:
    res, rec = Result("STOP: opt-out recorded at the TMS, then silence"), Recorder(real_transport())
    key = box.tenant("relay-check-stop")
    awb = box.ndr(key, "CUSTOMER_NOT_REACHABLE")
    with box.app(rec) as client:
        cid, replies = converse(client, awb, key, ["STOP", "hello?"])
    live = box.shipment(key, awb)
    res.check("one opt-out POST, accepted", len(rec.posts("opt-out")) == 1 and 200 <= rec.posts("opt-out")[0] < 300)
    res.check("no reply after STOP", replies[1] == [])
    res.check("conversation opted out", conversation(box.sf, cid).opted_out)
    res.check("live shipment opted out", live.get("opted_out") is True)
    res.facts.append(f"live opted_out={live.get('opted_out')}")
    return res


def changed_elsewhere(name: str, change: Callable[[TmsClient, str], object], expect: str) -> Callable[[Sandbox], Result]:
    def scenario(box: Sandbox) -> Result:
        res, rec = Result(f"{name} between the proposal and the yes: no write"), Recorder(real_transport())
        key = box.tenant("relay-check-stale")
        awb = box.ndr(key, "CUSTOMER_NOT_REACHABLE")
        with box.app(rec) as client:
            cid, _ = converse(client, awb, key, [f"{target_day()} evening"])
            with box.out_of_band(key) as tms:
                change(tms, awb)
            say(client, cid, "yes")
        [action] = actions(box.sf, cid) or [None]
        live = box.shipment(key, awb)
        conv = conversation(box.sf, cid)
        res.check("no re-attempt POST", rec.posts("reattempt") == [])
        res.check("no REATTEMPT_SCHEDULED in the live timeline", timeline(live, "REATTEMPT_SCHEDULED") == [])
        res.check("write stopped with the shipment's new state", action is not None and action.status == "failed"
                  and (action.last_error or "").startswith("shipment changed: "))
        res.check(f"conversation {expect}", (conv.state == expect) or (expect == "opted_out" and conv.opted_out))
        res.check("customer not told 'booked'", "booked" not in bot_templates(box.sf, cid))
        res.facts += [describe(action), f"reason={(action.last_error or '')[:60] if action else None}",
                      f"live status={live.get('status')}"]
        return res
    scenario.__name__ = expect if expect == "opted_out" else "returned"
    return scenario


returned = changed_elsewhere(
    "returned elsewhere",
    lambda tms, awb: tms.resolve(awb, "rto", {"reason": "Returned by another system"}, str(uuid.uuid4())),
    "escalated",
)
opted_out = changed_elsewhere("opted out elsewhere", lambda tms, awb: tms.opt_out(awb, str(uuid.uuid4())), "opted_out")


def by_operator(action: str, reason: str, route: str, event: str | None, applied: Callable[[dict], bool], fields=dict):
    """The customer asks for a person; an operator makes the change on the desk."""
    def scenario(box: Sandbox) -> Result:
        res, rec = Result(f"operator on the desk: {action}"), Recorder(real_transport())
        key = box.tenant("relay-check-desk")
        awb = box.ndr(key, reason)
        with box.app(rec) as client:
            cid, _ = converse(client, awb, key, ["I want to talk to a person"])
            waiting = conversation(box.sf, cid).state == "escalated"
            url, headers = f"/api/ops/conversations/{cid}/resolve", {"Authorization": f"Bearer {box.settings.ops_token}"}
            body = {"action": action, "customer_agreed": True, **fields()}
            sent = [client.post(url, headers=headers, json=body).status_code for _ in range(2)]
        [write] = actions(box.sf, cid) or [None]
        live = box.shipment(key, awb)
        res.check("the case waited for a person", waiting)
        res.check("accepted once; a second press is refused", sent == [200, 409])
        res.check("one POST, accepted", len(rec.posts(route)) == 1 and 200 <= rec.posts(route)[0] < 300)
        res.check("write applied", write is not None and write.status in ("verified", "acknowledged"))
        res.check("live shipment shows it", applied(live) and (event is None or len(timeline(live, event)) == 1))
        res.check("case resolved", conversation(box.sf, cid).state == "resolved")
        res.facts += [describe(write), f"live status={live.get('status')}"]
        return res
    scenario.__name__ = "desk_" + action
    return scenario


def booking_fields() -> dict:
    today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    return {"date": (today + timedelta(days=2 if today.weekday() == 5 else 1)).isoformat(), "slot": "evening"}


def address_fields() -> dict:
    return {"address": {"line1": "Flat 12B, Test Lane 4", "landmark": "near Green Park Metro",
                        "city": "Hyderabad", "pincode": "500081"}}


DESK = (
    by_operator("reattempt", "CUSTOMER_NOT_REACHABLE", "reattempt", "REATTEMPT_SCHEDULED", lambda live: True, booking_fields),
    by_operator("address", "ADDRESS_ISSUE", "address", "ADDRESS_UPDATED", lambda live: True, address_fields),
    by_operator("prepaid", "COD_NOT_READY", "payment-mode", "PAYMENT_LINK_SENT",
                lambda live: live.get("payment_mode") == "PREPAID_PENDING"),
    by_operator("rto", "CUSTOMER_REFUSED", "rto", None, lambda live: live.get("status") == "RTO_CONFIRMED"),
)
SCENARIOS = (booked_once, lost_response, address, invalid_pin, prepaid, rto, stop, returned, opted_out, *DESK)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tms", required=True)
    ap.add_argument("--pause", type=float, default=3.0, help="seconds between scenarios")
    ap.add_argument("--only", nargs="*", help="scenario function names to run")
    args = ap.parse_args()
    settings = replace(load_settings(), tms_base_url=args.tms.rstrip("/"), enable_eval_endpoints=True,
                       ops_token=secrets.token_urlsafe(32))
    box = Sandbox(settings.tms_base_url, settings, make_session_factory(settings.database_url))
    results = []
    unknown = set(args.only or ()) - {s.__name__ for s in SCENARIOS}
    if unknown:
        ap.error("no such scenario: " + ", ".join(sorted(unknown)))
    chosen = [s for s in SCENARIOS if not args.only or s.__name__ in args.only]
    for scenario in chosen:
        try:
            results.append(scenario(box))
        except httpx.HTTPStatusError as exc:  # route, status and error code only
            code = None
            try:
                code = (exc.response.json().get("error") or {}).get("code")
            except ValueError:
                pass
            failed = Result(scenario.__name__)
            failed.check(f"setup call {exc.request.method} …/{exc.request.url.path.rsplit('/', 1)[-1][:12]}"
                         f" answered {exc.response.status_code} {code or ''}".rstrip(), False)
            results.append(failed)
        except Exception as exc:  # report and continue; never print bodies
            failed = Result(scenario.__name__)
            failed.check(f"ran without error ({type(exc).__name__})", False)
            results.append(failed)
        time.sleep(args.pause)
    for res in results:
        print(f"{'PASS' if res.ok else 'FAIL'}  {res.name}")
        for label, ok in res.checks:
            print(f"      {'ok ' if ok else 'NO '} {label}")
        for fact in res.facts:
            print(f"      ·  {fact}")
    passed = sum(r.ok for r in results)
    print(f"{passed}/{len(results)} scenarios passed against {settings.tms_base_url.split('//')[-1]}"
          f" (this tool re-read a shipment {box.read_retries} time(s) after a sandbox 5xx)")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
