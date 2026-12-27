# Relay architecture

One FastAPI service and one PostgreSQL database. The customer's words go through rules that only extract facts. A fixed state machine decides, a plain yes confirms, and every change is stored before it is sent to the TMS.

## Diagram

```mermaid
flowchart LR
  TMS[(Dellivery TMS)]
  subgraph Relay
    POLL[NDR poller] --> DB[(PostgreSQL)]
    API[API] --> ENG[Conversation engine]
    ENG <--> DB
    ENG -->|confirmed change, stored first| OUT[Outbox]
    OUT --> RUN[Write runner]
    API --> LIVE[Live updates, notifications and calls]
  end
  TMS -->|feed, 50 per page| POLL
  RUN -->|one write, one Idempotency-Key| TMS
  RUN -->|reply lost: read the timeline| TMS
  APP[Company app: My orders] --> API
  CHAT[Customer chat] --> API
  EVAL[Evaluator] --> API
  DESK[Operations desk] --> API
  ENG -.->|words the rules cannot read, details hidden| LLM[Sarvam model]
```

1. A failed delivery arrives from the TMS feed, read by the worker or on request from the desk, or opens for a shipment number.
2. The engine opens one conversation per failure reason, in the customer's language.
3. Rules read each reply. If they cannot, a model picks a meaning from a fixed list. It cannot confirm or write anything.
4. Relay reads the change back. Only a plain yes stores it, with its key, in the same transaction as the yes.
5. The runner sends it. If the reply is lost, it looks for its own reference on the shipment timeline before it sends the same key again.
6. The order page, the chat and the desk show the result as soon as it is known.

## When nobody has the app open

On Vercel, `relay_jobs.py` receives a delayed message containing only a time bucket. PostgreSQL stores the actual deadlines and the conversation state. After a pass, the subscriber schedules the next deadline if one exists. The worker, open pages and scheduled maintenance share the same database claims. STOP and takeover can invalidate a scheduled reminder before it runs. Work beside an open page is finished before its request ends, because the host pauses a machine without requests.

Before retrying a booking the runner verifies the latest NDR, the lease, the current delivery window and any withdrawal of consent. A previous write with an unknown outcome is reconciled first. A competing address update with the same PIN code and incomplete address evidence goes to the desk for review.

## Data model

```mermaid
erDiagram
  TENANT ||--o{ NDR : owns
  NDR ||--o| CONVERSATION : opens
  CONVERSATION ||--o{ MESSAGE : holds
  CONVERSATION ||--o{ ACTION : confirms
  CONVERSATION ||--o{ EVENT : records
  TENANT ||--o{ BRAND_SETTING : "may override"
  CONVERSATION ||--o{ NOTICE : announces
  CONVERSATION ||--o{ CALL : rings
```

| Table | What it holds | Rule kept by the database |
| --- | --- | --- |
| `tenants` | One TMS account, and how far its feed has been read. The key is encrypted; the id is derived from it | One row per key |
| `ndrs` | One failed attempt, with the customer's details encrypted | One row per tenant and NDR id, so a repeated event changes nothing |
| `conversations` | State, language, proposed change and its version, takeover, STOP | One per NDR |
| `messages` | Every message of the customer, Relay and the team | A message sent twice is stored once |
| `actions` | The outbox: kind, payload, idempotency key, attempts, result | One per confirmed proposal, and one live re-attempt per NDR |
| `events` | The timeline and the figures. No message text, no personal details | Rows are only added |
| `brand_settings` | Tone, actions, languages, reminder timing | One per brand |
| `calls` | Who rang, whether it was answered, how long it took and why it ended. No recording | One open call per conversation |
| `notices`, `subscriptions`, `presence` | Notifications, who asked for them, read marks | One notice per message and person |
| `heartbeats` | When the background work last ran | One row per kind of work |

## Trade-offs

| Decision | Instead of | What it gives | What it costs |
| --- | --- | --- | --- |
| Rules read first, a model only helps | A model that runs the conversation | Same answer every time, no cost for most messages, personal details stay here, STOP and yes cannot be misread by a model | Unusual wording needs the model or a question back. The word lists need care in each language |
| Fixed replies in 14 languages | Generated replies | Relay cannot promise a refund or invent a date | Less varied, and native speakers still have to review ten languages |
| PostgreSQL as the queue | Redis or Kafka | A yes and its write are saved together; nothing to keep in step | Polling the table, and a limit far above this pilot's volume |
| "Unknown" as a real state | Retry at once | A lost reply never books twice | The customer may read "we are confirming" for a few seconds |
| Look at the booking in the TMS before each write | Send at once | No second visit when the courier or another desk has already booked | One more request per booking. Two systems that book in the same second can only be seen, not prevented: the TMS has no conditional write |
| Polling the NDR feed | The TMS webhook | Nothing is missed; the webhook drops events | A case can start a little later, within the 30 requests a minute |
| Voice calls ring in the open app, through the browser | A phone line | The customer hears the same engine as in the chat, for about ₹1 of speech per booking, and no number leaves Relay | A customer whose app is closed is not reached. They get the reminder message instead |
| An operator's call goes straight from browser to browser (WebRTC) | A telephony service | No cost per minute, no recording, no third party hears it | On some strict networks the two cannot connect without a relay server of your own. The desk says so and offers Relay's call or the chat |
| One held request per page | WebSockets | Works on serverless and behind any proxy | One open request per page |
| Plain HTML, CSS and JavaScript | React with a build step | Fast on cheap phones, strict content policy, nothing to build | Larger screens would need more structure |
| Vercel and Neon | An always-on server | No operations work during the pilot | A machine is paused as soon as its last request is over. So a delayed queue message starts each reminder and hand-over, on the live site up to 31 seconds after its time. If the queue fails they wait for a visitor or GitHub's schedule, which has been hours late. `/healthz` and the desk show what is overdue |
| One access token for the staff desk | Named accounts | Simple for a pilot | The record says "operator", not who. Only an exception to a brand's rule asks for a name. Named accounts are needed before a wider rollout |

**Not built:** outbound WhatsApp, calls over the phone network, named operator accounts, the NDR webhook.

[Modules, write states and detailed decisions](docs/architecture.md) · [Deployment](docs/deploy-vercel.md) · [What was checked](docs/evidence.md)
