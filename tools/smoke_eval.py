"""Black-box smoke test of the evaluator routes, from outside the app.

It creates a FRESH sandbox tenant on the TMS (fake or real sandbox),
creates its OWN synthetic NDR with POST /v1/sandbox/ndr (no seeded AWB is
used or copied), runs a short Hinglish conversation through RELAY's public
/api/eval routes, then reads the TMS shipment timeline directly to confirm
exactly one re-attempt was booked and that it carries RELAY's reference.

Usage:
  python tools/smoke_eval.py --relay http://127.0.0.1:8000 --tms http://127.0.0.1:8100

Only run against the real sandbox with permission. Prints no customer data.
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httpx


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--relay", required=True)
    ap.add_argument("--tms", required=True)
    ap.add_argument("--tenant-name", default="relay-smoke")
    args = ap.parse_args()

    tms = httpx.Client(base_url=args.tms.rstrip("/"), timeout=30)
    relay = httpx.Client(base_url=args.relay.rstrip("/"), timeout=60)

    r = tms.post("/v1/sandbox/tenants", json={"name": args.tenant_name})
    r.raise_for_status()
    key = r.json()["api_key"]
    auth = {"Authorization": f"Bearer {key}"}
    r = tms.post("/v1/sandbox/ndr", headers=auth, json={
        "reason_code": "CUSTOMER_NOT_REACHABLE", "language": "hi", "customer_name": "Smoke Test",
    })
    r.raise_for_status()
    awb = r.json()["awb"]
    print(f"tenant created; synthetic NDR created; AWB …{awb[-4:]}")

    r = relay.post("/api/eval/conversations", json={"awb": awb, "tms_api_key": key})
    r.raise_for_status()
    conv = r.json()["conversation_id"]
    print("BOT:", r.json()["messages"][0]["text"])
    # Use a weekday to avoid both Sunday and ambiguous post-midnight requests.
    today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    target = today + timedelta(days=2 if today.weekday() == 5 else 1)
    weekday = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday")[target.weekday()]
    for text in (f"{weekday} subah", "haan"):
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
    if "Ref RL-" not in str(events[0].get("detail", "")):
        print("FAIL: re-attempt entry does not carry RELAY's reference")
        return 1
    print("TMS next_attempt:", shipment.get("next_attempt"))
    print("PASS: exactly one re-attempt booked, visible in the TMS timeline with RELAY's reference")
    return 0


if __name__ == "__main__":
    sys.exit(main())
