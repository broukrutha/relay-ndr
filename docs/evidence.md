# Verification record

## Current implementation

| Check | Observed result |
| --- | --- |
| Backend tests with PostgreSQL 16 | 261 passed. One optional private replay skipped in this command and run separately. |
| Static checks | Ruff passed |
| Private conversation replay | 300 of 300 matched the measured outcomes in offline mode |
| Simulator write failures | Lost responses tested on rescheduling, address correction, prepaid and return |
| Browser | Chromium with a desktop desk and 390px customer view. Created four cases, took over, replied as an operator and verified STOP blocked further replies. |
| Migrations | Clean upgrade through 0004, downgrade to 0003 and upgrade again |

### Reproduce the replay

After setting up a disposable test database as in [local demo](local-demo.md), run from the repository root in PowerShell.

```powershell
$env:RELAY_SAMPLE_FILE = (Resolve-Path private/pilot/sample_conversations.jsonl).Path
Set-Location backend
python -m pytest -s --tb=short tests/test_replay.py
```

The harness uses a fixed Monday morning in IST, synthetic shipments, the supplied customer turns and the same engine as the app. It removes gold data before replay, advances the clock for silence, then compares observed TMS operations and message templates with expected outcomes. The default CI threshold for this optional run is 90%. Inspect the printed counts for the exact result.

| Language | Matched / supplied |
| --- | ---: |
| English | 94 / 94 |
| Hinglish | 88 / 88 |
| Hindi | 69 / 69 |
| Tamil | 49 / 49 |

Matched actions include 97 re-attempts, 55 address changes, 31 prepaid switches, 26 returns, 21 silent cases, 20 polite closures, 18 redirects, 17 requests for prohibited promises and 15 opt-outs. The checks include date and slot, address line, landmark, PIN and one-reminder escalation. Invalid five-digit PINs are rejected locally. Unserviceable six-digit PINs have a separate synthetic test.

These samples were used during development. The result measures agreement on that set and does not estimate unseen accuracy, translation quality, actual deliveries or cost savings. The current run used no external model, live TMS or paid messaging. The earlier records below describe an older implementation.

## Historical first-slice evidence

Status values: PASS (executed and observed), FAIL, BLOCKED (external dependency), UNTESTED (not built or not run). Commands run from `backend/` with the local test database. Last full run: `.venv/bin/pytest` → **222 passed** (2026-12-21). "Live" rows were run against the Dellivery TMS sandbox with fresh owned tenants and synthetic NDRs created through `POST /v1/sandbox/ndr`; no seeded AWB was used and only statuses and counts were printed. Green offline rows say nothing about live behaviour unless a live row says so.

