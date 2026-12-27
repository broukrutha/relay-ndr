# Dellivery Relay

**Relay helps customers fix a missed delivery in their own language.** It reads the courier’s failure report, asks for the missing details and sends the confirmed change to the transport management system (TMS). Operators can see the conversation and take over.

**[Understand Relay in one minute](docs/relay-walkthrough.md)** · [Download the interactive slides](https://github.com/broukrutha/relay-ndr/raw/refs/heads/main/docs/Relay-Dellivery.html) (save the HTML file and open it in a browser)

[Open customer app](https://relay-ndr.vercel.app/) · [Open operations desk](https://relay-ndr.vercel.app/desk) · [Guided demo](https://relay-ndr.vercel.app/guide) · [Service health](https://relay-ndr.vercel.app/healthz)

[Try it](#try-it-in-two-minutes) · [Feature status](#feature-status) · [Setup](#setup) · [Evaluator API](#evaluator-api) · [Results](#accuracy-and-cost) · [AI usage log](#ai-usage-log) · [Architecture](ARCHITECTURE.md)

## Try it in two minutes

Open the app and the desk in **two tabs of the same browser profile**. Use fictional details. The public demo needs no login.

1. In **My orders**, open the missed delivery and choose **Chat with us**. For a new case, choose **Add a test order** and select a missed contact.
2. Ask for a morning slot on an available day. Before confirming, type `subah nahi, shaam ko` (evening instead of morning). Check that Relay reads back the revised date and time.
3. Reply `haan` (yes). On the desk, open that shipment and choose **How it was booked**. Compare what the customer agreed to with what the TMS recorded.
4. On a fresh case, choose **Take over**. Send a customer message and reply from the desk. Choose **Hand back to Relay** to resume automated replies.

**Try a lost reply.** On the desk, select **New test shipment** and tick **Lose the TMS's reply to the first change**. Confirm a slot, then repeat the confirmation. The shipment timeline should show one booking. This exercise uses Relay’s simulator.

<details>
<summary>See the customer and operator screens</summary>

<p>
  <img src="docs/orders.jpg" width="230" alt="My orders showing a missed delivery" />
  <img src="docs/order.jpg" width="230" alt="Available delivery dates and time slots" />
  <img src="docs/chat.jpg" width="230" alt="Chat attached to the missed order" />
</p>

![Operations desk with the case list, conversation and shipment history](docs/desk.jpg)

</details>

## Test logins

| Where | Access |
| --- | --- |
| [Customer app](https://relay-ndr.vercel.app/) and [demo desk](https://relay-ndr.vercel.app/desk) | No credentials. Each browser profile gets its own demo cases. |
| [Desk for evaluator shipments](https://relay-ndr.vercel.app/desk?account) | Use the same sandbox key used to start those conversations. |
| Private staff desk at `/ops?staff=1` | Requires the deployment’s `OPS_TOKEN`. Keep it private. |

The public demo can use a test TMS if the sandbox is unavailable. The desk identifies these cases. Evaluator requests always use the configured TMS and the caller’s key.

## Why missed deliveries matter

About 18% of cash-on-delivery orders fail on the first attempt. A return to origin (RTO) costs the brand ₹150–₹200. Of the 2,000 non-delivery reports (NDRs) in the pilot, **1,219 involved a missed contact or an address issue**. The [discovery note](docs/discovery.md) explains the existing call process and the pilot targets.

## Feature status

| Requirement | Status | How to check it |
| --- | --- | --- |
| M1 · Discovery | Documented | [Users, scope, risks and metrics](docs/discovery.md) |
| M2 · TMS integration | Implemented | **Import** pages through the feed. The [client](backend/relay/integrations/tms/client.py) retries transient errors and shares a 30-request-per-minute limit per key. |
| M3 · Conversation | Implemented | Try missed contact, wrong address, later delivery, refusal or cash unavailable. If the customer stays silent, Relay sends one reminder, then alerts the desk. |
| M4 · Write-back | Implemented | Check the timeline for a re-attempt, corrected address, prepaid link, return or opt-out. [How retries work](ARCHITECTURE.md#what-if-the-tms-loses-the-reply) |
| M5 · Operations | Implemented | Filter cases, take over a chat and inspect contacted, resolved, rescued percentage and median resolution time. |
| M6 · Safety | Implemented | `STOP` opts out immediately. Relay masks personal details in model prompts and logs. It cannot offer refunds or discounts. |
| G1 · Evaluation | Implemented | [Replay the samples](docs/local-demo.md#replay-the-pilot) and inspect the cost estimate under **Pilot targets**. |
| G2 · Brand settings | Implemented | Change tone, languages, permitted actions and reminder timing in **Brand settings**. |
| Bonus · PIN and language | Implemented | Check a six-digit PIN against TMS serviceability. Try Hindi or Tamil script. The chat supports 14 languages including Hinglish. |
| Bonus · Voice | In-app | **Start AI call** rings an open browser. A voice reminder replaces the text reminder. Calls do not use the telephone network. |

The customer channel is a WhatsApp-style web chat. Direct WhatsApp delivery and payment collection are outside this pilot. The TMS issues the payment link.

## Setup

Use Docker with Compose 2.24 or newer. Run these commands from a terminal.

```sh
git clone https://github.com/broukrutha/relay-ndr.git
cd relay-ndr
docker compose up --build -d
docker compose ps
```

Wait for [local health](http://localhost:8000/healthz) to report `status` and `database` as `ok`. Open the [local app](http://localhost:8000/) and [local desk](http://localhost:8000/desk). Compose starts PostgreSQL, a simulated TMS, the API and a worker. It supplies demo defaults, so the first run needs no `.env` or external keys.

**Configuration.** See [.env.example](.env.example) for every setting. Keep real values out of Git.

| Setting | When to use it |
| --- | --- |
| `DATABASE_URL`, `RELAY_SECRET_KEY` | Supply a PostgreSQL connection and a stable random secret for a hosted deployment. |
| `TMS_BASE_URL` | Compose uses the simulator. Vercel defaults to the challenge sandbox. |
| `ENABLE_EVAL_ENDPOINTS` | Set to `true` for judging. The application default is off. Compose enables it unless overridden. |
| `MODEL_MODE` | Defaults to `offline-rules`. For optional AI support use `ai` and configure `GROQ_API_KEY` or `SARVAM_API_KEY`. |

[Local tests and troubleshooting](docs/local-demo.md) · [Deploy on Vercel](docs/deploy-vercel.md) · [Connect an existing order page](docs/your-app.md)

## Evaluator API

Send JSON to the [live base URL](https://relay-ndr.vercel.app/) or your own instance. Use the shipment’s tracking number (`awb`) and the sandbox key for its account. Replace `{id}` with the returned `conversation_id`.

| Route | Request body | Success response |
| --- | --- | --- |
| `POST /api/eval/conversations` | `{"awb":"...","tms_api_key":"..."}` | `{"conversation_id":"...","messages":[{"text":"..."}]}` |
| `POST /api/eval/conversations/{id}/messages` | `{"text":"..."}` | `{"messages":[{"text":"..."}]}` |

The second route waits for the turn’s write-back. If a dispatch is still pending after the wait, expect HTTP 503 with `Retry-After`. Retry that turn on the **same conversation**. After `STOP` or during a takeover, `{"messages":[]}` means Relay stayed silent. An empty customer `text` simulates no reply.

[Route definitions](backend/relay/api/routes/eval.py) · [Verify one booking locally](docs/local-demo.md#verify-one-booking)

## Accuracy and cost

| Check | Recorded result | Interpretation |
| --- | --- | --- |
| Labelled pilot chats | 300/300 | Development set with 130 distinct customer message sequences. |
| Same chats with lost replies | 300/300 | The simulator dropped 224 successful write responses. |
| New wording, first run | 173/208, 46/52 and 63/71 | Before tuning on each set. Combined requests went from 2/40 to 40/40 on the same examples after fixes. [See the breakdown](docs/evidence.md#371-chats-in-wording-relay-was-not-built-for-run-on-2026-12-26). |
| Estimated cost per rescue | ₹12.99 | The [updated replay](docs/runbook.md#cost-model) recorded 909 messages and 125 handoffs. It assumes three minutes per handoff and 70% success across 97 bookings. |

The desk counts a rescue only after the TMS reports delivery. A booking alone is still pending. See the [test evidence](docs/evidence.md#submission-checks), [cost calculation](docs/runbook.md#cost-model) and [change history](docs/status.md).

## AI usage log

**In Relay.** Local rules handle consent, STOP and delivery policy. For unclear wording, a configured model can suggest an intent or select an approved opening. The application validates the result. The model has no TMS credentials or write access. Optional speech and translation help customers and operators communicate.

**During development.** AI coding assistants wrote most of the code, tests and documentation. The author chose the scope, tried the flows on a phone, decided what had to change and merged it.

| 2026 | Work assisted by AI | How it was checked |
| --- | --- | --- |
| 21 Dec | Read the brief, profile the pilot locally, build the first TMS client and conversation flow. | Compare feed counts and inspect the sandbox timeline. |
| 22 Dec | Extend the language rules, add desk actions, generate varied test chats. | Exercise customer and operator changes against the sandbox. |
| 23 Dec | Add live updates, notifications, model fallback, speech privacy checks, delivery tracking and the public demo. | Review the brief against the code and check each action’s permissions. |
| 24 Dec | Build the order page, in-app calls, NDR import and the rescue cost estimate. | Play 32 synthetic customers through the evaluator routes. |
| 25 Dec | Refine the mobile flow, courier notes, location lookup, operator translation and booking evidence. | Compare the chat, the confirmed proposal and the TMS result. Investigate a call that failed on “Hello”. |
| 26 Dec | Audit stale attempts, opt-outs, lost responses, combined requests and the simulator fallback. | Score new wording before tuning. Exercise conflicting bookings, concurrent writes and delayed replies. |
| 27 Dec | Review qualified confirmations, another delivery address, delayed follow-ups and these guides. | Watch reminders on the live site with nobody there. The same check found two faults of machines that Vercel starts and pauses. |

**What went wrong.** One audit found that “yes, call me first” could book a delivery. Relay now asks for clarification. [More mistakes and what changed](docs/ai-usage.md#mistakes-that-changed-the-design) · [What a model may see and do](docs/ai-usage.md#where-ai-helps-a-customer)

[Architecture and trade-offs](ARCHITECTURE.md) · [Handle a wrong booking](docs/runbook.md#incident-a-wrong-booking) · [Week-one plan](docs/runbook.md#week-one-guardrails) · [Market research](docs/market.md)
