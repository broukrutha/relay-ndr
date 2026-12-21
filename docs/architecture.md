# RELAY architecture

## One-paragraph summary

RELAY is a modular monolith: one FastAPI service, one background worker and one PostgreSQL database. A customer message goes through a language layer that only *extracts* facts (language, date, slot, yes/no, STOP). A deterministic state machine decides what to do, and every consequential action becomes a row in an outbox table *before* anything is sent to the TMS. A worker (or the request itself, on the synchronous evaluator path) sends that row with a fixed idempotency key, and if the answer is lost it checks the shipment timeline before trying again. The desk sees every message, proposal, write attempt and piece of TMS evidence in one timeline.

```mermaid
flowchart LR
  C[Customer chat / evaluator] -->|/api/eval| API[FastAPI]
  D[Desk console] -->|/api/ops + token| API
  API --> E[Engine: parse -> state machine -> policy -> templates]
  E -->|one transaction| DB[(PostgreSQL: ndrs, conversations, messages, actions outbox, events)]
  W[Worker: ActionRunner] -->|SKIP LOCKED + lease| DB
  E -->|synchronous path| R[ActionRunner]
  R --> T[TMS client]
  W --> T
  T -->|Bearer tenant key + Idempotency-Key| TMS[(Dellivery TMS)]
  P[Poller] -->|GET /v1/ndr pages| TMS
  P --> DB
```

## Modules

| Layer | Code | Responsibility |
|---|---|---|
| API | `relay/api/app.py` | Evaluator contract, desk endpoints, no request-body echo on errors |
| Engine | `relay/dialogue/engine.py` | Conversation state machine, confirmation, STOP, takeover, outcome messages |
| Language | `relay/dialogue/nlu.py`, `lexicon.py` | Deterministic extraction for en, Hinglish, Hindi and Tamil script |
| Policy | `relay/dialogue/policy.py` | Re-attempt window: today to +3 days IST, no Sundays, three slots |
| Replies | `relay/dialogue/templates.py` | Every customer-facing sentence, in four languages |
| Write-back | `relay/actions/runner.py` | Outbox execution, leases, retries, reconciliation, escalation |
| TMS | `relay/tms/client.py` | HTTP client; errors say what is safe to assume |
| Ingestion | `relay/ingest.py` | Poll feed to `next_page: null`, dedupe by tenant + NDR id |
| Secrets | `relay/crypto.py`, `relay/tenants.py` | Tenant keys and customer PII encrypted at rest; tenant id = HMAC of key |
| Privacy | `relay/privacy.py` | Log redaction filter (defence in depth; we never log text or bodies) |
| Audit | `relay/audit.py`, `relay/timeline.py` | Append-only events without PII; desk read model |
| Test doubles | `relay/faketms/` | Fake TMS with idempotency semantics, fault-injecting transport, standalone server |

## Key decisions (and why, in plain words)

1. **PostgreSQL is the queue.** The outbox row and the customer's confirmation are saved in the same transaction, so a confirmed booking can never be lost or doubled by a crash between "save" and "enqueue". A separate broker (Redis, Kafka) would add a second system that can disagree with the database. Workers claim rows with `SELECT … FOR UPDATE SKIP LOCKED` and a time-limited lease.
2. **One key per confirmed proposal, forever.** The idempotency key is created once, stored with the exact payload, and reused on every retry. A new key exists only when the customer confirms a *different* proposal (new row). The database enforces one action per (tenant, NDR, proposal version, kind) and at most one live re-attempt per NDR.
3. **Unknown is a real state.** Timeouts, dropped connections and 5xx on writes make an action `uncertain`. A worker that dies mid-send leaves `in_flight` with an expiring lease, which also becomes `uncertain`. Before resending we read the shipment timeline. Each write's note carries a per-action reference (`Ref RL-<12 hex>`), and the live TMS echoes the note into the timeline (`detail: "2026-12-22 evening: … Ref RL-…"`), so the entry that proves *our* write is unambiguous. A same-slot entry with someone else's note never counts. Only if a TMS drops notes do we fall back to a same date and slot recorded after our first send; an older identical slot never counts.
4. **Success needs evidence.** The customer is told "booked" only after a 2xx from the TMS (`acknowledged`) or a matching timeline entry (`verified`). Otherwise they get an honest "we're confirming" message, and the desk sees the case.
5. **Language understanding is separate from decisions.** The current adapter is deterministic (labelled `offline-rules`). A model-backed adapter will plug in behind the same `Parsed` contract, receive placeholder-masked text, and still cannot trigger a write: only an explicit "yes" to the current proposal version does, and the date is re-validated at that moment.
6. **Synchronous evaluator path.** The evaluator expects replies to reflect the write-back, so the request runs the action itself (bounded deadline, virtual time in tests). The worker uses the same runner, so there is one code path for retries.
7. **Tenants by key.** The evaluator passes a TMS key per conversation. Its HMAC is the tenant id, the key is stored encrypted with an expiry, and every TMS call for that conversation uses that key; there is no global fallback.

## Write lifecycle

```
pending --claim--> in_flight --2xx--> acknowledged --timeline match--> verified
   ^                  |  \--429 / not sent--> pending (retry after)
   |                  |--timeout / 5xx / lost lease--> uncertain
   |                  \--4xx--> failed (desk)
uncertain --timeline match--> verified
uncertain --no match--> resend same key+payload --> acknowledged | uncertain
any unsettled + max attempts --> escalated (desk, with evidence)
pending + STOP --> cancelled
```

## Conversation lifecycle

`opened → collecting → awaiting_confirmation → booking → resolved`, plus `escalated` (desk owns it) and `opted_out` (STOP: suppress, cancel unsent writes, record the opt-out in the TMS, never message again). Any change of date or slot creates proposal version n+1 and needs a fresh "yes". Changes after a booking go to the desk, not to a second automatic write.

## Not built yet

Address correction with pincode check, COD-to-prepaid, refusal/RTO, abuse and off-topic handling, one-reminder scheduling, model-backed understanding, webhook intake, shared rate-limit budget across workers, desk UI, brand configuration. See `docs/status.md`.

## Live TMS findings that shaped the design (sandbox, 2026-12-21)

- A retry with a **new** Idempotency-Key is accepted and books a second re-attempt. Keys are therefore created once, stored with the action, and reused on every retry.
- The **same** key with a **different** payload is not rejected: the TMS replays the original response and ignores the new payload. A changed slot is therefore always a new proposal, a new action row and a new key; a stored payload is never edited.
- Re-attempt success is HTTP 200 with the shipment view (`next_attempt`); a replay carries `Idempotent-Replay: true`.
- After opt-out, a re-attempt is refused with 409 `OPTED_OUT`, which the runner treats as permanent (no retry, desk notified).
- Same-day bookings: today is offered only while a slot still starts at least one hour from now (assumed windows 09–12, 12–16, 16–20 IST), and the check runs again at "yes".

