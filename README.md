# RELAY

**Give customers a way to fix a missed delivery before the parcel goes back.**

A courier calls on Monday while the customer is at work. The customer still wants the order.

> **Customer** · Kal nahi, parso shaam ko bhej dena.<br>
> **RELAY** · Budhwar shaam ko delivery kar dein?<br>
> **Customer** · Haan.

In three short messages, “the day after tomorrow” becomes a confirmed request for Wednesday evening. The courier needs to see that request **exactly once**, even if the booking system loses its reply.

[Open the interactive demo](https://relay-ndr.vercel.app/) · [Run the local demo](docs/local-demo.md) · [Deploy on Vercel](docs/deploy-vercel.md) · [Read the discovery note](docs/discovery.md) · [Explore the architecture](docs/architecture.md) · [Check the evidence](docs/evidence.md) · [Review the tests](backend/tests)

## Why timing matters

Dellivery ships orders for 2,000 direct-to-consumer brands. About **18% of cash-on-delivery orders** fail on the first attempt. The courier records each failure in a non-delivery report (NDR).

A 40-person team in Gurugram calls customers from a spreadsheet. They reach about **35%** of them, often after the courier has marked the parcel for return. Each return to origin (RTO) costs the brand **₹150–₹200** in two-way freight.

## What went wrong at the door?

Of 2,000 failed delivery attempts in the sample, **1,219 involved a missed contact or an address problem**. The courier’s report tells the team where to start. The customer decides what happens next.

| Reported reason | Cases | What needs to be resolved |
| --- | ---: | --- |
| Customer unreachable | 757 | When will someone be available to receive the parcel? |
| Address issue | 462 | Which house number, landmark or PIN code needs correcting? |
| Later delivery requested | 270 | Which available date and time slot works? |
| Delivery refused | 266 | Does the customer recognise the order and still want it? |
| Cash unavailable | 245 | Would the customer prefer to pay online? |

## How Relay handles a case

The customer can reply in English, Hinglish, Hindi or Tamil. Relay checks the requested change and asks for confirmation before sending it to the transport management system (TMS).

```mermaid
flowchart TD
    A["Failed delivery"] --> B{"What does the customer need?"}
    B -->|Different time| C["Check the date and slot"]
    B -->|Corrected address| D["Check the landmark and PIN coverage"]
    B -->|Payment or refusal| E["Clarify prepaid or return"]
    C --> F["Read back the proposed change"]
    D --> F
    E --> F
    F -->|Customer confirms| G["Send one request with a stable retry key"]
    G --> H["Record the result on the shipment timeline"]
    B -->|No reply| I["Send one reminder"]
    I -->|Still silent| J["Hand over to operations"]
```

**When the connection drops**, the TMS may already have accepted the booking. Relay checks the shipment timeline for its reference before retrying with the same key. This protects the courier from receiving a duplicate assignment.

**When someone needs help**, an operator can read the conversation, take over, reply and return control to the assistant. STOP suppresses further messages and requests a TMS opt-out.

![Relay operations desk showing a synthetic conversation and shipment timeline](docs/desk.jpg)

## What success looks like

The goal is to contact eligible customers within **30 minutes** of a failed attempt. The following are four-week targets for participating brands.

| Measure | Target |
| --- | --- |
| Return-to-origin rate | From 31% to below 24% |
| Successful delivery on re-attempt | Above 70% |
| Median time to resolve a case | Under 2 hours |

**A booking is only a promise to try again.** Count a shipment as rescued when the courier confirms delivery. That distinction matters when deciding whether the cost per rescue stays within ₹10.

## Evaluator API

Enabled only when `ENABLE_EVAL_ENDPOINTS=true`. Both routes use the same engine as the customer chat and the desk, and each reply waits for any write-back it triggers.

| Route | Body | Response |
| --- | --- | --- |
| `POST /api/eval/conversations` | `{"awb": "...", "tms_api_key": "..."}` | `{"conversation_id": "...", "messages": [{"text": "..."}]}` |
| `POST /api/eval/conversations/{id}/messages` | `{"text": "..."}` | `{"messages": [{"text": "..."}]}` |

Every TMS call for a conversation uses the key supplied with it. The key is stored encrypted with an expiry, and there is no global fallback key. An empty `messages` array means the reply was suppressed, for example after STOP or during a human takeover. An empty `text` is treated as the customer staying silent, which triggers one reminder and then a handover to operations.

## Run and verify

| Goal | Where |
| --- | --- |
| Full local stack with a simulated TMS | [docs/local-demo.md](docs/local-demo.md) |
| Public deployment for evaluation | [docs/deploy-vercel.md](docs/deploy-vercel.md) |
| Rubric-to-test map with observed results | [docs/evidence.md](docs/evidence.md) |
| Current status, risks and next action | [docs/status.md](docs/status.md) |
| Three-minute demo and incident walkthrough | [docs/runbook.md](docs/runbook.md) |

## Try a shipment

The hosted home page opens an isolated practice desk without a login. Choose **Open customer chat**, type **tomorrow evening**, then confirm the proposed slot. Return to the desk to inspect the timeline. Use fictional details only. The public desk simulates courier responses. The evaluator API uses the supplied sandbox key.

For local development, copy [.env.example](.env.example) to `.env`, set distinct random values for `RELAY_SECRET_KEY` and `OPS_TOKEN` and run `docker compose up --build`. Open http://localhost:8000 and enter your own operations token. On Vercel the private desk lives at `/ops` and requires a configured token.

[Architecture and trade-offs](ARCHITECTURE.md) · [Feature status](docs/status.md)

## AI usage log

Claude Code assisted with the conversation workflows, acceptance scenarios and serverless deployment work. Codex assisted with code review, the operations desk, isolation tests, database configuration and deployment troubleshooting. See the commit history and automated tests for the implementation and verification record.

## Voice replies

Open customer chat and choose **Listen** to hear the latest reply. Select English, Hindi/Hinglish or Tamil and press **Speak**. Review the transcript before sending. Voice replies appear on the desk and use the same confirmation, takeover and STOP handling as typed messages.

The browser provides recognition and playback. Device support varies and audio may be processed by the browser's speech service. Use fictional details only. Relay receives the submitted transcript. This feature does not place outbound phone calls.

### Optional speech providers

Relay reuses the speech stack of [AI Calling Agent](https://github.com/broukrutha/Ai-Calling-Agent) (Sarvam `saaras:v3` speech-to-text and `bulbul:v3` text-to-speech). Both providers are off by default and only serve private customer chats.

- **Sarvam directly.** Set `RELAY_SARVAM_SPEECH=true` and a server-side `SARVAM_API_KEY`. Voice notes are transcribed with language auto-detection (WebM or Ogg). **Listen** plays the latest reply through Sarvam, read from the database rather than sent by the browser, so Hindi and Tamil play even where the browser has no voice for them. Each reply is synthesised once per process and replays come from a small cache.
- **AI Calling Agent.** Set the same server-only `RELAY_VOICE_TOKEN` on both services, `SARVAM_API_KEY` on the calling agent and `RELAY_CALLING_AGENT_ENABLED=true` on Relay. `RELAY_CALLING_AGENT_URL` overrides the agent address and must use https. The agent accepts WebM in English, Hindi or Tamil, so automatic language uses the chat's language.

In a private chat the customer presses **Record voice note** (up to 30 seconds, 1 MB) and reviews the transcript before pressing Send. Only audio, the reply text and a locale leave Relay; never the AWB, conversation id or phone number. A transcript only fills the draft, so speech cannot trigger a write by itself. Public practice and evaluator conversations cannot use the paid routes. STOP and human takeover disable recording. No automatic calls are placed.
