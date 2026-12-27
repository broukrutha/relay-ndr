# How Relay handles a missed delivery

[README](README.md) · [Code map](docs/architecture.md#modules) · [Run locally](docs/local-demo.md) · [Investigate a booking](docs/runbook.md#incident-a-wrong-booking)

A courier cannot reach a customer. The customer asks for Saturday morning, then changes it to Saturday evening. **Which slot should the courier see?** Only the evening slot, after the customer confirms it. Relay keeps the request, the confirmation and the courier’s response together so an operator can explain the result.

## Diagram

Relay runs one Python application with FastAPI and PostgreSQL. The web chat, order page, in-app calls and evaluator share one conversation engine. The desk uses the same shipment history and write path.

```mermaid
flowchart TD
    T["TMS reports"] -->|"Import or lookup"| E["Conversation engine"]
    C["Customer chat or call"] <--> E
    V["Evaluator API"] <--> E
    E <-->|"Masked intent check"| M["Optional model"]
    E -->|"Save confirmed action"| D[("PostgreSQL")]
    D <-->|"Timeline and takeover"| O["Operations desk"]
    D <-->|"Claim work and save result"| W["Write runner"]
    W <-->|"Check and update shipment"| S["TMS shipment"]
```

A **non-delivery report (NDR)** describes one failed attempt. The **air waybill number (AWB)** identifies the shipment. Two failed attempts for the same AWB can have separate conversations and a shared shipment history.

## Follow one shipment

Suppose today is Friday in India and Saturday still has open slots.

| Step | What happens | Why it matters |
| --- | --- | --- |
| 1. Find the failure | The worker polls the transport management system (TMS), an operator imports a page, or the evaluator looks up an AWB. | Repeated reports reuse the same NDR. Lookup chooses the latest open attempt. |
| 2. Ask the right question | For a missed contact Relay asks when someone can receive the parcel. The customer says `kal subah`, meaning tomorrow morning. | The engine checks the date in Indian Standard Time and reads back Saturday morning. |
| 3. Handle a correction | The customer says `subah nahi, shaam ko`, meaning evening instead of morning. | The evening proposal replaces the morning one. Nothing has been sent to the courier. |
| 4. Confirm | The customer says `haan`. Relay records that message, the current proposal version and a pending action in one database transaction. | A crash after this point leaves a recoverable record of what the customer approved. |
| 5. Write and verify | The runner checks the current shipment and sends the confirmed slot. It saves the TMS response and checks the shipment timeline. | An operator can compare the request, confirmation, outgoing change and current booking under **How it was booked**. |
| 6. Measure | After the slot ends, Relay can check the TMS for a final outcome. | A booking is a scheduled attempt. Only a confirmed delivery counts as rescued. |

### Other paths through the conversation

- **Wrong address.** Collect the street, landmark, city and six-digit PIN. Check serviceability before asking the customer to confirm.
- **Cash unavailable.** Offer prepaid when the brand allows it. The TMS sends the payment link. A separate request to reschedule needs its own confirmation.
- **Refusal or abuse.** Confirm a return with the customer. Close abuse politely. An abusive message alone does not authorize a return.
- **Silence.** By default Relay sends one reminder after 30 minutes and hands the case to the desk 60 minutes later. Brand settings and quiet hours can change the timing.
- **STOP or takeover.** STOP suppresses messages immediately, cancels unsent changes and records an opt-out. A human takeover pauses automated replies while the operator handles the case.

## What if the TMS loses the reply?

A timeout tells Relay that the answer is missing. The courier may already have booked the delivery. Relay saves the exact payload and an `Idempotency-Key` with the confirmed action. That key lets the TMS recognize a repeat of the same request.

```mermaid
sequenceDiagram
    participant P as PostgreSQL
    participant R as Relay
    participant T as Courier TMS
    R->>P: Save slot, consent and key
    R->>T: Request Saturday evening
    T--xR: Booking saved, reply lost
    R->>P: Mark outcome uncertain
    R->>T: Read shipment and timeline
    alt Matching Relay reference
        R->>P: Verify without resending
    else No booking and retry still allowed
        R->>T: Retry same payload and key
        R->>P: Record the result
    else Another booking or conflicting evidence
        R->>P: Hold for operator review
    end
```

Bookings carry a `Ref RL-…` marker in the TMS timeline. If the same slot already exists without that marker, Relay can respect the existing booking without claiming it created it. A conflicting slot goes to the desk. For an address change, a matching PIN alone is insufficient evidence.

If the customer withdraws an unsent booking, Relay cancels it. If the courier may already have received it, Relay blocks automatic resends and asks a person to investigate. See the [write states and recovery rules](docs/architecture.md#write-lifecycle).

## Data model

PostgreSQL holds the conversation and the list of actions waiting to be sent. That list is called the **outbox**. The diagram shows the main records. A shipment can have several NDRs over time.

```mermaid
erDiagram
    TENANTS ||--o{ NDRS : owns
    NDRS ||--o| CONVERSATIONS : opens
    CONVERSATIONS ||--o{ MESSAGES : contains
    CONVERSATIONS ||--o{ CALLS : receives
    NDRS ||--o{ ACTIONS : requests
    TENANTS ||--o{ EVENTS : logs
    ACTIONS o|--o{ EVENTS : explains
```

| Record | What it protects |
| --- | --- |
| `tenants`, `ndrs` | Each TMS account has its own encrypted key. The account and NDR ID together identify a failed attempt. |
| `conversations`, `messages` | One conversation per NDR. The conversation stores language, proposed change, version, takeover and opt-out state. Message references suppress duplicate submissions when supplied. |
| `actions` | One row per account, NDR, proposal version and action kind. A unique index allows only one live action of each kind per NDR. |
| `events` | A time-ordered audit record of decisions and TMS evidence. The desk combines these events with the conversation. |
| `brand_settings`, `calls`, `notices`, `heartbeats` | Per-brand policy, call state, pending notifications and the last time background work ran. |

[Database definitions](backend/relay/db/models.py) · [Migrations](backend/migrations/versions)

## When nobody has the app open

Locally, `python -m relay.worker` processes pending changes and follow-ups. In Vercel production an optional delayed message wakes [the subscriber](relay_jobs.py) for the next deadline. It contains a time bucket, with no customer details. The subscriber checks PostgreSQL again before acting. Scheduled maintenance and active pages can also process due work.

On 27 December four customers on the live site stayed silent. Each got the reminder within 19 seconds of its time, and the desk got each case within 31 seconds, with nobody on the site. Vercel pauses a machine when its last request ends. A request that runs beside background work therefore ends only when that work is finished. [Both checks](docs/evidence.md#machines-that-vercel-starts-and-pauses-run-on-2026-12-27)

Check [service health](https://relay-ndr.vercel.app/healthz) for overdue changes, first reminders and handoffs. Continuous import of new reports needs a worker configured with `RELAY_POLL_KEY`. [Deployment guide](docs/deploy-vercel.md#how-background-work-runs-without-a-worker)

## Trade-offs

| Choice | Benefit | Cost or limit |
| --- | --- | --- |
| Local consent rules and optional language help | A model cannot authorize a shipment change or invent a refund. | Unfamiliar wording can require another question or a human. |
| Poll the feed | Recover from missed notifications and restart an import. | New cases can arrive late. Reads share the 30-request-per-minute budget for each key. |
| Store actions with confirmations | A restart can resume a confirmed action using its original key. | Database locks, leases and retry deadlines need monitoring. |
| Read the TMS before booking | Detect visits another channel already scheduled. | Another system could still book during the gap between the read and write. Preventing this needs a conditional TMS write. |
| Browser chat and voice | Demonstrate the complete flow without a phone provider. | Voice requires an open app. Direct WhatsApp messages and telephone calls are outside this pilot. |
| Vercel and Neon | No server to operate during the pilot. | Machines sleep between requests. If the delayed message fails, follow-ups wait for a visitor or GitHub’s schedule, which has been hours late. |
| Plain pages with one held request each | Live updates without sockets or a build step. | A much larger desk would need more structure. |
| Shared staff token | Simple access for a supervised pilot. | A wider rollout needs individual operator identities and expiring customer links. |