| Rubric (points) | Requirement | Implementation | Test / command | Observed | Status | Remaining risk |
|---|---|---|---|---|---|---|
| Discovery (10) | Two-page discovery with numbers, contradictions, metrics | `docs/discovery.md`, `tools/profile_pilot.py` | `python3 -I tools/profile_pilot.py private/pilot` | Aggregates only; 1,084 words | PASS | Denominator for 31% RTO unconfirmed |
| TMS integration (15) | Poll to `next_page` null, dedupe tenant+NDR, later attempts kept | `relay/ingest.py` | `pytest tests/test_ingest.py` | 3 pages, 120 created, re-poll 0 new, 2nd attempt new row | PASS (fake TMS) | Live full poll not yet run |
| TMS integration | Real sandbox docs and shapes | `relay/tms/client.py`, fake aligned in `faketms/core.py` | shape probes on owned tenants; `tests/test_live_contract.py` (13) | List envelope `data`; reattempt **200** with `next_attempt`; replay header `Idempotent-Replay`; timeline `detail` = `"YYYY-MM-DD slot: note"`; errors `{error:{code,message}}` | PASS (live shapes) | No 5xx seen yet although docs warn the service is flaky |
| TMS integration | Live hazards that shape the design | runner keys and references | live probes | A **new** key double-books (2 timeline entries). The **same** key with a **different** payload silently replays the original. Reattempt after opt-out → 409 `OPTED_OUT` | PASS (observed live) | Proves keys must persist and a payload must never change under a key |
| TMS integration | 429 Retry-After respected | `ActionRunner._send` | `test_rate_limit_respects_retry_after_and_books_once` | Write sent ≥3 s later, 1 booking | PASS | No shared per-key budget across workers yet |
| Conversation (20) | Hinglish unreachable → date+slot → confirm → booking | `engine.py`, `nlu.py`, `templates.py` | `test_vertical_slice.py` | Absolute IST date shown, booked once | PASS | |
| Conversation | Four languages incl. native scripts, switching | `nlu.py`, `templates.py` | `test_nlu.py` (158), `test_language_switch_follows_the_customer` | All pass | PASS | Hindi/Tamil copy not native-reviewed |
| Conversation | Date only / slot only / Sunday / +4 days / +3 eligible / midnight / change / no | `engine._decide`, `policy.py` | `test_conversation.py` | All pass | PASS | |
| Conversation | Same day: today not offered once its slots are over; a slot that has started is refused; revalidated at "yes" | `policy.check_booking`, `open_slots` | `test_today_is_not_offered_once_its_slots_are_over`, `test_slot_that_already_started_today_is_refused_and_day_kept`, `test_slot_starting_while_customer_thinks_is_revalidated` | All pass. Found by the live smoke at 21:10 IST, which offered "today" | PASS | 1 h lead and slot hours are assumptions to confirm |
| Conversation | Address, COD, refusal, abuse, off-topic, reminders | — | — | Not built | UNTESTED | Largest open gap |
| Conversation | All 300 sample conversations scored | — | — | Harness not built | UNTESTED | |
| Write-back (15) | Commit then lost response → one booking | `actions/runner.py` | `test_hinglish_lost_response_recovers_with_exactly_one_booking` | Reconciled from timeline, 1 POST, 1 booking | PASS | |
| Write-back | Timeline lag → resend same key + payload | runner reconcile → resend | `test_lagging_timeline_resends_with_the_same_key_and_payload` | 2 POSTs, same key and body, replayed, 1 booking | PASS | Depends on TMS honouring keys |
| Write-back | Commit then 500 + process restart | runner + lease | `test_commit_then_500_and_process_restart_recovers_once` | Customer told "confirming", new worker verifies, 1 booking | PASS | |
| Write-back | Worker crash after TMS commit | lease expiry → uncertain | `test_worker_crash_after_tms_commit_before_local_ack` | No retry while lease held; then verified, 1 POST | PASS | |
| Write-back | Two concurrent confirmations | row lock + unique indexes | `test_two_concurrent_confirmations_create_one_booking` | 1 action, 1 booking | PASS | |
| Write-back | DB refuses a second live write | partial unique index | `test_database_refuses_a_second_live_write_for_the_same_ndr` | IntegrityError | PASS | |
| Write-back | Unconfirmed after max attempts → desk | runner escalation | `test_unconfirmed_write_escalates_after_max_attempts` | Escalated, no booking, handoff message | PASS | |
| Write-back | Live sandbox lost-response case | `tools/live_lost_response_drill.py` | drill against sandbox: real POST applied, response dropped before RELAY saw it | `outcome_unknown → reconcile → reconciled_found` (matched by RELAY reference), 1 attempt, **1** live timeline entry, customer told booked only after evidence | PASS (live) | Lag between write and timeline not observed live (0.3 s) |
| Write-back | Reconciliation cannot be fooled by another writer | per-action reference `RL-…` in the note | `test_someone_elses_same_slot_booking_is_not_evidence` and 6 matcher tests | Same date+slot with another note is ignored | PASS (fake TMS) | |
| Ops console (15) | Desk API: list, detail, timeline, takeover | `api/app.py`, `timeline.py` | `test_human_takeover_silences_the_bot_and_persists` | Takeover persists, bot silent | PASS (API only) | No UI yet |
| Safety (10) | STOP suppresses, cancels unsent writes, opts out once | `engine._opt_out` | `test_stop_while_confirmation_pending_suppresses_and_opts_out` | Silence, 1 opt-out, 0 bookings | PASS | STOP acknowledgement policy open |
| Safety | No PII or keys in logs, events, error bodies | `privacy.py`, `audit.py`, validation handler | `test_privacy.py`, `test_validation_errors_never_echo_the_key` | Nothing leaked | PASS | No model calls yet to audit |
| Safety | Tenant isolation | tenant = HMAC(key), per-tenant client | `test_tenants_are_isolated` | Other tenant's AWB → 404; one key used | PASS | |
| Safety | No promises of refunds/discounts | templates only | review of `templates.py` | No such wording | PASS (by inspection) | Model replies later need a checker |
| Engineering (15) | Migrations, lint, tests, CI, compose | `migrations/`, `.github/workflows/ci.yml`, `docker-compose.yml` | `ruff check .`, `pytest`, `docker compose config` | Clean, 222 passed, compose valid | PASS | Docker build and CI run not executed here |
| Engineering | Black-box smoke across real processes | `tools/smoke_eval.py` | fake TMS + API + worker over HTTP | PASS: one re-attempt in TMS timeline | PASS (fake TMS) | |
| Engineering | Black-box smoke against the live sandbox | `tools/smoke_eval.py --tms <sandbox>` | RELAY API process → live TMS, Hinglish "kal subah" → "haan" | 1 `REATTEMPT_SCHEDULED` entry carrying RELAY's reference; `next_attempt` matches | PASS (live) | Run twice on 2026-12-21 only |
