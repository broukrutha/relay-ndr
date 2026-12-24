# Dellivery Relay

Relay is the part of Dellivery's customer app that deals with a missed delivery. The customer opens the order, picks a new time, corrects the address or writes in the chat, in their own language. Relay writes the change to the transport management system (TMS) once, and the operations desk sees every step and can take over at any point.

[Open the app](https://relay-ndr.vercel.app/) · [Open the operations desk](https://relay-ndr.vercel.app/desk) · No login required, both show the same test shipments

<p>
<img src="docs/orders.jpg" width="250" alt="My orders on a phone: one missed delivery among other orders" />
<img src="docs/order.jpg" width="250" alt="The missed order with open days and times" />
<img src="docs/chat.jpg" width="250" alt="The chat opened from the order" />
</p>

![Operations desk with a test shipment from the TMS sandbox](docs/desk.jpg)

[Add it to your app](docs/your-app.md) · [Run locally](docs/local-demo.md) · [Deploy on Vercel](docs/deploy-vercel.md) · [Discovery note](docs/discovery.md) · [Architecture](docs/architecture.md) · [Evidence](docs/evidence.md) · [Status](docs/status.md)

## What it does

- **Lives in the order.** A missed delivery is one order under **My orders**. Its page shows what happened, the days and slots the courier can still serve, and the chat. The [app's server and pages](docs/your-app.md) connect with two requests and one script.
- **Reads what people really type.** "tmrw aftrnn", "Madhyanam", "repu sayantram pampandi": short forms, slips and Indian languages in Latin letters. It answers questions about the order, the amount, the time and the delivery person, then returns to what is still open. It replies in the language the customer uses, and a menu in the chat changes it.
- **Shows the order.** The order page and the chat have a picture of the product, the amount to pay, where it is going and each step of the delivery. Once the desk names the delivery person, the customer sees the name and a button to call.
- **Rebooks the attempt.** Relay offers only the days and slots the courier can serve and reads the choice back as a date.
- **Corrects the address.** It asks for the missing part and checks the PIN code with the TMS.
- **Settles cash and refusals.** It offers a switch to prepaid, or a return when the customer no longer wants the order.
- **Writes once.** Every change carries a stored reference. If a reply from the TMS is lost, Relay looks for that reference on the shipment timeline before it sends anything again.
- **Knows when to stop.** STOP ends messages in every supported language. An operator can take over any chat, and Relay stays quiet until they hand it back.
- **Shows operators what needs them.** Cases that need a person come first, each with its reason. An operator can book, correct, switch to prepaid or return without leaving the case.
- **Runs live.** The order page, the chat and the desk update as things happen: messages, typing, read marks and the TMS result. Messages written offline are sent, in order, when the connection is back.
- **Sends notifications.** Customers and operators can ask for a phone or browser notification, or an email, for news that arrives while the page is closed. Nothing is sent about what they have already read, and STOP ends these too.

Relay chats in 14 languages: English, Hinglish, Hindi, Tamil, Assamese, Bengali, Gujarati, Kannada, Malayalam, Marathi, Odia, Punjabi, Telugu and Urdu. Native speakers have not yet reviewed the wording.

## The problem

Dellivery ships orders for 2,000 direct-to-consumer brands. About **18% of cash-on-delivery orders** fail on the first attempt. The courier records each failure in a non-delivery report (NDR).

A 40-person team in Gurugram calls customers from a spreadsheet. They reach about **35%** of them, often after the courier has marked the parcel for return. Each return to origin (RTO) costs the brand **₹150–₹200** in two-way freight.

## Why deliveries fail

Of 2,000 failed delivery attempts in the sample, **1,219 involved a missed contact or an address problem**. Relay opens each chat from the courier's reason.

| Reported reason | Cases | What needs to be resolved |
| --- | ---: | --- |
| Customer unreachable | 757 | When will someone be available to receive the parcel? |
| Address issue | 462 | Which house number, landmark or PIN code needs correcting? |
| Later delivery requested | 270 | Which available date and time slot works? |
| Delivery refused | 266 | Does the customer recognise the order and still want it? |
| Cash unavailable | 245 | Would the customer prefer to pay online? |

## How Relay handles a case

Relay checks the requested change and asks for confirmation before sending it to the TMS.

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

**When someone needs help**, the case goes to the top of the desk with its reason. An operator can reply, make the change with the customer's agreement, or return control to the assistant. STOP suppresses further messages and requests a TMS opt-out.

## Targets

The goal is to contact eligible customers within **30 minutes** of a failed attempt. The following are four-week targets for participating brands.

| Measure | Target |
| --- | --- |
| Return-to-origin rate | From 31% to below 24% |
| Successful delivery on re-attempt | Above 70% |
| Median time to resolve a case | Under 2 hours |

**A booking is only a promise to try again.** Count a shipment as rescued when the courier confirms delivery. That distinction matters when deciding whether the cost per rescue stays within ₹10.

Open **Pilot targets** in the desk for first outreach within 30 minutes, return rate and delivery after a verified reattempt. Check the counts beside each percentage. A pending booking still counts in the reattempt denominator. The return rate uses one final outcome per shipment. A delivery after an NDR alone cannot tell us whether Relay caused the rescue.

In **Brand settings**, operators can choose a friendly or concise opening in the four pilot languages, restrict actions and languages, and set reminder timing.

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
| Connecting the company's own app | [docs/your-app.md](docs/your-app.md) |
| Full local stack with a simulated TMS | [docs/local-demo.md](docs/local-demo.md) |
| Public deployment for evaluation | [docs/deploy-vercel.md](docs/deploy-vercel.md) |
| Rubric-to-test map with observed results | [docs/evidence.md](docs/evidence.md) |
| Current status, risks and next action | [docs/status.md](docs/status.md) |
| Three-minute demo and incident walkthrough | [docs/runbook.md](docs/runbook.md) |

## Try a shipment

Open [the app](https://relay-ndr.vercel.app/). No login, token or setup is required. Relay creates one missed order for you in the TMS sandbox, so every booking, address change and return on it is a real sandbox write. The other orders on the page are examples.

1. Open the missed order, pick a day and a time, and confirm. The page shows the booking once the TMS has it.
2. Choose **Add a test order** for another reason, such as an address problem, cash not ready or a refusal.
3. Choose **Chat with us** and write as a customer would, in any of the 14 languages. A change agreed in the chat shows on the order page behind it.
4. Open the **Operations desk** in a second window. It has the same shipments. Reply as an operator, choose **Book a delivery**, or name the delivery person, and watch the customer's side update.
5. In the chat, open **Updates** and switch on notifications or enter an email address. Close the chat, reply from the desk, and the news arrives.
6. On the desk, choose **Answer as the customer** and scan the code to chat from your phone.
7. Open **Brand settings** to change which actions Relay can take, or to give the address of your own product pictures. Save, try another shipment from that brand, then reset the settings.

Each browser has its own demo account. Use fictional details only. The separate [staff sign-in](https://relay-ndr.vercel.app/ops?staff=1) is for operators with access to company shipments.

For local development, copy [.env.example](.env.example) to `.env`, set distinct random values for `RELAY_SECRET_KEY` and `OPS_TOKEN` and run `docker compose up --build`. Open http://localhost:8000/ops and enter your own operations token. The desk is at `/ops` on Vercel too, and it needs a configured token.

[Architecture and trade-offs](ARCHITECTURE.md) · [Feature status](docs/status.md) · [Contributing](CONTRIBUTING.md)

## Ask Relay

Open the [demo desk](https://relay-ndr.vercel.app/desk) and choose **Ask Relay**. Inside a narrow conversation use **✦ Ask**. Select a shipment for a reason and next step, or ask “Who needs help first?” to open a case from the results. The panel shows up to five matches and the total across the desk, independent of active filters.

Answers are read-only snapshots in English, Hindi, Hinglish or Tamil. **Explain last message** estimates intent locally and can be uncertain. Cost per rescue requires actual spend and confirmed outcomes. Estimated savings are unavailable in the sandbox.

With a server-side `GROQ_API_KEY`, GPT-OSS 20B can choose one of seven reports from a limited list of question words. The provider receives no desk records, customer transcripts or shipment identifiers. Relay computes the report itself. Local rules always read questions in Hindi, Hinglish and Tamil. They also take over when the key is missing, a limit is reached or the response is invalid. Set `RELAY_COPILOT_MODEL=off` to disable external classification. The separate customer conversation engine keeps its own configuration.

## Understanding messages

Built-in word lists read every message first. They need no network, and they alone decide STOP and yes.

A Sarvam model can help with messages the lists cannot read. Set `MODEL_MODE=sarvam` and a server-side `SARVAM_API_KEY`. The model picks one meaning from a fixed list, such as "wants delivery tomorrow evening" or "asks for a person". It never writes to the customer, and any change still needs the customer's own yes. Only words on Relay's published lists are sent. Names, streets, numbers and every unknown word are hidden first, and address messages are never sent. [How to switch it on](docs/deploy-vercel.md#language-model).

## Voice replies

In the customer's chat, choose **Listen** to hear the latest reply. Press the microphone to speak an answer, and change the language there if needed. The words appear in the message box to check before sending. Voice replies appear on the desk and use the same confirmation, takeover and STOP handling as typed messages.

The browser provides recognition and playback. Device support varies and audio may be processed by the browser's speech service. Use fictional details only. Relay receives the submitted transcript. This feature does not place outbound phone calls.

Address confirmations, operator messages and replies flagged by the privacy filter can only use a local device voice. If none is available the customer can still read the text.

### Optional speech providers

Relay reuses the speech stack of [AI Calling Agent](https://github.com/broukrutha/Ai-Calling-Agent) with Sarvam `saaras:v4` speech-to-text and `bulbul:v3` text-to-speech. Both providers are off by default and only serve private customer chats.

- **Sarvam directly.** Set `RELAY_SARVAM_SPEECH=true` and a server-side `SARVAM_API_KEY`. Voice notes are transcribed with language auto-detection (WebM or Ogg). **Listen** plays the latest reply through Sarvam, read from the database rather than sent by the browser, so languages play even where the browser has no voice for them. Sarvam has no Assamese or Urdu voice, so those chats use the browser's voice where there is one. Each reply is synthesised once per process and replays come from a small cache.
- **AI Calling Agent.** Set the same server-only `RELAY_VOICE_TOKEN` on both services, `SARVAM_API_KEY` on the calling agent and `RELAY_CALLING_AGENT_ENABLED=true` on Relay. `RELAY_CALLING_AGENT_URL` overrides the agent address and must use https. The agent accepts WebM in English, Hindi or Tamil, so automatic language uses the chat's language.

In a private chat the microphone records a voice note (up to 30 seconds, 1 MB), and the customer reviews the transcript before pressing Send. Only audio, the reply text and a locale leave Relay; never the AWB, conversation id or phone number. A transcript only fills the draft, so speech cannot trigger a write by itself. Practice and evaluator conversations cannot use the paid routes. STOP and human takeover switch voice notes off. No automatic calls are placed.

## Operational limits

The public demo uses rule-based conversations. The evaluator supplies its own sandbox key. Leave `RELAY_POLL_KEY` empty there. For ongoing feed collection, run `python -m relay.worker` from `backend` on an always-on host with the approved tenant key in `RELAY_POLL_KEY` and the same database and secret as the API. On main, [Relay maintenance](.github/workflows/maintenance.yml) requests a pass every five minutes for existing cases even when no browser is open. Scheduled jobs can run late. See the [idle maintenance runbook](docs/runbook.md#idle-maintenance). See [feature status and operating settings](docs/status.md).

## AI usage log

On 23 December 2026, ChatGPT Codex reviewed the brief against the repository, implemented speech privacy guards, outcome tracking, address and brand-opening fixes, and added regression tests. Verification included PostgreSQL tests, Chromium layout checks, a sandbox booking and replay of the 300 supplied examples. These examples are a development set. Use fresh conversations to estimate performance on unseen customers.
