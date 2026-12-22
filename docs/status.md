# Relay status

Updated 23 December 2026. [Product page](https://relay-ndr.vercel.app/) · [Health](https://relay-ndr.vercel.app/healthz)

## Verification

On the current branch, against PostgreSQL 16:

- **Suite:** 1,901 passed, 1 skipped (the private replay, run separately). `ruff check .` clean.
- **Acceptance:** 120 / 120 scenarios (30 each in English, Hinglish, Hindi and Tamil), and the same 30 in each of the ten newer languages, 300 / 300.
- **Private replay:** 300 / 300 (en 94, Hinglish 88, Hindi 69, Tamil 49). Aggregate counts only.
- **Order independence:** 100 full runs in random order on `d63c7f7`, each 601 passed and 1 skipped.
- **Pages:** checked in Chromium at 1440 px and 390 px with no page errors. Animations use only transform and opacity. The page's own work took about 0.5 ms per frame with no layout, against a budget of 8.3 ms at 120 Hz. This was measured in a container, not on a 120 Hz screen.
- **Live TMS sandbox:** 9 / 9 scenarios on 22 Dec 2026, 18:37 UTC, with `tools/live_sandbox_check.py`. The run before it, at 18:35 UTC, passed 8 / 9: a sandbox 5xx delayed Relay's follow-up read, so one correct booking was still `acknowledged` rather than `verified` when the tool looked. Every scenario used a fresh sandbox tenant and its own synthetic NDR:
  - one booking, with no second send on a repeated "yes";
  - a lost response found in the live timeline and not resent;
  - address correction, and an invalid PIN refused before any write;
  - switch to prepaid and return to origin;
  - STOP recorded at the TMS, then silence;
  - a shipment returned, or opted out, elsewhere between the proposal and the "yes": no write sent.
- **Conversation fuzzing:** `tests/integration/test_fuzz.py` drives random multilingual customers through the shared engine against the fake TMS with injected faults, crashes, takeovers, clock jumps and shipments changed elsewhere, and checks safety invariants after every run. The first four rounds ran 3,400 conversations. The first two rounds found defects 2 to 6 below, all fixed with regression tests. The third round, on `d63c7f7`, was clean: 1,000 conversations of 12 turns and 300 of 25 turns. The fourth, on `d0deb30`, added resent messages and was clean: 200 conversations. The latest, with all 14 languages, was clean: 300 conversations of 14 turns.

Defects found and fixed on this branch, each with a test that fails without the fix:

1. Writes were sent without reading the shipment first. The live sandbox accepts a re-attempt after `RTO_CONFIRMED` and reopens the shipment. Every write now reads the shipment and stops if it has been delivered, returned or opted out (`test_stale_state.py`).
2. A card number typed at the house-number step became the address line, was echoed back and would have reached the TMS. Card numbers, CVV, OTP, UPI/ATM PIN and expiry digits are now masked before a message is stored or parsed.
3. A phone number and complaint sentences, then payment and timing talk sent during address collection, were kept as the street. Such parts are now dropped unless they carry street or house words.
4. A yes inside another request ("yes yes yes book all slots") confirmed a return or a payment switch. These now need a plain yes. Later fuzzing found the same fault in "Oh yes, where can I get good biryani", which booked the open slot in every language. A yes beside an unrelated question now asks again.
5. STOP sent after a worker crash got a late "booked" reply. After STOP, a write whose result is unknown was eligible for a resend. STOP is now handled first; unknown writes are looked up but never resent, and unsent ones are cancelled.
6. A returned shipment dropped out of the rescue denominator (1 delivered of 2 read as 100%).
7. A customer message sent again after its reply was lost was processed twice. The private chat now sends a ref with each message and reuses it for a resend, so the server stores and handles it once (`test_resend.py`). The evaluator routes are unchanged.
8. After a rollback, an older build met a schema revision it did not know and answered every request with a 503. It now leaves a newer schema alone and serves. [Rolling back](deploy-vercel.md#rolling-back) covers builds from before this change.

Also on this branch:

- Relay holds the whole conversation in ten more languages: Assamese, Bengali, Gujarati, Kannada, Malayalam, Marathi, Odia, Punjabi, Telugu and Urdu. Each is one JSON pack under `relay/conversation/packs/`. A message in any other script gets one fixed notice in that language and goes to a person.
- New product page (`/`), practice desk (`/desk`), private desk (`/ops`) and customer chat, all with native fonts for every language.
- Brand settings on the desk change behaviour: actions, languages, the name customers see, the reminder delay and night-time quiet hours.
- The desk shows write-back and safety counters from recorded events.
- One transient TMS error on the PIN check no longer costs the customer a turn.

See [the verification record](evidence.md) for commands, the rubric map and earlier results.

## Remaining checks

| Item | Why | What closes it |
| --- | --- | --- |
| Public deployment of this branch | Vercel builds production from `main`. These commits reach it only after merge. The deployed app was last verified on `286fa86`. | Merge, then run `tools/smoke_eval.py` against the production URL and check `/healthz` reports revision 0006 |
| Docker image build | No Docker daemon in this environment | `docker compose build` on a machine with Docker |
| Native-language wording | No native-speaker review in any language except English | Review `relay/conversation/templates.py`, `lexicon.py`, `stop_words.py` and `packs/*.json` |
| Live model (Sarvam) | No key used; default mode is offline rules | Set `MODEL_MODE=sarvam` and `SARVAM_API_KEY`, then re-run the replay |
| Live Sarvam speech | Speech routes ran only against an offline fake. The model names (`saaras:v4`, `bulbul:v3`) come from Sarvam's published SDK | Set `RELAY_SARVAM_SPEECH=true` with a key, record a Hindi and a Tamil note in a private chat and press Listen |

## Decision: STOP acknowledgement

The brief says to go silent after STOP. The sample conversations expect one short confirmation. `RELAY_STOP_ACK` controls this:

- `silent` (default) sends nothing after STOP.
- `confirm_once` sends exactly one confirmation in the customer's language, and never during a human takeover.

Either way Relay stops messaging at once, cancels unsent writes and waits for the TMS opt-out write (up to `EVAL_WRITE_DEADLINE_S`) before it answers. Nothing is sent after that.

**Decided 2026-12-22:** the owner chose `confirm_once`. It is set as `RELAY_STOP_ACK` for Vercel Production, so the evaluator receives one confirmation after STOP and empty `messages` arrays after that. Local runs keep `silent` as the default. `test_confirm_once_acknowledges_exactly_once` (English and Hindi) and the acceptance suite cover `confirm_once`; `test_stop_is_silent_by_default` covers `silent`.

## Remaining risks

1. **No resident worker on Vercel.** Due writes finish on the next customer turn, on desk polling (throttled to every 20 seconds) and on the cron. The Hobby plan allows one cron run a day. A reminder that falls due while nobody uses the system waits for the next request. A paid plan or an external scheduler calling `/api/cron/tick` with `CRON_SECRET` gives minute-level follow-ups.
2. **Rules tuned on the samples.** 300/300 is agreement on the development set. On messages written separately and scored once before any tuning, the parser read 418 of 470 correctly in the ten newer languages (89%), and between 78 and 86 of 100 in English, Hinglish, Hindi and Tamil. Unseen phrasing usually ends in a clarifying question or a hand-off to the desk.
3. **Shared operator token.** The desk spans all tenants with one bearer token, and that token also changes brand settings. Changes are logged by brand, not by person. Production needs named operator identities and expiring customer links.
4. **Evaluator endpoints are public while enabled.** Each conversation uses its own TMS key and a bad key is refused, but conversations accumulate in the database. Disable `ENABLE_EVAL_ENDPOINTS` after the evaluation and apply a retention policy.
5. **City on a moved address.** A corrected address keeps the NDR's original city in the `city` field. A typed city stays inside the first address line, and the read-back shows both. Asking for the city whenever the PIN changes district broke 47 of 55 address replays, so it was not shipped. The courier routes by PIN, but the stored city can be wrong.
6. **Languages typed in Latin letters.** The newer packs cover common romanised words only. Rarer spellings usually end in a clarifying question.
7. **Contact-level STOP.** STOP cancels Relay's unsent writes in every conversation of the same contact, but records the TMS opt-out only on the current AWB.
8. **Quiet hours cover timer reminders only.** The evaluator's empty message (silence) still gets its reminder at once, so the evaluator contract does not change.
9. **Serverless cold starts.** The first request after an idle period connects to Neon and checks the migration head. It can take a few seconds. Migrations run once under an advisory lock.

## Next actions

1. Open the pull request from `broukrutha/calling-agent-speech`, review and merge. After the production deploy, check `/healthz` and run `tools/smoke_eval.py` against the production URL.
2. Configure a private `OPS_TOKEN` if operators need the cross-tenant desk and brand settings. The public demo needs no login. Production already has a separate cron secret.
3. Have native speakers review the wording, starting with the languages your customers use most.

## Resume work

```bash
cd backend
python -m pip install -e ".[dev]"
export RELAY_TEST_DATABASE_URL=postgresql+psycopg://postgres@/relay_test?host=/tmp   # disposable: the fixture drops its schema
ruff check .
pytest
```

To rehearse the Vercel runtime locally, start the fake TMS (`python -m relay.simulators.faketms.server --port 8100`) and, from the repository root, run `uvicorn app:app --port 8010` with `VERCEL=1`, `DATABASE_URL`, `RELAY_SECRET_KEY`, `OPS_TOKEN`, `ENABLE_EVAL_ENDPOINTS=true` and `TMS_BASE_URL=http://127.0.0.1:8100`. Then run `python tools/smoke_eval.py --relay http://127.0.0.1:8010 --tms http://127.0.0.1:8100`.

## Operational settings

- Leave `RELAY_POLL_KEY` blank in demo and evaluation deployments. Setting it on a worker enables periodic collection for that tenant. Run one feed poller per tenant. Each page is persisted and deduplicated. There is no external messaging gateway: opening a conversation creates its first message in the web chat.
- The API and worker share a PostgreSQL rolling budget of 30 requests per minute per key. Feed reads stop at 24, reserving six calls for interactive work. One reminder goes out after `RELAY_REMINDER_AFTER_MINUTES` (default 30) of silence. The conversation goes to the desk after a further `RELAY_ESCALATE_AFTER_MINUTES` (default 60).
- The default model mode is `offline-rules`. To enable optional routing suggestions, set `MODEL_MODE=sarvam` and a server-side `SARVAM_API_KEY`. Only words from a fixed vocabulary are passed on ambiguous turns. The model cannot confirm, write or generate customer-facing text.
- **Brand settings** (desk → Brand settings, or `GET/PUT/DELETE /api/ops/brands/{brand}` with the operations token) apply to every tenant, one row per brand. A tenant's own row still wins. They set:
  - the actions Relay may take (`reattempt`, `address`, `prepaid`, `rto`) and the languages it may act in. Anything switched off goes to the desk, and STOP always works;
  - the name customers see in the opening message (letters, digits and simple punctuation only);
  - the reminder delay;
  - quiet hours in IST. Reminders due inside them wait until they end. Equal start and end hours turn them off.
- Raw chat text is retained in PostgreSQL. Address drafts and address write payloads are encrypted, as are tenant TMS keys.
- **Check delivery** reads the TMS. The verified percentage uses unique delivered shipments divided by unique shipments with a checked terminal status. A booking alone stays pending. Set `RELAY_TOTAL_COST_INR` only if the cost matches the checked cohort. The desk divides it by confirmed deliveries after NDR. This is an observed cost per delivery, not an estimate of incremental savings.
- Apply `alembic upgrade head` before starting the API and worker with Docker. On Vercel the function migrates itself on cold start. Revision 0004 adds the request window and the customer matching tag. Revision 0005 allows one platform-wide settings row per brand. Revision 0006 lets a resent customer message be recognised. Keep `RELAY_SECRET_KEY` stable: changing it makes stored keys and addresses unreadable.
