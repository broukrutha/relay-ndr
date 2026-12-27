# Relay engineering guide

[System diagram](../ARCHITECTURE.md#diagram) · [Data model](../ARCHITECTURE.md#data-model) · [Trade-offs](../ARCHITECTURE.md#trade-offs) · [Evaluator API](../README.md#evaluator-api) · [Decision record](decisions.md)

Use this guide to trace a case in the code. Start with the [shipment example](../ARCHITECTURE.md#follow-one-shipment) for the customer’s view.

## Modules

| Question | Start here | What to look for |
| --- | --- | --- |
| How does a report arrive? | [Worker](../backend/relay/worker.py), [poller](../backend/relay/ingestion/poller.py), [desk import](../backend/relay/ops/feed.py) | Page through open NDRs, save progress and ignore repeated reports. |
| How does a chat start? | [Evaluator routes](../backend/relay/api/routes/eval.py), [conversation engine](../backend/relay/conversation/engine.py) | `start_conversation` finds the latest open attempt for the AWB. `open_case` opens or reuses its conversation. |
| What did the customer mean? | [Parser](../backend/relay/conversation/nlu.py), [intent rules](../backend/relay/conversation/intents.py), [language packs](../backend/relay/conversation/packs) | Extract language, date, time, corrections and negative wording. |
| Can Relay act? | [Consent](../backend/relay/conversation/consent.py), [booking policy](../backend/relay/conversation/policy.py), [address parser](../backend/relay/conversation/address.py) | Validate the exact proposal, delivery window and address. STOP takes priority. |
| Who sends the change? | [Write runner](../backend/relay/writeback/runner.py), [TMS client](../backend/relay/integrations/tms/client.py) | Claim one action, check the shipment, send the saved request and record evidence. |
| Can a person help? | [Desk API](../backend/relay/api/routes/ops.py), [operator actions](../backend/relay/ops/resolve.py), [booking proof](../backend/relay/ops/proof.py) | Take over, compare the agreement to the TMS and record the operator’s decision. |
| How does the screen update? | [Pages](../backend/relay/web), [live updates](../backend/relay/live/updates.py), [timeline](../backend/relay/ops/timeline.py) | The page holds a request open until data changes or the wait ends. It then asks again. |
| How are outcomes counted? | [Metrics](../backend/relay/ops/metrics.py), [delivery checks](../backend/relay/ops/outcomes.py) | Separate replies, resolved cases, confirmed bookings and final deliveries. |
| Where is the evidence? | [Models](../backend/relay/db/models.py), [audit events](../backend/relay/core/audit.py), [integration tests](../backend/tests/integration) | Look up the NDR, conversation and action IDs. Avoid copying customer text into logs. |

## Three ways a case starts

1. **Worker polling.** With `RELAY_POLL_KEY` configured, the worker reads the account’s feed and opens chats. A page contains up to 50 reports. Follow `next_page` until it is null.
2. **Desk import.** **Import** saves the next page with the account so an interrupted import can continue. Importing alone contacts nobody. Operators can start chats from the list, up to 20 at a time.
3. **Evaluator lookup.** The caller supplies `awb` and `tms_api_key`. Relay uses this key to read the open NDR and for subsequent TMS requests on the conversation. The [tenant helper](../backend/relay/core/tenants.py) stores the key encrypted with an expiry.

### Demo isolation

The [practice desk](../backend/relay/ops/practice.py) associates the browser with a demo account. An unavailable sandbox can cause these shipments to use the [stored simulator](../backend/relay/simulators/faketms/stored.py). New simulated numbers start with `RLT`. An existing demo shipment can keep its number when moved to the simulator, so check the desk’s source label and history.

The evaluator and the account desk using a supplied sandbox key stay on their configured TMS. The demo’s lost-reply checkbox exercises the simulated path. See [hosted sandbox checks](evidence.md#recovery-checks-26-december-2026) for separate evidence.

## Conversation lifecycle

| State or event | What happens next |
| --- | --- |
| `collecting` | Ask for the missing part of the request. An address needs a street, landmark, city and serviceable PIN. |
| `awaiting_confirmation` | Read back the current proposal. A correction replaces it. A qualified yes, such as “yes, if the price drops,” cannot authorize a booking. |
| `booking` | Save the confirmed action in PostgreSQL and let the runner handle the TMS call. The same write path handles [order-page actions](../backend/relay/ops/orders.py) and operator decisions. |
| `resolved` | Show the result. A customer who corrected an address can still ask for a new time. Delivery is tracked separately. |
| `escalated` | Show the reason to the team. A human takeover pauses the bot. A customer who returns after silence may resume if a person has not taken over. |
| `opted_out` | Suppress messages, cancel unsent changes and record the opt-out. An earlier uncertain booking can be checked without resending it. |

**Two requests in one sentence.** “I’ll pay online, bring it tomorrow evening” creates two decisions. [The draft](../backend/relay/conversation/wishes.py) keeps the second request while Relay confirms the first. Each change has its own proposal version, confirmation and action. When the next request comes up, Relay checks the date again.

**Time rules.** Re-attempts can be today through three days ahead in India, excluding Sundays. The pilot assumes morning 09:00–12:00, afternoon 12:00–16:00 and evening 16:00–20:00 IST. Same-day slots need at least one hour of lead time. The runner checks again immediately before sending. A confirmed booking can become `lapsed` when its window has ended and the customer comes back. A new booking needs fresh consent.

## Write lifecycle

The engine saves the confirmation, payload and idempotency key together. A runner selects a due row with `FOR UPDATE SKIP LOCKED`. It records a time-limited claim, called a lease, then commits before contacting the TMS. Other workers can process unrelated actions while this one waits.

| Action state | Meaning | Safe next step |
| --- | --- | --- |
| `pending` | Saved and waiting, or rate-limited before processing | Wait for the retry deadline. A withdrawn, unsent booking can be cancelled. |
| `in_flight` | A runner owns the dispatch | Respect its lease. An expired lease leaves the outcome uncertain. |
| `uncertain` | The request may have reached the courier | Read the current shipment and timeline before considering another booking. |
| `acknowledged` | The TMS accepted the change | Tell the customer the accepted result. Continue verification where needed. |
| `verified` | The stored evidence confirms the change | Keep the receipt and update the timeline. |
| `cancelled`, `failed` or `lapsed` | The action should no longer run | Preserve the record. Clarify, escalate or request new consent as appropriate. |

Escalation is a separate flag. A case can be both uncertain and waiting for an operator. The runner limits dispatch attempts and uses a separate limit of eight checks for repeated verification or reconciliation failures.

### Evidence after a lost response

| Change | Evidence to look for |
| --- | --- |
| Re-attempt | A matching `Ref RL-…` in the timeline. Respect an existing matching booking even when its author cannot be proved. Hold conflicting visits for review. |
| Address | Compare the full normalized address and the timing of the address update. A PIN shared by several streets cannot identify the customer’s building. |
| Prepaid | Check the payment state and link event. A link issued by the TMS is not proof of payment. |
| Return or STOP | Check the shipment’s terminal or opt-out state. Never resume customer messages after STOP. |

On an eligible retry the runner reuses the exact saved payload and key. In sandbox checks, the same key with a changed payload replayed the earlier answer, while a fresh key could create a second visit. That is why a correction requires a new proposal. See [lost-answer tests](../backend/tests/integration/test_lost_answers.py) and [withdrawal tests](../backend/tests/integration/test_submission_review.py).

### Rate limits and response deadlines

[Request budgeting](../backend/relay/bootstrap.py) uses a database row shared across the account. It allows 30 requests per rolling minute per key. Background reads use a smaller share to leave capacity for customers. A 429 pauses the account for `Retry-After`. Transient reads retry with backoff. A write timeout or server error may represent a successful change.

The evaluator waits up to 45 seconds for an unknown write result and allows up to 61 seconds for a known rate-limit wait by default. Pending dispatches return HTTP 503 with `Retry-After`. Retry on the same conversation. Background verification can continue after an acknowledged result.

## Privacy and optional services

- **Text.** The [model helper](../backend/relay/conversation/model.py) masks sensitive text and restricts suggestions. [Templates](../backend/relay/conversation/templates.py) supply the final words. [Log filters](../backend/relay/core/privacy.py) provide another layer of protection. See the [AI usage log](ai-usage.md).
- **Voice.** [In-app calls](../backend/relay/conversation/calls.py) use the same conversation. The operator can call through WebRTC when policy allows. Browser connectivity can require a TURN relay. There is no telephone dialer.
- **Location.** A [location code](../backend/relay/core/place.py) can travel in the landmark because the TMS has no coordinate field. [Map lookup](../backend/relay/integrations/maps.py) is optional. See [map configuration](deploy-vercel.md#use-my-current-location).
- **Notifications.** [Alerts](../backend/relay/notifications/alerts.py) check subscriptions and whether the message was read. [Email replies](../backend/relay/notifications/inbox.py) enter the same conversation after sender checks. Live mailbox delivery still needs verification.
- **Staff access.** The desk uses a shared credential. A brand override records a name and reason. Named accounts and expiring customer links remain rollout requirements.

## Two ways to run the same code

| | Local Compose | Vercel |
| --- | --- | --- |
| Entry | [Demo API](../backend/relay/api/app.py) and [worker](../backend/relay/worker.py) | [HTTP entry](../app.py), [lazy startup](../backend/relay/api/serverless.py) and [subscriber](../relay_jobs.py) |
| Migrations | `migrate` runs before the app and worker | [Migration lock](../backend/relay/db/migrate.py) coordinates cold starts |
| Due work | Worker handles retries, reminders, notifications, calls and results | [Delayed wake-ups](../backend/relay/ops/wakeups.py), active pages and scheduled maintenance. A page’s request ends only after the [pass beside it](../backend/relay/live/caretaker.py), because Vercel then pauses the machine. |
| Feed | Simulated TMS, optional polling key | Sandbox import on request. Continuous polling needs a separate worker. |

The queue message contains only a time bucket. PostgreSQL owns the deadlines. A delayed or repeated message checks what is still due, so a reminder can be cancelled by a reply or takeover. Check [background health](../backend/relay/ops/background.py) and the [operations runbook](runbook.md#idle-maintenance) if work falls behind.

## Not built

Direct WhatsApp delivery, calls to telephone numbers, webhook ingestion and payment collection are outside this pilot. See the [scope and rollout plan](discovery.md).
