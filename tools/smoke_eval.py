"""Black-box smoke test of the evaluator routes, from outside the app.

It creates a FRESH sandbox tenant on the TMS (fake or real sandbox),
picks an open CUSTOMER_NOT_REACHABLE NDR, runs a short Hinglish
conversation through RELAY's public /api/eval routes, then reads the TMS
shipment timeline directly to confirm exactly one re-attempt was booked.

Usage:
  python tools/smoke_eval.py --relay http://127.0.0.1:8000 --tms http://127.0.0.1:8100

Only run against the real sandbox with permission. Prints no customer data.
"""

from __future__ import annotations

import argparse
import sys

import httpx


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--relay", required=True)
    ap.add_argument("--tms", required=True)
    ap.add_argument("--tenant-name", default="relay-smoke")
    args = ap.parse_args()

    tms = httpx.Client(base_url=args.tms.rstrip("/"), timeout=30)
    relay = httpx.Client(base_url=args.relay.rstrip("/"), timeout=60)

    key = tms.post("/v1/sandbox/tenants", json={"name": args.tenant_name}).json()["api_key"]
    auth = {"Authorization": f"Bearer {key}"}
    page, target = 1, None
    while page and target is None:
        body = tms.get("/v1/ndr", params={"status": "open", "page": page, "per_page": 50}, headers=auth).json()
        items = body.get("items") or body.get("data") or []
        target = next((n for n in items if n.get("reason_code") == "CUSTOMER_NOT_REACHABLE"), None)
        page = body.get("next_page")
    if target is None:
        print("FAIL: no open CUSTOMER_NOT_REACHABLE NDR in the fresh tenant")
        return 1
    awb = target["awb"]
    print(f"tenant created; using AWB …{awb[-4:]}")

    r = relay.post("/api/eval/conversations", json={"awb": awb, "tms_api_key": key})
    r.raise_for_status()
    conv = r.json()["conversation_id"]
    print("BOT:", r.json()["messages"][0]["text"])
    for text in ("kal subah", "haan"):
        r = relay.post(f"/api/eval/conversations/{conv}/messages", json={"text": text})
        r.raise_for_status()
        print("CUSTOMER:", text)
        for m in r.json()["messages"]:
            print("BOT:", m["text"])

    shipment = tms.get(f"/v1/shipments/{awb}", headers=auth).json()
    events = [e for e in shipment.get("timeline", []) if "REATTEMPT" in str(e.get("event", "")).upper()]
    print(f"TMS timeline re-attempt entries: {len(events)}")
    if len(events) != 1:
        print("FAIL: expected exactly one re-attempt")
        return 1
    print("PASS: exactly one re-attempt booked and visible in the TMS timeline")
    return 0


if __name__ == "__main__":
    sys.exit(main())
