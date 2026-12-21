"""Aggregate-only profile of the private pilot pack.

Usage: python3 -I tools/profile_pilot.py private/pilot

Prints counts, shares, quantiles and key names only. It never prints names,
phones, addresses, courier remarks, AWBs, NDR ids or customer turn text.
"""

from __future__ import annotations

import json
import re
import statistics
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

IST = timezone(timedelta(hours=5, minutes=30))
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def load(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def share(counter: Counter, total: int) -> str:
    return ", ".join(f"{k}={v} ({v / total:.1%})" for k, v in counter.most_common())


def quantiles(values: list[float]) -> str:
    if not values:
        return "n/a"
    values = sorted(values)
    q = statistics.quantiles(values, n=20) if len(values) > 1 else [values[0]] * 19
    return f"min={values[0]:.0f} p25={q[4]:.0f} p50={q[9]:.0f} p75={q[14]:.0f} p95={q[18]:.0f} max={values[-1]:.0f}"


def keys(obj, prefix=""):
    out = set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            out.add(prefix + k)
            out |= keys(v, prefix + k + ".")
    return out


def profile_ndrs(rows: list[dict]) -> None:
    n = len(rows)
    print(f"== ndr_events: {n} rows")
    print("keys:", sorted(set().union(*(keys(r) for r in rows))))
    print("reason_code:", share(Counter(r.get("reason_code") for r in rows), n))
    print("attempt_no:", share(Counter(r.get("attempt_no") for r in rows), n))
    langs = Counter((r.get("customer") or {}).get("preferred_language") or "<null>" for r in rows)
    print("preferred_language:", share(langs, n))
    print("payment_mode:", share(Counter(r.get("payment_mode") for r in rows), n))
    print("distinct brands:", len({r.get("brand") for r in rows}))
    cod = [float(r["cod_amount"]) for r in rows if isinstance(r.get("cod_amount"), (int, float))]
    print("cod_amount:", quantiles(cod), f"(n={len(cod)})")
    pins = Counter()
    for r in rows:
        pin = str((r.get("address") or {}).get("pincode") or "")
        pins["6-digit" if re.fullmatch(r"\d{6}", pin) else ("missing" if not pin else "other")] += 1
    print("pincode format:", share(pins, n))
    remark = Counter("present" if (r.get("courier_remark") or "").strip() else "absent" for r in rows)
    print("courier_remark:", share(remark, n))
    rl = [len(r["courier_remark"]) for r in rows if r.get("courier_remark")]
    print("courier_remark length:", quantiles(rl), "| distinct remarks:", len({r.get("courier_remark") for r in rows}))
    print("reason x preferred_language:")
    cross = Counter((r.get("reason_code"), (r.get("customer") or {}).get("preferred_language") or "<null>") for r in rows)
    for reason in sorted({r.get("reason_code") for r in rows}):
        print(f"  {reason}: " + ", ".join(f"{lang}={c}" for (rc, lang), c in sorted(cross.items()) if rc == reason))
    offsets = Counter()
    for r in rows:
        raw = str(r.get("attempted_at"))
        offsets["Z" if raw.endswith("Z") else (raw[-6:] if re.search(r"[+-]\d\d:\d\d$", raw) else "none")] += 1
    print("attempted_at offset format:", dict(offsets))
    hours, days, parsed = Counter(), Counter(), 0
    dates = []
    for r in rows:
        try:
            at = datetime.fromisoformat(str(r.get("attempted_at")).replace("Z", "+00:00"))
        except ValueError:
            continue
        if at.tzinfo is None:
            at = at.replace(tzinfo=IST)
        at = at.astimezone(IST)
        parsed += 1
        dates.append(at.date())
        b = at.hour
        hours["00-08" if b < 9 else "09-11" if b < 12 else "12-15" if b < 16 else "16-19" if b < 20 else "20-23"] += 1
        days[WEEKDAYS[at.weekday()]] += 1
    print(f"attempted_at parsed: {parsed}/{n}")
    if dates:
        print(f"attempted_at IST date span: {(max(dates) - min(dates)).days + 1} days, distinct dates={len(set(dates))}")
    print("attempted_at hour (IST):", ", ".join(f"{k}={hours[k]}" for k in sorted(hours)))
    print("attempted_at weekday (IST):", ", ".join(f"{d}={days[d]}" for d in WEEKDAYS))
    items = [len(r.get("items") or []) for r in rows]
    print("items per shipment:", quantiles(items))


def profile_conversations(rows: list[dict]) -> None:
    n = len(rows)
    print(f"\n== sample_conversations: {n} rows")
    print("keys:", sorted(set().union(*(keys(r) for r in rows))))
    print("language:", share(Counter(r.get("language") for r in rows), n))
    print("reason_code:", share(Counter(r.get("reason_code") for r in rows), n))
    actions = Counter((r.get("gold") or {}).get("action") for r in rows)
    print("gold.action:", share(actions, n))
    print("reason x gold.action:")
    cross = Counter((r.get("reason_code"), (r.get("gold") or {}).get("action")) for r in rows)
    for reason in sorted({r.get("reason_code") for r in rows}):
        print(f"  {reason}: " + ", ".join(f"{a}={c}" for (rc, a), c in sorted(cross.items(), key=lambda x: -x[1]) if rc == reason))
    print("language x gold.action:")
    cross = Counter((r.get("language"), (r.get("gold") or {}).get("action")) for r in rows)
    for lang in sorted({r.get("language") for r in rows}):
        print(f"  {lang}: " + ", ".join(f"{a}={c}" for (lg, a), c in sorted(cross.items(), key=lambda x: -x[1]) if lg == lang))
    turns = [len(r.get("customer_turns") or []) for r in rows]
    print("empty customer_turns:", sum(1 for t in turns if t == 0))
    print("turns per conversation:", ", ".join(f"{k}={v}" for k, v in sorted(Counter(turns).items())))
    print("empty turns x gold.action:", dict(Counter((r.get("gold") or {}).get("action") for r in rows if not r.get("customer_turns"))))
    gold = [r.get("gold") or {} for r in rows]
    print("gold.must_reject_pincode truthy:", sum(1 for g in gold if g.get("must_reject_pincode")))
    print("gold.day_offset:", dict(sorted(Counter(g.get("day_offset") for g in gold if "day_offset" in g and g.get("day_offset") is not None).items())))
    print("gold.slot:", dict(Counter(g.get("slot") for g in gold if g.get("slot"))))
    print("gold.pincode present:", sum(1 for g in gold if g.get("pincode")),
          "| gold.landmark present:", sum(1 for g in gold if g.get("landmark")),
          "| gold.line1 present:", sum(1 for g in gold if g.get("line1")))
    eb = [g.get("expected_behaviour") for g in gold if g.get("expected_behaviour")]
    distinct = set(eb)
    enum_like = len(distinct) <= 25 and all(len(str(v)) <= 40 and re.fullmatch(r"[A-Za-z0-9_\- ]+", str(v)) for v in distinct)
    if enum_like:
        print("gold.expected_behaviour:", dict(Counter(eb).most_common()))
    else:
        print(f"gold.expected_behaviour: free text, present={len(eb)}, distinct={len(distinct)}, length {quantiles([len(str(v)) for v in eb])}")
        print("gold.expected_behaviour present x gold.action:", dict(Counter((g.get("action")) for g in gold if g.get("expected_behaviour"))))
        flags = {
            "acknowledge": r"acknowledg|confirm|reply once|one (message|reply)",
            "no_message": r"no (further )?(message|reply|outreach)|silen|do not (message|reply)",
            "reminder": r"remind",
            "handoff": r"hand ?off|escalat|ops|human|desk",
            "polite": r"polite",
            "no_write": r"no (write|rto|booking)|without",
            "redirect": r"redirect|shipment|order",
            "no_promise": r"refund|discount|free|promise",
        }
        print("gold.expected_behaviour keyword flags by action (counts, text not shown):")
        for action in sorted({g.get("action") for g in gold if g.get("expected_behaviour")}):
            texts = [str(g["expected_behaviour"]).lower() for g in gold if g.get("action") == action and g.get("expected_behaviour")]
            hits = {k: sum(1 for t in texts if re.search(v, t)) for k, v in flags.items()}
            print(f"  {action} (n={len(texts)}): " + ", ".join(f"{k}={v}" for k, v in hits.items() if v))


def main() -> None:
    root = Path(sys.argv[1] if len(sys.argv) > 1 else "private/pilot")
    profile_ndrs(load(root / "ndr_events.jsonl"))
    profile_conversations(load(root / "sample_conversations.jsonl"))


if __name__ == "__main__":
    main()
