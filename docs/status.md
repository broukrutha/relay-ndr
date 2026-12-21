# Status

_Last updated: 2026-12-21. Keep this file current; it is how a new session resumes._

## Where we are

Milestone 1 (discovery + first vertical slice) is done, verified offline **and against the live TMS sandbox**. The slice runs NDR lookup → Hinglish conversation → date and slot extraction → explicit confirmation → TMS write → lost response → safe recovery → exactly one booking → desk timeline, through the evaluator API. The client and fake TMS now follow the live response shapes.

## Verified commands (run from `backend/`)

| Command | Result |
|---|---|
| `.venv/bin/ruff check .` | All checks passed |
| `python -m pytest` | 247 passed on isolated PostgreSQL 16 with synthetic fixtures (offline) |
| `alembic upgrade head` on a fresh database | Applies all three migrations to a fresh test schema |
| `python -I ../tools/smoke_eval.py --relay http://127.0.0.1:8000 --tms http://127.0.0.1:8100` with fake TMS, API and worker as separate processes | PASS, one re-attempt in the TMS timeline |
| `python ../tools/smoke_eval.py --relay http://127.0.0.1:8000 --tms <sandbox>` with the API pointed at the live sandbox | PASS (live), one re-attempt carrying RELAY's reference |
| `python ../tools/live_lost_response_drill.py --tms <sandbox>` | PASS (live): TMS applied the write, response dropped, reconciled by reference, 1 attempt, 1 booking |
| `docker compose config` | Valid (no Docker daemon here, so no build or run) |

Local setup used: PostgreSQL 16 on the `/tmp` socket, databases `relay` and `relay_test`.

## Local review

Verified the API, worker and separate simulated TMS over HTTP with one confirmed booking. The simulator now supports creating a fresh NDR from the smoke script. Regression tests cover opt-out and takeover on duplicate starts, AWB filtering before the page limit, and bounded NDR read retries. Migration 0003 links delayed replies to their originating action, isolating concurrent confirmation responses. See [local demo](local-demo.md).

Remaining risks include customer-wide suppression across separate shipments and the shared per-key request budget.

## Blocked on you

- **Live sandbox access** works in the personal cloud environment `relay-ndr`, which allows the TMS host. The default environment still blocks it.
- **Decisions for the ops head** (from discovery): STOP acknowledgement (silence by default), outreach quiet hours, RTO denominator, same-day cut-off (we assume a slot must start ≥1 h from now) and slot hours.

## Five-day plan

| Day | Goal | Exit check |
|---|---|---|
| 1 | Discovery, slice, write-back recovery | Done: tests above |
| 2 | Live sandbox integration; address + pincode, COD→prepaid, refusal/RTO, abuse, off-topic, discount guard; one durable reminder then desk; shared 30/min rate budget with priority for writes | Acceptance rows 15–28 executable in 4 languages |
| 3 | Model-backed understanding behind the `Parsed` contract with PII placeholders and safe fallback; 300-sample harness with per-language/per-action scores, Sunday/STOP label conflicts reported separately | Harness report, no PII in prompts |
| 4 | Desk console (React/Vite) and WhatsApp-style customer chat on the same backend; brand configuration; metrics and cost per rescued shipment | Two-browser takeover test, screenshots with synthetic data |
| 5 | Independent review, clean-clone install, deployment (with permission), demo, incident walkthrough | Release checklist in `relay-release` skill |

## Remaining risks

1. No live 5xx has been observed yet, although the docs say the service is flaky; recovery from 5xx is proven offline and the lost-response path live.
2. Only the re-attempt reasons are automated; other NDR reasons go straight to the desk.
3. Hindi and Tamil reply copy needs native review.
4. Rate limiting is per request (429 handling), not yet a shared per-key budget.

## Next action

Day 2: address + pincode flow (live pincode returns `valid`/`serviceable`), COD → prepaid, refusal/RTO with confirmation, abuse/off-topic, one durable reminder, and a shared 30/min per-key budget. In parallel: the 300-sample harness.

## Resume

Read `CLAUDE.md`, `MASTER_PROMPT.md`, this file and `docs/evidence.md`. Start PostgreSQL, run `.venv/bin/pytest` in `backend/`, then continue from "Next action".
