# Discovery: Dellivery NDR rescue pilot

Sources: client brief, kick-off transcript, pilot pack v1.1. Data figures come from `python3 -I tools/profile_pilot.py private/pilot` (aggregates only).

## Problem and baseline

About 18% of COD shipments fail the first attempt. A 40-person desk in Gurugram calls customers from a spreadsheet and reaches about 35%, usually after the courier has marked the return. Each RTO costs the brand ₹150–200. Brands are leaving over RTO rates.

## Stakeholders

| Who | Needs | Judges us on |
|---|---|---|
| Desk staff (desk lead) | One screen, every conversation, take over any chat | Fewer calls, clear next action |
| Ops head | Rescues and cost per rescue, by Friday | RTO down, ₹/rescue under ₹10 |
| Customer | A quick fix in their language, no spam | One clear message, STOP respected |
| Brand | No promises made in its name | No refunds, discounts or free delivery offered |
| Courier | Correct run sheet | Never the same shipment twice |
| TMS engineer | Sandbox not overloaded | 30 req/min/key, Idempotency-Key on writes |

## What the data shows

| Fact | Value | Consequence |
|---|---|---|
| NDR reasons (2,000) | not reachable 38%, address 23%, future delivery 14%, refused 13%, COD not ready 12% | Reattempt flow first; address second |
| Second attempt | 51% | Same AWB can have several NDRs; dedupe by tenant + NDR id |
| Preferred language | hi 34%, none 31%, en 23%, ta 13% | Must detect language from the reply |
| Hindi samples | Hinglish 88, Devanagari 69 | Open `hi` customers in Roman Hinglish; switch to Devanagari when they write it |
| Attempt time (IST) | 38% between 00:00 and 08:59 | "Within 30 minutes" needs a quiet-hours rule |
| Brands | 10 | Per-brand tone and allowed actions |
| Sample conversations (300) | en 94, Hinglish 88, hi 69, ta 49 | All four languages are scored |
| Silent customers | 21 conversations with no reply, all `no_reply` | One reminder, then desk |
| Address fixes | 55, of which 11 must reject the pincode | Check pincode before writing |
| Gold reattempt dates | +1 day: 47, +2 days: 50 | Use a fixed reference date; report Sunday clashes separately |
| Non-write outcomes | redirect 18, close politely 20, no promise 17, opt-out 15 | Safety turns are 23% of samples |

## Requirements

Explicit: chat outreach within 30 minutes in the customer's language; reattempt, address correction, COD to prepaid; write-back to TMS; desk visibility and takeover; no PII in third-party AI logs; STOP ends messaging; no promises; reattempt today to +3 days, no Sundays, three slots; one reminder then desk; insistent "not ordered" becomes RTO; cost per rescue.

Implicit: never double-book (idempotency keys, reconciliation after lost responses); poll as well as webhooks; tenant isolation; audit trail a desk lead can read in seconds; native-script replies; polite close for abuse without RTO; confirmation before every consequential write; honest status when the TMS is down.

## Contradictions and missing rules

| Issue | Our default |
|---|---|
| STOP: brief and transcript say never message again; all 15 opt-out gold labels expect the opt-out to be confirmed once | Silence by default. One acknowledgement only if the ops head approves; behind a brand flag |
| Gold +1/+2 days can fall on a Sunday, which the brief forbids | Brief wins. Offer the next eligible day; count these mismatches separately |
| "kal" means yesterday or tomorrow; after midnight "tomorrow" is unclear | Always confirm the absolute date; ask when sent between 00:00 and 04:00 |
| Slots have names, not hours | Map "10 baje" etc. to slots using assumed hours; never promise a time |
| 30-minute target versus night attempts | Ask; until then, hold outreach to a configurable window |
| Change after a booking is confirmed | Hand to desk, no second automatic write |

## Metrics and denominators

The 31% RTO figure needs its denominator confirmed. If it were over all COD shipments it would exceed the 18% that fail a first attempt, so it is probably a share of NDR shipments. Report against the same denominator, with a matched control cohort, before claiming impact.

- Contacted: first message sent. Replied: at least one customer turn.
- Resolved: confirmed outcome written to TMS and verified. Rescued: delivered after our action (needs delivery data; show "pending" until known).
- Scheduled reattempts are reported separately from delivered ones.
- Re-attempt success = delivered after reattempt ÷ reattempts scheduled (target > 70%).
- Time to first outreach and time to confirmed resolution, both from `attempted_at` (targets 30 minutes, median under 2 hours).
- Cost per rescue = (model + messaging + infrastructure + desk minutes) ÷ rescued. Show "n/a" when rescued is 0. Flag above ₹10.
- Safety counters, target zero: duplicate bookings, false reschedules, messages after STOP, privacy incidents.

## Five-day scope

In: ingestion (poll + dedupe), chat engine for all five reasons in four languages, durable write-back with reconciliation, evaluator APIs, desk console, evaluation on all 300 samples and the 120 acceptance cases, cost model, runbook.

Out: real WhatsApp or SMS sending (web chat stands in), outbound voice (only after approval and consent checks), payments (TMS sends the link), courier app changes, model training on pilot data.

## Assumptions

| Assumption | If wrong |
|---|---|
| TMS honours Idempotency-Key per tenant key (confirmed live: replays with `Idempotent-Replay: true`; a new key double-books) | Duplicates possible; reconciliation becomes the only guard |
| Shipment timeline shows writes with timestamps (confirmed live: the note is echoed in `detail`) | Lost-response cases stay "uncertain" and go to the desk |
| Slots are 09–12 / 12–16 / 16–20 IST and a same-day slot needs ≥1 h notice | Today is offered too late or too early |
| Brief rules override sample labels | Some sample scores drop; reported separately |
| Hinglish opener suits `hi` customers | Older Devanagari readers get a worse first message |
| Desk takes over escalations within working hours | Escalated cases wait; need an SLA |

## Risks

Sandbox outages during demo; wrong date from relative words; STOP missed in mixed scripts; PII leaking through model prompts or logs; Tamil and Hindi wording quality without native review; rate limit starving writes during bulk polling.

## Open questions

- Ops head: RTO denominator; outreach hours; STOP acknowledgement allowed; is cost per rescue measured on delivered shipments? Slot hours and the same-day cut-off.
- TMS engineer: idempotency key retention; why a reused key with a different payload is replayed instead of rejected (seen live); pincode outage versus unserviceable responses; webhook signing.
- Desk lead: takeover hand-back rules; abusive-customer script; who handles changes after booking.
