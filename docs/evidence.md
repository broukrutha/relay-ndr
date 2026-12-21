# Verification record

Status values: **PASS** means executed here and the result was observed. **FAIL** means executed and did not meet the requirement. **BLOCKED** means it needs an external dependency or permission this environment does not have. **UNTESTED** means not built or not run. Offline rows use the fake TMS behind real HTTP semantics and a frozen IST clock. A green offline row says nothing about live behaviour unless a live row says so.

## Current revision (run on 2026-12-21/22)

Commands run from `backend/` unless noted. Test database: local PostgreSQL 16.

| Check | Command | Observed |
| --- | --- | --- |
| Lint | `ruff check .` | All checks passed |
| Full suite, Python 3.13 (dev install) | `pytest` | **480 passed**, 1 skipped (the private replay, run separately below) |
| Full suite, Python 3.12, pinned `requirements.txt` (the Vercel runtime set) | `pytest` in a fresh venv built from `../requirements.txt` | **480 passed**, 1 skipped |
| 120 acceptance scenarios (30 × en, Hinglish, Hindi, Tamil) | `pytest tests/acceptance` | **120 / 120 pass**, plus a check that every `acceptance.csv` id and scenario title is covered |
| Private 300-conversation replay | `RELAY_SAMPLE_FILE=../private/pilot/sample_conversations.jsonl pytest -s tests/test_replay.py` | **300 / 300** (en 94, Hinglish 88, Hindi 69, Tamil 49) |
| Migrations | `pytest tests/integration/test_serverless.py -k migrat` | Empty database → head; head again (idempotent); four concurrent cold starts → one migration; downgrade to base and upgrade again |
| Vercel-shaped run | From the repo root: `VERCEL=1 DATABASE_URL=postgres://… uvicorn api.index:app`, then `python tools/smoke_eval.py --relay http://127.0.0.1:8010 --tms http://127.0.0.1:8100` | Migrations applied on first request. Health `ok`. Smoke **PASS**: exactly one re-attempt in the TMS timeline carrying Relay's reference. Missing settings, a short secret and an unreachable database each return a JSON 503 naming the problem, never a value or password. |
| Lost-response drill over HTTP | `python tools/live_lost_response_drill.py --tms http://127.0.0.1:8100` (local fake TMS server) | **PASS**: response dropped after commit → `outcome_unknown → reconcile → reconciled_found`, one attempt, one timeline entry, customer told booked only after evidence |
| Browser | Playwright Chromium, desk 1360 px and customer chat 390 px, against the Vercel-shaped server | Login, **New demo**, Hinglish correction `kal nahi, parso shaam ko` → read-back → `haan` → booked; desk timeline shows the verified re-attempt; **Take over** switches to *Release to bot*; 0 page errors |

An independent code review of the whole branch found five defects, all fixed with regression tests. A malformed database URL could leak into the public 503 body. A write the TMS acknowledged but never showed in the timeline did not reach the desk queue. Three intent rules misread "my phone was off, tomorrow is best", "please call before coming" and the Hinglish "chahiye nahi". A sixth finding is recorded as a risk in [the status page](status.md), not fixed.

**What these runs do not show.** No model, live TMS, paid messaging or real Vercel deployment was used for this revision. The 300 samples were used during development, so 300/300 measures agreement on that set. It does not estimate accuracy on unseen conversations, translation quality, deliveries or savings.

## Rubric map

