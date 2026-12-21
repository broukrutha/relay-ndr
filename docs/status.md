# Status

_Last updated: 2026-12-21. Keep this file current; it is how a new session resumes._

## Where we are

Milestone 1 (discovery + first vertical slice) is done and verified offline. The slice runs NDR lookup → Hinglish conversation → date and slot extraction → explicit confirmation → TMS write → simulated lost response → safe recovery → exactly one booking → desk timeline, through the evaluator API.

## Verified commands (run from `backend/`)

| Command | Result |
|---|---|
| `.venv/bin/ruff check .` | All checks passed |
| `.venv/bin/pytest` | 206 passed (158 language, 48 engine/write-back/API/privacy) |
| `alembic upgrade head` on a fresh database | Creates 6 tables, unique and partial unique indexes |
| `python -I ../tools/smoke_eval.py --relay http://127.0.0.1:8000 --tms http://127.0.0.1:8100` with fake TMS, API and worker as separate processes | PASS, one re-attempt in the TMS timeline |
| `docker compose config` | Valid (no Docker daemon here, so no build or run) |

Local setup used: PostgreSQL 16 on the `/tmp` socket, databases `relay` and `relay_test`.

## Blocked on you

- **Live TMS sandbox**: this environment's network policy blocks the TMS host, so the real API docs and response shapes are unverified. The client follows the contract in `MASTER_PROMPT.md` and parses envelopes tolerantly. Once the host is allowed: read the docs, adjust shapes, create a dedicated tenant, and run `tools/smoke_eval.py` against the sandbox.
- **Decisions for the ops head** (from discovery): STOP acknowledgement (silence by default), outreach quiet hours, RTO denominator.

## Five-day plan

| Day | Goal | Exit check |
|---|---|---|
| 1 | Discovery, slice, write-back recovery | Done: tests above |
| 2 | Live sandbox integration; address + pincode, COD→prepaid, refusal/RTO, abuse, off-topic, discount guard; one durable reminder then desk; shared 30/min rate budget with priority for writes | Acceptance rows 15–28 executable in 4 languages |
| 3 | Model-backed understanding behind the `Parsed` contract with PII placeholders and safe fallback; 300-sample harness with per-language/per-action scores, Sunday/STOP label conflicts reported separately | Harness report, no PII in prompts |
| 4 | Desk console (React/Vite) and WhatsApp-style customer chat on the same backend; brand configuration; metrics and cost per rescued shipment | Two-browser takeover test, screenshots with synthetic data |
| 5 | Independent review, clean-clone install, deployment (with permission), demo, incident walkthrough | Release checklist in `relay-release` skill |

## Remaining risks

1. Live TMS behaviour (idempotency scope, timeline format) may differ from the fake.
2. Only the re-attempt reasons are automated; other NDR reasons go straight to the desk.
3. Hindi and Tamil reply copy needs native review.
4. Rate limiting is per request (429 handling), not yet a shared per-key budget.

## Next action

Allow the TMS host, then verify the client against the live docs. In parallel: address/pincode flow and the 300-sample harness.

## Resume

Read `CLAUDE.md`, `MASTER_PROMPT.md`, this file and `docs/evidence.md`. Start PostgreSQL, run `.venv/bin/pytest` in `backend/`, then continue from "Next action".
