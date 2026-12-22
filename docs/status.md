# Relay status

Updated 2026-12-22. Work branch: `claude/admiring-bohr-prdas6`, open as PR 6 into `main` (PR 5 is merged).

## Where it stands

Relay runs the same conversation engine behind the customer chat, the operations desk and the two evaluator endpoints. Everything below the "Verified" line was executed on this revision; everything below "Not verified" was not.

**Verified here (offline):** lint; 480 tests on Python 3.13 and on Python 3.12 with the pinned Vercel requirements; all 120 acceptance scenarios; 300/300 on the private sample replay; migrations up, down and under four concurrent cold starts; a Vercel-shaped run (`VERCEL=1`, auto-migration, lazy start) passing the black-box smoke and the lost-response drill against the local fake TMS; a browser pass over the desk and customer chat; GitHub Actions green on the pushed branch; a clean clone that installs and passes. Details and commands are in [the verification record](evidence.md).

**Not verified:**

| Item | Why | What closes it |
| --- | --- | --- |
| Live Dellivery sandbox on this revision | The sandbox host is not on this environment's network allowlist | Allow the host, then run `tools/smoke_eval.py` and `tools/live_lost_response_drill.py` against it |
| Public Vercel deployment | The first production deployment (2026-12-22, commit `bd18cb4`) failed with `git_info_fail`: the Vercel account has no GitHub connection, so Vercel cannot read the repository. `OPS_TOKEN` and `CRON_SECRET` are not set yet. | Connect the repository under **Settings → Git**, add the two secrets, deploy again, then run the smoke against the public URL |
| Docker image build | No Docker daemon in this environment | `docker compose build` on a machine with Docker |
| Hindi and Tamil wording | No native-speaker review yet | Review `relay/conversation/templates.py` and `recovery.py` copy |
| Live model (Sarvam) | No key used; default mode is offline rules | Set `MODEL_MODE=sarvam` and `SARVAM_API_KEY`, then re-run the replay |

## Decision: STOP acknowledgement

The brief says to go silent after STOP. The sample conversations expect one short confirmation. `RELAY_STOP_ACK` controls this:

- `silent` (default) sends nothing after STOP.
- `confirm_once` sends exactly one confirmation in the customer's language, and never during a human takeover.

Either way Relay stops messaging at once, cancels unsent writes and waits for the TMS opt-out write (up to `EVAL_WRITE_DEADLINE_S`) before it answers. Nothing is sent after that.

**Decided 2026-12-22:** the owner chose `confirm_once`. It is set as `RELAY_STOP_ACK` for Vercel Production, so the evaluator receives one confirmation after STOP and empty `messages` arrays after that. Local runs keep `silent` as the default. `test_confirm_once_acknowledges_exactly_once` (English and Hindi) and the acceptance suite cover `confirm_once`; `test_stop_is_silent_by_default` covers `silent`.

## Remaining risks

1. **Live behaviour of the new code paths.** Encoded TMS paths, bounded timeline reads and next-turn recovery ran only against the fake TMS. The live idempotency hazards (a new key double-books; the same key with a different payload silently replays) are from an earlier revision's live run.
2. **No resident worker on Vercel.** Due writes finish on the next customer turn, on desk polling (throttled to every 20 seconds) and on the cron. The Hobby plan allows one cron run a day. A reminder that falls due while nobody uses the system waits for the next request. A paid plan or an external scheduler calling `/api/cron/tick` with `CRON_SECRET` gives minute-level follow-ups.
3. **Rules tuned on the samples.** 300/300 is agreement on the development set. Unseen phrasing can fall through to a clarifying question or a hand-off to the desk. The acceptance scenarios were written separately from the samples, but by the same team.
4. **Shared operator token.** The desk spans all tenants with one bearer token. Production needs scoped operator identities and expiring customer links.
5. **Evaluator endpoints are public while enabled.** Each conversation uses its own TMS key and a bad key is refused, but conversations accumulate in the database. Disable `ENABLE_EVAL_ENDPOINTS` after the evaluation and apply a retention policy.
6. **City on a moved address.** A corrected address keeps the NDR's original city in the `city` field. A typed city stays inside the first address line, and the read-back shows both. Asking for the city whenever the PIN changes district broke 47 of 55 address replays, so it was not shipped. The courier routes by PIN, but the stored city can be wrong.
7. **Serverless cold starts.** The first request after an idle period connects to Neon and checks the migration head. It can take a few seconds. Migrations run once under an advisory lock.