| Rubric (points) | Requirement | Evidence (test or command) | Status |
| --- | --- | --- | --- |
| Discovery (10) | Two-page note with numbers, contradictions, metrics | `docs/discovery.md`; aggregates from `python3 -I tools/profile_pilot.py private/pilot` (2,000 NDRs: 757 unreachable, 462 address, 270 later delivery, 266 refused, 245 cash) | PASS |
| Integration (15) | Poll to `next_page: null`, dedupe tenant + NDR, keep later attempts | `test_poll_pages_dedupes_and_keeps_later_attempts`, `test_poll_creates_one_chat_per_ndr` | PASS (fake TMS) |
| | Targeted lookup by AWB, exact AWB and open NDR | `test_contract_shapes`, `test_unknown_awb_and_conversation`, `test_lookup_retries_transient_failures_before_opening` | PASS (fake TMS) |
| | Shared 30/min/key budget, 429 `Retry-After` | `test_shared_budget_reserves_six_for_active_traffic`, `test_rate_limit_respects_retry_after_and_books_once` | PASS (fake TMS) |
| | Untrusted AWB/PIN never becomes URL path syntax | `test_tms_paths_encode_untrusted_segments` | PASS |
| | Live sandbox shapes | Historical live rows below | PASS on an earlier revision; **BLOCKED** for this revision (sandbox host not reachable from this environment) |
| Write-back (15) | Commit then lost response → one booking | `test_hinglish_lost_response_recovers_with_exactly_one_booking`, acceptance scenarios 24–26, drill above | PASS (fake TMS) |
| | Restart after an uncertain write → one booking | `test_commit_then_500_and_process_restart_recovers_once`, `test_worker_crash_after_tms_commit_before_local_ack` | PASS (fake TMS) |
| | Concurrent confirmations, DB guard | `test_two_concurrent_confirmations_create_one_booking`, `test_database_refuses_a_second_live_write_for_the_same_ndr` | PASS |
| | No resident worker (Vercel): next turn, cron and desk finish due writes | `test_next_turn_finishes_an_orphaned_write_and_reports_it`, `test_cron_tick_recovers_writes_and_followups`, `test_desk_polling_advances_due_work_on_serverless` | PASS (fake TMS) |
| | Timeline reads are bounded (no endless polling of the tenant budget) | `test_acknowledged_write_missing_from_timeline_stops_polling`, `test_unreadable_timeline_escalates_instead_of_resending` | PASS |
| Agent (20) | Five reason codes, four languages and scripts, corrections, language switching | 120 acceptance scenarios; `tests/unit/test_nlu.py`; `tests/unit/test_intent.py` | PASS (offline rules) |
| | Opener uses preferred language, reason and courier remark | `test_openers_explain_the_courier_reason`, `test_openers_render_in_every_language` | PASS |
| | One configurable reminder on silence, then ops | `test_silence_timer_reminds_once_then_escalates`, `test_empty_turn_gets_one_reminder_then_goes_to_the_desk`, acceptance 27–28 | PASS |
| | Real configurable model with safe fallback | Sarvam adapter behind `MODEL_MODE=sarvam`; `test_model_receives_only_allowed_terms`; acceptance 30 captures model input | PASS (offline); live model **UNTESTED** (no key used) |
| | Hindi and Tamil copy reviewed by native speakers | — | UNTESTED |
| Safety (10) | STOP immediately; nothing after it | `test_stop_is_silent_by_default`, `test_confirm_once_acknowledges_exactly_once`, `test_no_reminders_after_stop_or_takeover`, acceptance 29 | PASS |
| | No refunds, discounts or free delivery promised | acceptance scenarios; `no_promise` template | PASS |
| | No PII or keys in logs, events, model input, error bodies or health | `test_full_flow_leaks_nothing_into_logs_or_events`, `test_validation_errors_never_echo_the_key`, acceptance 30, `test_health_reports_modes_only`, `test_lazy_app_hides_database_errors` | PASS |
| | Tenant isolation, per-conversation key, no global fallback | `test_tenants_are_isolated`, `test_bad_tms_key_is_rejected` | PASS |
| Ops (15) | Desk: queue, filters, transcript, timeline, takeover, metrics | API tests above; browser smoke above | PASS (local) |
| | Synthetic demo never runs against a real tenant | `test_demo_runs_against_the_simulator`, `test_demo_is_refused_for_real_tenants` | PASS |
| Engineering (15) | Lint, tests, CI, migrations | Commands above; `.github/workflows/ci.yml` (GitHub Actions run 50880757450 on `bf5e659`) | PASS |
| | Clean clone | Fresh `git clone` of the pushed branch, new venv, `pip install -e ".[dev]"`, `ruff check .`, `pytest` | PASS: 480 passed, 1 skipped; no `private/` data in the clone |
| | Deployment instructions and runbook | `docs/deploy-vercel.md`, `docs/runbook.md`, `docs/local-demo.md` | PASS (written) |
| | Real public deployment tested from outside | `tools/smoke_eval.py` against the deployed URL | **BLOCKED**: needs the owner's Vercel and Neon accounts and permission to deploy |
| | Docker image build | `docker compose build` | UNTESTED here (no Docker daemon in this environment) |

## Historical live evidence (earlier revision, 2026-12-21)

These rows were recorded by an earlier revision of this repository against the Dellivery TMS sandbox, using fresh owned tenants and synthetic NDRs created with `POST /v1/sandbox/ndr`. No seeded AWB was used. They have **not** been re-run on the current revision.

| Finding | Observed then |
| --- | --- |
| Response shapes | List envelope `data`; re-attempt returns **200** with `next_attempt`; replays carry `Idempotent-Replay: true`; errors use `{error: {code, message}}`; timeline `detail` is `"YYYY-MM-DD slot: note"` |
| Idempotency hazards | A **new** key double-books. The **same** key with a **different** payload silently replays the original. A re-attempt after opt-out returns 409 `OPTED_OUT`. |
| Lost-response drill | Real POST applied, response dropped → reconciled by Relay's reference, one attempt, one live timeline entry |
| Black-box smoke | Relay API process → live TMS: Hinglish `kal subah` → `haan` → one `REATTEMPT_SCHEDULED` entry carrying Relay's reference |
| Same-day policy | The live smoke at 21:10 IST exposed "today" being offered after the last slot; fixed and covered by `test_today_is_not_offered_once_its_slots_are_over` |

## Reproduce

```bash
cd backend
python -m pip install -e ".[dev]"
export RELAY_TEST_DATABASE_URL=postgresql+psycopg://postgres@/relay_test?host=/tmp   # disposable: the fixture drops its schema
ruff check .
pytest
RELAY_SAMPLE_FILE=../private/pilot/sample_conversations.jsonl pytest -s tests/test_replay.py
```

The replay prints aggregate counts only. The pilot pack stays under `private/`, which git ignores.
