# RELAY architecture

## One-paragraph summary

RELAY is a modular monolith: one FastAPI service, one background worker (replaced by request-driven maintenance on Vercel) and one PostgreSQL database. A customer message goes through a language layer that only *extracts* facts (language, date, slot, yes/no, STOP). A deterministic state machine decides what to do, and every consequential action becomes a row in an outbox table *before* anything is sent to the TMS. A worker (or the request itself, on the synchronous evaluator path) sends that row with a fixed idempotency key, and if the answer is lost it checks the shipment timeline before trying again. The desk sees every message, proposal, write attempt and piece of TMS evidence in one timeline.

```mermaid
flowchart LR
  A[Company app: My orders] -->|/api/app + key| API[FastAPI]
  C[Customer chat and evaluation] -->|chat or eval| API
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
| API | `relay/api/app.py`, `relay/api/routes/` | Evaluator contract, desk, health and maintenance endpoints, no request-body echo on errors |
| Customer app | `relay/api/routes/orders.py`, `relay/ops/orders.py`, `relay/web/embed.js` | What an order page shows, the changes a customer confirms there, and the chat inside the company's own page. See [your-app.md](your-app.md) |
| Pages | `relay/api/routes/pages.py`, `relay/web/` | The demo of the customer app (`/`), desk and customer chat. Plain HTML, CSS and JavaScript with self-hosted fonts and GSAP; no third-party requests |
| Serverless | `relay/api/serverless.py`, `relay/db/migrate.py`, `app.py` | Lazy start, safe 503s, migrations under an advisory lock |
| Engine | `relay/conversation/engine.py` | Conversation state machine, confirmation, STOP, takeover, outcome messages |
| Language | `relay/conversation/nlu.py`, `lexicon.py`, `languages.py`, `packs/*.json` | Deterministic extraction in 14 languages. English, Hinglish, Hindi and Tamil live in code; each of the other ten is one JSON pack. What the chat page, notifications and emails say is one file per language in `words/*.json`, read through `phrases.py` |
| Policy | `relay/conversation/policy.py` | Re-attempt window: today to +3 days IST, no Sundays, three slots |
| Replies | `relay/conversation/templates.py` | Every customer-facing sentence, in 14 languages |
| Write-back | `relay/writeback/runner.py` | Outbox execution, leases, retries, reconciliation, escalation |
| Direct changes | `relay/ops/resolve.py` | Lets an operator, or the customer on the order page, book, correct, switch to prepaid or return through the same outbox |
| Live updates | `relay/live/pulse.py`, `updates.py`, `presence.py`, `caretaker.py` | One database reader per process wakes the open pages; read marks and typing; due work on serverless |
| Notifications | `relay/notifications/alerts.py`, `webpush.py`, `mailer.py`, `inbox.py` | Who asked for what, one stored notice per message, phone push and email, limits and opt-out; customers' answers by email |
| Places | `relay/core/place.py`, `relay/conversation/address.py`, `cities.py` | A shared location, map link or DIGIPIN; street, landmark, city and PIN from a sentence in any of the languages |
| TMS | `relay/integrations/tms/client.py` | HTTP client; errors say what is safe to assume |
| Ingestion | `relay/ingestion/poller.py`, `relay/ops/feed.py` | Poll feed to `next_page: null`, dedupe by tenant + NDR id. The worker opens chats as it reads; the desk's **Import** reads the whole feed in short steps and opens a chat only when asked |
| Calls | `relay/conversation/calls.py`, `spoken.py`, `relay/api/routes/calls.py`, `relay/web/call.js`, `ears.js` | When Relay may ring, a call as turns of the same conversation, how a sentence is said aloud, and the ringing and listening in the page |
| Secrets | `relay/core/crypto.py`, `relay/core/tenants.py` | Tenant keys and customer PII encrypted at rest; tenant id = HMAC of key |
| Privacy | `relay/core/privacy.py` | Log redaction filter (defence in depth; we never log text or bodies) |
| Audit | `relay/core/audit.py`, `relay/ops/timeline.py` | Append-only events without PII; desk read model |
| Practice desk | `relay/api/routes/preview.py`, `relay/integrations/tms/sandbox.py`, `relay/ops/practice.py` | A visitor's own test shipments in the TMS sandbox, through the same routes as the company desk. With a sandbox key, the account of that key and the chats the evaluator started in it. While the sandbox takes no new shipments, `relay/simulators/faketms/stored.py` makes them, for these desks only (decision 21) |
| Test doubles | `relay/simulators/faketms/` | Fake TMS with idempotency semantics, fault-injecting transport, standalone server |

## Key decisions (and why, in plain words)

1. **PostgreSQL is the queue.** The outbox row and the customer's confirmation are saved in the same transaction, so a confirmed booking can never be lost or doubled by a crash between "save" and "enqueue". A separate broker (Redis, Kafka) would add a second system that can disagree with the database. Workers claim rows with `SELECT … FOR UPDATE SKIP LOCKED` and a time-limited lease.
2. **One key per confirmed proposal, forever.** The idempotency key is created once, stored with the exact payload, and reused on every retry. A new key exists only when the customer confirms a *different* proposal (new row). The database enforces one action per (tenant, NDR, proposal version, kind) and at most one live re-attempt per NDR.
3. **Unknown is a real state.** Timeouts, dropped connections and 5xx on writes make an action `uncertain`. A worker that dies mid-send leaves `in_flight` with an expiring lease, which also becomes `uncertain`. Before resending we read the shipment timeline. Each write's note carries a per-action reference (`Ref RL-<12 hex>`), and the live TMS echoes the note into the timeline (`detail: "2026-12-22 evening: … Ref RL-…"`), so the entry that proves *our* write is unambiguous. A same-slot entry with someone else's note never counts. Only if a TMS drops notes do we fall back to a same date and slot recorded after our first send; an older identical slot never counts.
4. **Success needs evidence.** The customer is told "booked" only after a 2xx from the TMS (`acknowledged`) or a matching timeline entry (`verified`). Otherwise they get an honest "we're confirming" message, and the desk sees the case.
5. **A model reads what the rules cannot, and may be kind** (`relay/conversation/model.py`, `opening.py`). Local rules read every message first, and a plain one is answered without a model. A message they cannot read goes to the model with every unlisted word hidden, together with one line about where the chat stands (`situation.py`) and the customer's last three messages, hidden the same way. The model picks one meaning from a closed list, with a day and a slot. Relay turns that into a fixed sentence and reads it with the same rules. No sentence says yes or STOP, so confirmation, policy and writes stay local. The model may also offer one sentence that reacts to what the customer told ("I'm sorry to hear that"). `opening.py` shows it only in the language of the chat and only when it names no day, money, delivery, promise or request. Relay's own text follows with every fact. When the rules have read a message that also tells a story, the model is asked for that sentence only, for two seconds at most.
6. **Two model companies behind one function** (`relay/integrations/llm.py`). Groq is asked first because it answers fastest, and Sarvam stands in when Groq is slow, down or over its limit. `LLM_PROVIDER` turns that round, and with one key there is one company. No row is locked while Relay waits, and it waits five seconds at most for both. Whoever refuses rests for a minute, and so does whoever fails three times in a row. With nobody left, the rules answer alone. `/healthz` shows the last 24 hours for each company (`model_24h`).
7. **Pictures and the delivery person come from outside the TMS.** The TMS sends item names and SKUs, but no picture and no courier details. Relay shows the brand's own picture when the brand gives an address with `{sku}` in it, and a plain parcel icon otherwise. Demo orders show catalogue photos marked as sample photos. The desk names the delivery person. Name and number are encrypted, and the number never appears in a message, a notification or a log.
8. **Synchronous evaluator path.** The evaluator expects replies to reflect the write-back, so the request runs the action itself (bounded deadline, virtual time in tests). The worker uses the same runner, so there is one code path for retries.
9. **Tenants by key.** The evaluator passes a TMS key per conversation. Its HMAC is the tenant id, the key is stored encrypted with an expiry, and every TMS call for that conversation uses that key; there is no global fallback.
10. **Live without sockets.** Each open page holds one request (`/updates`, up to 25 seconds) that answers as soon as something it shows has changed, with only the changed parts. It works on Vercel, behind any proxy and after a dropped connection. One reader per process looks for changes, so eighty open chats still use one database connection. A hidden or idle page asks every 10 to 20 seconds instead.
11. **A notice is a row before it is sent.** It is written with the message it announces, then checked again at the last moment: already read, switched off, STOP or already handled means it is not sent. Senders claim it with a lease, so a crash repeats at most one notice and never loses one. Addresses and push endpoints are encrypted at rest, and an email address gets notices only after its owner has entered the code sent to it.
12. **The company's app is trusted to know its customer, and nothing else.** Its server sends a key and a tracking number. Relay cannot check who is signed in there, so the company must. Everything after that is Relay's rule: which changes are possible, the brand's settings, the PIN code, one write with a stored key. A tap in the app, a yes in the chat and a click on the desk end in the same outbox row, and the database allows one live reattempt per failed delivery, so two of them at once book once.
13. **The Copilot reads, and never acts** (`relay/ops/copilot.py`). It picks one of eight fixed reports, and Relay fills it from the desk's own scope. Built-in rules read the question. With a model key, English questions may be classified by a model that sees only listed question words: no names, numbers, shipments or messages.
14. **An answer by email is one more way into the same conversation** (`relay/notifications/inbox.py`). It becomes a customer message with the channel `email` and goes through the same engine, so STOP, takeover and "only a plain yes" hold there too. The reply address proves which chat is meant, the confirmed sender proves who writes. The mail's own id makes a second reading harmless.
15. **An exact place travels inside the landmark.** The TMS has no field for coordinates. Relay turns a position into a DIGIPIN, India Post's public code for a square of about 4 by 4 metres, and appends it to the landmark, which the courier reads. The code is calculated here, after the [published algorithm](https://github.com/INDIAPOST-gov/digipin) (Apache 2.0), and links are never opened. The *address* around a position does need a map: when a customer presses **Use my current location**, `relay/integrations/maps.py` sends the position, and nothing else, to OpenStreetMap's Nominatim, or to a server of your own. With a key, the address forms ask Ola Maps first and OpenStreetMap when Ola has no usable answer. The chat never asks Ola, because its terms keep its data away from AI systems. The street, landmark, city and PIN come back into a form. The house number stays empty, because a map often has the one next door, and the page asks to check the PIN. In a test with seven public places two PIN codes were wrong. The TMS is asked at once whether it serves the PIN, and the customer still confirms the whole address.

16. **An import in steps.** A feed of 2,000 needs 40 requests, and a key has 30 a minute, so no single request can read it all on a serverless host. The desk asks for one step after the other. Each claims the import with a lease, reads pages for a second and a half, stores each page in one statement and keeps the next page with the tenant. The import may use 24 of the 30 requests, and 15 when the account was opened with a key, so a customer or an evaluator on the same key is not held up. If a delivery is settled meanwhile and the rest move up, the last page is read again so none is missed. The clock for "within 30 minutes" and "time to resolve" starts at the import for these rows, because Relay could not have acted before. Deliveries nobody was contacted about are deleted after a day.
17. **A call is the conversation, spoken.** What the customer says becomes text and goes through the same engine as a typed message: one plain yes before a change, STOP at any time, and nothing is called booked before the TMS confirms it. A ring takes the place of the one reminder when a device can ring, and never comes on top of it. A brand can choose the message instead. Relay also rings when the customer writes "call me", and when an operator lets it. A case with the team stays there until the customer picks up, and goes back after a call that settled nothing. Nobody is rung after STOP. Without having asked, nobody is rung before 9 am or after 9 pm, or more than twice a day. If no device rang, the reminder message goes out instead. The speech service listens for the chat's language. Left to guess, it took short Hindi, Tamil and Telugu answers for English. Only when it hears nothing, or Relay can make nothing of the words, does it listen again for any language. A bare yes that only this second listen heard after a silence is not taken: a noise must not book anything, so Relay asks again. An address is always typed, never spoken or read aloud, because speech goes to an outside service. Audio is turned into text and dropped.

18. **Words are prepared before they are needed** (`relay/conversation/warmup.py`). The rules match about 34,000 listed words and phrases in 14 languages. Turning them into search patterns takes seconds on a serverless host, and the first customer of each language used to wait for it. A new process now does it in a background thread right after the start, and gives way to requests meanwhile.
19. **The desk reads every language** (`relay/ops/interpreter.py`). Relay's own message is rendered a second time from the same template in English and stored with it, so that line costs nothing and cannot be wrong. A customer's message is put into English by a model when an operator has the case on screen, once, and is kept. The model sees only words on Relay's own lists: those of the rules, and about 2,200 everyday words about people, feelings and occasions (`relay/ops/talk.py`). A rule that guesses what sounds like a name was tried and dropped: on public lists of Indian names it missed between 18% and 85%. Each other word or number travels as `[1]`, `[2]`, and the answer is shown only when every one of them came back exactly once. A message with a link, an email address or a word that introduces a name or an address stays here, and the desk says so.

    The other way round the operator writes English and the customer reads their own language. Capitalised words inside a sentence, digits and words outside the lists are hidden as well. The other model, if it is available, sees only the translation and puts it back into English, so the operator can judge a message they cannot read. A model that checks its own sentence tends to repeat its own mistake. The answer must be in the customer's script and hold every hidden word exactly once. Nothing is sent without the operator's second press, and the English stays on the desk below the message. A person's own call is **not** translated: people say their address and phone number there, and those must not reach an outside model.

20. **Relay calls first, a person second** (`relay/conversation/calls.py`, `relay/ops/brief.py`, `relay/web/phone.js`). Relay's call takes the place of the one reminder whenever a device can ring. If it settles nothing, the case goes to the desk with a brief built from the record, not by a model: when Relay called and how it ended, the customer's last words, and what is still open. Only then can the operator ring the same customer: `why_not` refuses an operator's call with `relay_first` until a call of Relay's within the last day settled nothing, unless the customer asked for a person or complained, or Relay may not call (its language, two calls already, a case only a person can settle). After a booking it is Relay's turn again. An operator's call is a direct WebRTC connection between the two browsers. The server passes one offer and one answer, encrypted at rest and deleted at the end, and never carries sound, so there is no recording and no cost per minute. The rules are the same as for Relay: nobody is rung after STOP, before 9 am or after 9 pm, or more than five times a day. Ringing takes the case over, so Relay stays silent, and the change agreed on the phone still goes through the one confirmed write on the desk. If the two devices cannot reach each other within 15 seconds, both sides are told. `RELAY_ICE_SERVERS` adds a relay server (TURN) for strict networks.

21. **A booking can be explained** (`relay/ops/proof.py`). Every offer has a version. The offer, the customer's yes and the write all carry it, so the desk can show the exact words that led to one booking, also after a correction. It reads the TMS once more and compares: agreed, sent, recorded, now. No model takes part, and the verdict comes from these comparisons alone. Whether Relay misread the customer is left to a person, because the same rules would only repeat their own reading. A change made in the TMS by somebody else is recognised because it lacks Relay's reference.

## Write lifecycle

```
pending --claim--> in_flight --2xx--> acknowledged --timeline match--> verified
   ^                  |  \--429 / not sent--> pending (retry after)
   |                  |--timeout / 5xx / lost lease--> uncertain
   |                  \--4xx--> failed (desk)
uncertain --timeline match--> verified
uncertain --no match--> resend same key+payload --> acknowledged | uncertain
any unsettled + max attempts --> escalated (desk, with evidence)
acknowledged + 8 timeline reads without a match --> escalated (desk; customer already told)
uncertain + 8 failed timeline reads --> escalated (desk; never resent blind)
pending + STOP --> cancelled
```

## Conversation lifecycle

`opened → collecting → awaiting_confirmation → booking → resolved`, plus `escalated` (desk owns it) and `opted_out` (STOP: suppress, cancel unsent writes, record the opt-out in the TMS, never message again). Any change of date or slot creates proposal version n+1 and needs a fresh "yes". A yes counts only when Relay's last message named that exact change, and only when the whole reply is a yes (`relay/conversation/consent.py`): every word must be agreement, politeness or the change itself. Any other word, known or not, means nothing is written and Relay asks again. After a corrected address or a switch to prepaid, the customer can go on to choose a time, and either change can also follow a booking. A second time, address or payment change goes to the desk, not to a second automatic write.

An escalated case ends in one of three ways: the operator makes the change (`booking → resolved`), marks it done, or hands it back (`collecting`, with the old proposal withdrawn). A finished case comes back to the desk if the customer asks for something new. Thanks or "ok" gets the same outcome again, only when its write is settled.

Relay hands a chat over when the customer asks for a person, complains, or stays unclear three times. While the team has the case, every further message is still answered: Relay says that the team has it and will reply, and adds what the shipment itself shows, but it changes nothing. It goes on by itself (`conversation.taken_back`) in two cases, because nobody asked for a person: the customer had not replied to the reminder and now writes, or Relay had not understood and the customer now says that they want the parcel or names a day. Only STOP, a takeover and an answer from a person keep Relay quiet. A note such as "leave it with security" is kept as an event for the desk and changes nothing else.

## Two ways to run the same code

| | Local / container | Vercel (serverless) |
|---|---|---|
| Entry | `uvicorn relay.api.app:create_app --factory` | `app.py` → `relay.api.serverless:app` (lazy start, JSON 503 on bad config) |
| Migrations | `alembic upgrade head` as a release step | Applied on cold start under `pg_advisory_xact_lock`, using `DATABASE_URL_UNPOOLED` |
| Database pool | 10 + 10 connections | 3 + 7, recycled every 5 minutes, no server-side prepared statements (works through PgBouncer/Neon pooling) |
| Due writes and reminders | `python -m relay.worker` loop | Start of each customer turn (that conversation's unconfirmed writes), while any chat or desk is open (every two seconds per instance), `/api/cron/tick` (Vercel Cron daily, or any pinger with `OPS_TOKEN`) |
| TMS default | Local fake TMS | Challenge sandbox |

Every path claims work through the same leased `SELECT … FOR UPDATE SKIP LOCKED` query, so a cron tick, an open page and a customer turn running at once still send each write once. Timeline reads for verification and reconciliation back off on their own counter. After eight reads (about 5 to 10 minutes of growing backoff) the action goes to the desk with its evidence instead of polling the tenant's 30-requests-per-minute budget forever.

## Not built

Webhook intake (`ndr.created`), outbound WhatsApp, calls over the phone network, scoped operator identities and expiring customer links, and a React build of the desk (the pages are plain HTML, CSS and JavaScript without a build step). See `docs/status.md`.

21. **The demo does not depend on the sandbox being up** (`relay/simulators/faketms/stored.py`). On 26 December the sandbox answered HTTP 500 to every write while reads still worked, and a new visitor could not open the demo. A shipment the sandbox refuses is now made in Relay's own test TMS: the same fake TMS the tests use, with its state in one Postgres row for each demo account, because serverless instances share no memory. It is chosen by the shipment number (`RLT…`) and only for demo accounts. The evaluator's key and a company's TMS always reach the TMS itself, and there Relay keeps saying "we're confirming this" until the TMS answers. The desk names the test TMS on the case, in the message after creating a shipment and in the figures. The next shipment is tried in the sandbox again, and the account moves there without losing its cases.

## Live TMS findings that shaped the design (sandbox, 2026-12-21)

- A retry with a **new** Idempotency-Key is accepted and books a second re-attempt. Keys are therefore created once, stored with the action, and reused on every retry.
- The **same** key with a **different** payload is not rejected: the TMS replays the original response and ignores the new payload. A changed slot is therefore always a new proposal, a new action row and a new key; a stored payload is never edited.
- Re-attempt success is HTTP 200 with the shipment view (`next_attempt`); a replay carries `Idempotent-Replay: true`.
- After opt-out, a re-attempt is refused with 409 `OPTED_OUT`, which the runner treats as permanent (no retry, desk notified).
- Same-day bookings: today is offered only while a slot still starts at least one hour from now (assumed windows 09–12, 12–16, 16–20 IST), and the check runs again at "yes".