## Next actions

1. Owner: in the Vercel project `relay-ndr`, connect the GitHub repository (**Settings → Git**) and add `OPS_TOKEN` and `CRON_SECRET` for Production. The evaluator endpoints start without them; the desk needs `OPS_TOKEN` and the daily cron needs either one. The Neon database (Singapore), `RELAY_STOP_ACK` and the other variables already exist.
2. Deploy: merge PR 6 so `main` deploys to production, or deploy the PR branch to production directly.
3. Run `tools/smoke_eval.py --relay <public URL> --tms https://d2fx6o52qv8n2b.cloudfront.net` from outside and record the result in [the verification record](evidence.md).
4. Native-speaker review of Hindi and Tamil copy.

## Resume work

```bash
cd backend
python -m pip install -e ".[dev]"
export RELAY_TEST_DATABASE_URL=postgresql+psycopg://postgres@/relay_test?host=/tmp   # disposable: the fixture drops its schema
ruff check .
pytest
```

To rehearse the Vercel runtime locally, start the fake TMS (`python -m relay.simulators.faketms.server --port 8100`) and, from the repository root, run `uvicorn api.index:app --port 8010` with `VERCEL=1`, `DATABASE_URL`, `RELAY_SECRET_KEY`, `OPS_TOKEN`, `ENABLE_EVAL_ENDPOINTS=true` and `TMS_BASE_URL=http://127.0.0.1:8100`. Then run `python tools/smoke_eval.py --relay http://127.0.0.1:8010 --tms http://127.0.0.1:8100`.

## Operational settings

- Leave `RELAY_POLL_KEY` blank in demo and evaluation deployments. Setting it on a worker enables periodic collection for that tenant. Run one feed poller per tenant. Each page is persisted and deduplicated. There is no external messaging gateway: opening a conversation creates its first message in the web chat.
- The API and worker share a PostgreSQL rolling budget of 30 requests per minute per key. Feed reads stop at 24, reserving six calls for interactive work. One reminder goes out after `RELAY_REMINDER_AFTER_MINUTES` (default 30) of silence. The conversation goes to the desk after a further `RELAY_ESCALATE_AFTER_MINUTES` (default 60).
- The default model mode is `offline-rules`. To enable optional routing suggestions, set `MODEL_MODE=sarvam` and a server-side `SARVAM_API_KEY`. Only words from a fixed vocabulary are passed on ambiguous turns. The model cannot confirm, write or generate customer-facing text.
- Tenant-specific rows in `brand_settings` restrict languages and confirmed actions. Action names are `reattempt`, `prepaid`, `address` and `rto`. With a policy present, an empty action list blocks all four. STOP is always honoured.
- Raw chat text is retained in PostgreSQL. Address drafts and address write payloads are encrypted, as are tenant TMS keys.
- **Check delivery** reads the TMS. The verified percentage uses unique delivered shipments divided by unique shipments with a checked terminal status. A booking alone stays pending. Set `RELAY_TOTAL_COST_INR` only if the cost matches the checked cohort. The desk divides it by confirmed deliveries after NDR. This is an observed cost per delivery, not an estimate of incremental savings.
- Apply `alembic upgrade head` before starting the API and worker with Docker. On Vercel the function migrates itself on cold start. Revision 0004 adds the request window and the customer matching tag. Keep `RELAY_SECRET_KEY` stable: changing it makes stored keys and addresses unreadable.
