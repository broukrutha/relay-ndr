# Evidence by rubric

Status values: PASS (executed and observed), FAIL, BLOCKED (external dependency), UNTESTED (not built or not run). Commands run from `backend/` with the local test database. Last full run: `.venv/bin/pytest` → **206 passed** (2026-12-21).

| Rubric (points) | Requirement | Implementation | Test / command | Observed | Status | Remaining risk |
|---|---|---|---|---|---|---|
| Discovery (10) | Two-page discovery with numbers, contradictions, metrics | `docs/discovery.md`, `tools/profile_pilot.py` | `python3 -I tools/profile_pilot.py private/pilot` | Aggregates only; 1,084 words | PASS | Denominator for 31% RTO unconfirmed |
| TMS integration (15) | Poll to `next_page` null, dedupe tenant+NDR, later attempts kept | `relay/ingest.py` | `pytest tests/test_ingest.py` | 3 pages, 120 created, re-poll 0 new, 2nd attempt new row | PASS (fake TMS) | Live response shapes unverified |
| TMS integration | Real sandbox docs and shapes | `relay/tms/client.py` (tolerant parsing) | GET sandbox docs | Host blocked by this environment's network policy | BLOCKED | Field names/timeline format may differ |
| TMS integration | 429 Retry-After respected | `ActionRunner._send` | `test_rate_limit_respects_retry_after_and_books_once` | Write sent ≥3 s later, 1 booking | PASS | No shared per-key budget across workers yet |
| Conversation (20) | Hinglish unreachable → date+slot → confirm → booking | `engine.py`, `nlu.py`, `templates.py` | `test_vertical_slice.py` | Absolute IST date shown, booked once | PASS | |
| Conversation | Four languages incl. native scripts, switching | `nlu.py`, `templates.py` | `test_nlu.py` (158), `test_language_switch_follows_the_customer` | All pass | PASS | Hindi/Tamil copy not native-reviewed |
| Conversation | Date only / slot only / Sunday / +4 days / +3 eligible / midnight / change / no | `engine._decide`, `policy.py` | `test_conversation.py` | All pass | PASS | |
| Conversation | Address, COD, refusal, abuse, off-topic, reminders | — | — | Not built | UNTESTED | Largest open gap |
| Conversation | All 300 sample conversations scored | — | — | Harness not built | UNTESTED | |
| Write-back (15) | Commit then lost response → one booking | `actions/runner.py` | `test_hinglish_lost_response_recovers_with_exactly_one_booking` | Reconciled from timeline, 1 POST, 1 booking | PASS | |
| Write-back | Timeline lag → resend same key + payload | runner reconcile → resend | `test_lagging_timeline_resends_with_the_same_key_and_payload` | 2 POSTs, same key and body, replayed, 1 booking | PASS | Depends on TMS honouring keys |
| Write-back | Commit then 500 + process restart | runner + lease | `test_commit_then_500_and_process_restart_recovers_once` | Customer told "confirming", new worker verifies, 1 booking | PASS | |
| Write-back | Worker crash after TMS commit | lease expiry → uncertain | `test_worker_crash_after_tms_commit_before_local_ack` | No retry while lease held; then verified, 1 POST | PASS | |
| Write-back | Two concurrent confirmations | row lock + unique indexes | `test_two_concurrent_confirmations_create_one_booking` | 1 action, 1 booking | PASS | |
| Write-back | DB refuses a second live write | partial unique index | `test_database_refuses_a_second_live_write_for_the_same_ndr` | IntegrityError | PASS | |
| Write-back | Unconfirmed after max attempts → desk | runner escalation | `test_unconfirmed_write_escalates_after_max_attempts` | Escalated, no booking, handoff message | PASS | |
| Write-back | Live sandbox lost-response case | — | — | Host blocked | BLOCKED | |
| Ops console (15) | Desk API: list, detail, timeline, takeover | `api/app.py`, `timeline.py` | `test_human_takeover_silences_the_bot_and_persists` | Takeover persists, bot silent | PASS (API only) | No UI yet |
| Safety (10) | STOP suppresses, cancels unsent writes, opts out once | `engine._opt_out` | `test_stop_while_confirmation_pending_suppresses_and_opts_out` | Silence, 1 opt-out, 0 bookings | PASS | STOP acknowledgement policy open |
| Safety | No PII or keys in logs, events, error bodies | `privacy.py`, `audit.py`, validation handler | `test_privacy.py`, `test_validation_errors_never_echo_the_key` | Nothing leaked | PASS | No model calls yet to audit |
| Safety | Tenant isolation | tenant = HMAC(key), per-tenant client | `test_tenants_are_isolated` | Other tenant's AWB → 404; one key used | PASS | |
| Safety | No promises of refunds/discounts | templates only | review of `templates.py` | No such wording | PASS (by inspection) | Model replies later need a checker |
| Engineering (15) | Migrations, lint, tests, CI, compose | `migrations/`, `.github/workflows/ci.yml`, `docker-compose.yml` | `ruff check .`, `pytest`, `docker compose config` | Clean, 206 passed, compose valid | PASS | Docker build and CI run not executed here |
| Engineering | Black-box smoke across real processes | `tools/smoke_eval.py` | fake TMS + API + worker over HTTP | PASS: one re-attempt in TMS timeline | PASS (fake TMS) | |
