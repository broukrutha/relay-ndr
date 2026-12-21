"""Lost-response drill against a REAL TMS (the sandbox), not a mock.

The drill sends RELAY's first re-attempt write to the TMS for real, lets the
TMS apply it, then throws the response away (a read timeout) before RELAY
sees it. RELAY must treat the outcome as unknown, reconcile against the live
shipment timeline, and finish with exactly one booking, without telling the
customer anything it cannot prove.

It runs the RELAY app in-process (same engine as the evaluator routes),
creates a fresh sandbox tenant and its own synthetic NDR with
POST /v1/sandbox/ndr. No seeded AWB is used. Prints statuses and counts
only: no keys, no request bodies, no customer data.

Usage (needs DATABASE_URL and RELAY_SECRET_KEY, as for the API):
  python tools/live_lost_response_drill.py --tms https://<sandbox-host>

Only run against the sandbox you are authorised to use.
"""

from __future__ import annotations

import argparse
import os
import ssl
import sys
from dataclasses import replace
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httpx

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import select  # noqa: E402

from relay.api.app import create_app  # noqa: E402
from relay.core.config import load_settings  # noqa: E402
from relay.db.models import Action, Event  # noqa: E402
from relay.db.session import make_session_factory  # noqa: E402


class DropFirstWriteResponse(httpx.BaseTransport):
    """Forwards every request to the real TMS. For the first re-attempt POST,
    the request is delivered and applied, then the response is discarded."""

    def __init__(self, inner: httpx.BaseTransport):
        self.inner = inner
        self.dropped = 0

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        response = self.inner.handle_request(request)
        if request.method == "POST" and request.url.path.endswith("/reattempt") and self.dropped == 0:
            response.read()
            response.close()
            self.dropped += 1
            raise httpx.ReadTimeout("drill: response lost after the TMS applied the write", request=request)
        return response


def real_transport() -> httpx.HTTPTransport:
    """A plain transport that still honours the environment's proxy and CA."""
    ctx = ssl.create_default_context(cafile=os.environ.get("SSL_CERT_FILE") or None)
    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    return httpx.HTTPTransport(verify=ctx, proxy=proxy)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tms", required=True)
    ap.add_argument("--tenant-name", default="relay-dev-drill")
    args = ap.parse_args()

    settings = replace(load_settings(), tms_base_url=args.tms.rstrip("/"), enable_eval_endpoints=True)
    tms = httpx.Client(base_url=settings.tms_base_url, timeout=30, transport=real_transport())
    r = tms.post("/v1/sandbox/tenants", json={"name": args.tenant_name})
    r.raise_for_status()
    key = r.json()["api_key"]
    auth = {"Authorization": f"Bearer {key}"}
    r = tms.post("/v1/sandbox/ndr", headers=auth,
                 json={"reason_code": "CUSTOMER_NOT_REACHABLE", "language": "en", "customer_name": "Drill Test"})
    r.raise_for_status()
    awb = r.json()["awb"]
    print(f"fresh sandbox tenant and synthetic NDR (AWB …{awb[-4:]})")

    sf = make_session_factory(settings.database_url)
    dropper = DropFirstWriteResponse(real_transport())
    client = TestClient(create_app(settings, session_factory=sf, tms_transport=dropper))
    r = client.post("/api/eval/conversations", json={"awb": awb, "tms_api_key": key})
    r.raise_for_status()
    conv = r.json()["conversation_id"]
    # Use a weekday to avoid both Sunday and ambiguous post-midnight requests.
    today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    target = today + timedelta(days=2 if today.weekday() == 5 else 1)
    weekday = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday")[target.weekday()]
    for text in (f"{weekday} evening", "yes"):
        r = client.post(f"/api/eval/conversations/{conv}/messages", json={"text": text})
        r.raise_for_status()
        print(f"customer: {text!r} -> {len(r.json()['messages'])} bot message(s)")
    final_reply = r.json()["messages"][-1]["text"] if r.json()["messages"] else ""

    with sf() as session:
        action = session.scalars(
            select(Action).join(Event, Event.action_id == Action.id)
            .where(Event.conversation_id == conv, Action.kind == "reattempt")
        ).first()
        transitions = [e.kind for e in session.scalars(
            select(Event).where(Event.action_id == action.id).order_by(Event.id)
        )] if action else []
        status = action.status if action else None
        source = (action.evidence or {}).get("source") if action else None
        matched_by = ((action.evidence or {}).get("entry") or {}).get("matched_by") if action else None
        attempts = action.attempt_count if action else None

    shipment = tms.get(f"/v1/shipments/{awb}", headers=auth).json()
    entries = [e for e in shipment.get("timeline", []) if e.get("event") == "REATTEMPT_SCHEDULED"]
    print(f"responses dropped after TMS commit: {dropper.dropped}")
    print(f"action: status={status} attempts={attempts} evidence={source} matched_by={matched_by}")
    print(f"action events: {' -> '.join(transitions)}")
    print(f"live TMS REATTEMPT_SCHEDULED entries: {len(entries)}; next_attempt={shipment.get('next_attempt')}")
    print(f"customer told booked: {'book' in final_reply.lower()}")

    ok = dropper.dropped == 1 and len(entries) == 1 and status == "verified"
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
