"""Deterministic synthetic NDR events for demos and tests.

Every value is visibly fake ("Test Customer 0007", "House 12, Test Street 3",
phones 90000xxxxx). Nothing here is copied from the pilot pack. Only the
reason and language mix follows the pilot's aggregate shares.
"""

from __future__ import annotations

import random
from datetime import timedelta
from typing import Any

from relay.core.clock import IST, Clock
from relay.simulators.faketms.core import FakeTmsCore

# Aggregate shares from the 2,000 pilot NDRs (counts only, no rows).
REASON_WEIGHTS = {
    "CUSTOMER_NOT_REACHABLE": 757,
    "ADDRESS_ISSUE": 462,
    "FUTURE_DELIVERY_REQUESTED": 270,
    "CUSTOMER_REFUSED": 266,
    "COD_NOT_READY": 245,
}
LANGUAGE_WEIGHTS = {"hi": 675, "en": 452, "ta": 260, None: 613}

CITIES = [
    ("Gurugram", "122001"),
    ("New Delhi", "110001"),
    ("Lucknow", "226001"),
    ("Patna", "800001"),
    ("Chennai", "600001"),
    ("Coimbatore", "641001"),
    ("Bengaluru", "560001"),
    ("Mumbai", "400001"),
]
BRANDS = ["TestBrand Apparel", "TestBrand Home", "TestBrand Beauty"]
ITEMS = ["Test T-shirt", "Test Bedsheet", "Test Face Wash", "Test Kurta", "Test Water Bottle"]
REMARKS = {
    "CUSTOMER_NOT_REACHABLE": ["Customer phone switched off", "Call not answered", "Customer not reachable"],
    "ADDRESS_ISSUE": ["Address incomplete", "House number missing", "Wrong pincode on label"],
    "FUTURE_DELIVERY_REQUESTED": ["Customer asked for later delivery", "Customer out of town"],
    "CUSTOMER_REFUSED": ["Customer refused delivery", "Customer says not ordered"],
    "COD_NOT_READY": ["Customer did not have cash", "COD amount not ready"],
}


def _weighted(rng: random.Random, weights: dict) -> Any:
    keys = list(weights)
    return rng.choices(keys, weights=[weights[k] for k in keys], k=1)[0]


def generate_ndrs(
    count: int,
    *,
    clock: Clock,
    seed: int = 7,
    awb_prefix: str = "TST",
    ndr_prefix: str = "NDRT",
    start_index: int = 1,
) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    now_ist = clock.now().astimezone(IST)
    events = []
    for n in range(start_index, start_index + count):
        reason = _weighted(rng, REASON_WEIGHTS)
        city, pincode = rng.choice(CITIES)
        attempted_at = now_ist - timedelta(minutes=rng.randint(5, 180))
        events.append(
            {
                "ndr_id": f"{ndr_prefix}{n:06d}",
                "awb": f"{awb_prefix}{n:08d}",
                "brand": rng.choice(BRANDS),
                "reason_code": reason,
                "courier_remark": rng.choice(REMARKS[reason]),
                "attempt_no": rng.choice((1, 2)),
                "attempted_at": attempted_at.isoformat(timespec="seconds"),
                "payment_mode": "COD",
                "cod_amount": rng.choice((299, 499, 799, 1199, 1499)),
                "customer": {
                    "name": f"Test Customer {n:04d}",
                    "phone": f"90000{n % 100000:05d}",
                    "preferred_language": _weighted(rng, LANGUAGE_WEIGHTS),
                },
                "address": {
                    "line1": f"House {rng.randint(1, 99)}, Test Street {rng.randint(1, 9)}",
                    "city": city,
                    "pincode": pincode,
                },
                "items": [{"name": rng.choice(ITEMS), "qty": 1}],
            }
        )
    return events


def seed_tenant(
    core: FakeTmsCore,
    api_key: str,
    count: int,
    *,
    clock: Clock,
    seed: int = 7,
    awb_prefix: str = "TST",
    ndr_prefix: str = "NDRT",
) -> list[dict[str, Any]]:
    events = generate_ndrs(count, clock=clock, seed=seed, awb_prefix=awb_prefix, ndr_prefix=ndr_prefix)
    for event in events:
        core.seed_ndr(api_key, event)
    return events
