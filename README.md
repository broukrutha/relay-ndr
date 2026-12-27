# Dellivery Relay

Relay is the part of Dellivery's customer app that deals with a missed delivery. The customer opens the order, picks a new time, corrects the address or writes in the chat, in their own language. Relay writes the change to the transport management system (TMS) once. The operations desk sees every step and can take over at any point.

**[Open the app](https://relay-ndr.vercel.app/)** · **[Open the operations desk](https://relay-ndr.vercel.app/desk)** · **[How to try it](https://relay-ndr.vercel.app/guide)** · no login needed, both show the same test shipments

<p>
<img src="docs/orders.jpg" width="250" alt="My orders on a phone: one missed delivery among other orders" />
<img src="docs/order.jpg" width="250" alt="The missed order with open days and times" />
<img src="docs/chat.jpg" width="250" alt="The chat opened from the order" />
</p>

![Operations desk with a test shipment from the TMS sandbox](docs/desk.jpg)

[Discovery note](docs/discovery.md) · [How others do it](docs/market.md) · [Architecture](ARCHITECTURE.md) · [Evidence](docs/evidence.md) · [Status](docs/status.md) · [Runbook](docs/runbook.md) · [Add it to your app](docs/your-app.md) · [Run locally](docs/local-demo.md) · [Deploy](docs/deploy-vercel.md)

## The problem

Dellivery ships for 2,000 direct-to-consumer brands. About **18% of cash-on-delivery orders** fail on the first attempt, and the courier records each one in a non-delivery report (NDR). A 40-person team in Gurugram calls customers from a spreadsheet and reaches about **35%** of them, often after the parcel is already marked for return. Each return to origin (RTO) costs the brand **₹150 to ₹200**.

Of 2,000 failed attempts in the sample, **1,219 were a missed contact or an address problem**. A short conversation can settle both.

| Reported reason | Cases | What Relay asks |
| --- | ---: | --- |
| Customer unreachable | 757 | When will someone be there to receive the parcel? |
| Address issue | 462 | Which house number, landmark or PIN code needs correcting? |
| Later delivery requested | 270 | Which open day and time slot works? |
| Delivery refused | 266 | Do you know this order, and do you still want it? |
| Cash unavailable | 245 | Would you like to pay online instead? |

| Four-week target | From | To |
| --- | --- | --- |
| Return rate | 31% | Below 24% |
| Success of the second attempt | | Above 70% |
| Median time to resolve | | Under 2 hours |

## Feature status

Everything marked Done runs on the live link. The [evidence page](docs/evidence.md) has the command and the observed result for each row.

| Item | Status | Where to see it |
| --- | --- | --- |
| M1 Discovery note | Done | [docs/discovery.md](docs/discovery.md), two pages |
| M2 TMS client | Done | Choose **Import** on the desk: 2,000 failed deliveries arrive page by page, inside 30 requests a minute, and pages that fail are asked for again. One `Idempotency-Key` per write: [`integrations/tms`](backend/relay/integrations/tms) |
| M3 Conversation agent | Done | The app's chat, in 14 languages. One conversation per failure reason, PIN check, landmark, **Use my current location**, switch to prepaid, read-back, one reminder. Two wishes in one message are done one after the other |
| M4 Write-back and timeline | Done | Re-attempt, address, prepaid, return and opt-out. Before a booking Relay looks at what the TMS already holds. Open any case on the desk: the shipment record beside the chat lists every step, also of earlier attempts |
| M5 Operations desk | Done | Live list, filters, chat with an English line below other languages, takeover, contacted out of all failed deliveries, resolved, rescued %, time to resolve, overdue work, and who says nobody came. Start chats from the imported list, one or 20 at a time |
| M6 Safety | Done | Personal details hidden from models and logs, no promises of money, STOP in every language |
| G1 Evaluation and cost | Done | 300 of 300 sample conversations. Estimated cost per rescued shipment on the desk under **Pilot targets** |
| G2 Brand settings | Done | Tone, allowed actions, languages and reminder timing under **Brand settings**. An operator's exception needs a name and a reason |
| Bonus: PIN code check | Done | Before an address is offered back to the customer |
| Bonus: Tamil and Hindi script | Done | And ten more Indian languages. Not yet reviewed by native speakers |
| Bonus: outbound voice call | Done, inside the app | Relay rings the customer's open app in place of the reminder, when the customer writes "call me", or when the desk chooses **Start AI call**, also after a booking. The customer speaks or types, and the same rules apply as in the chat. No phone line is connected |
| Beyond the brief: a person calls last | Done, inside the app | **Call manually** appears only when Relay's call settled nothing, the customer wants a person, or Relay may not call. The server refuses it before that. The desk shows what was said and what is still open. A direct voice call between the two browsers, not recorded |
| Beyond the brief: how it was booked | Done | For "you booked the wrong time": one press shows what the customer wrote, what they agreed to, what was sent and what the TMS has now, and says where two of them differ |
| Beyond the brief: each writes in their own language | Done, needs a language model key | The operator writes English and sees the message in the customer's language, and what it says, before it is sent |
| Beyond the brief: answers by email | Done, not yet tried with a real mailbox | A customer who switched on email updates answers from their own mailbox, and the chat and the desk show it. Your own copy needs two [mail settings](docs/deploy-vercel.md#notifications) |

## Test logins

**No password, token or sign-up is needed.** Open the link and start. [How to try it](https://relay-ndr.vercel.app/guide) leads through every part in ten steps.

| Page | What you need |
| --- | --- |
| [Customer app](https://relay-ndr.vercel.app/) | Nothing. Your browser gets its own demo account |
| [Operations desk](https://relay-ndr.vercel.app/desk) | Nothing. It shows the shipments of the same browser |
| `POST /api/eval/*` | The TMS sandbox key that the evaluation itself uses, in the request body |
| [The desk for those evaluator chats](https://relay-ndr.vercel.app/desk?account), optional | The same key, because the chats belong to it. They appear there live, with their timeline and figures |

### Try it in three minutes

1. Open the missed order, pick a day and a time, and confirm. The page shows the booking once the TMS has it. This order is real in the TMS sandbox; the others on the page are samples. If the sandbox takes no new shipments, Relay makes the order in its own test TMS instead, and the desk says so: the number starts with `RLT`. An order the sandbox did make goes on there too, if the sandbox later refuses its changes.
2. Choose **Add a test order** for another reason, such as an address problem, cash not ready or a refusal.
3. Choose **Chat with us** and write as a customer would: `kal nahi, parso shaam ko`. On an order where the cash was missing, try `I'll pay online, bring it tomorrow evening`. A change agreed in the chat shows on the order page behind it.
4. Open the **Operations desk** in a second window. Take over, reply, or choose **Reschedule**, and watch the customer's side update.
5. Choose **Start AI call** on the desk. The customer's side comes to the front in its own window and rings. Answer and say when you will be at home, in any of the 14 languages. Allow the microphone, or choose **Type instead**. **Back to the desk** returns. Decline a second call: the desk then offers **Call manually** as well, with a short brief above it.
6. Choose **Import** on the desk. All 2,000 take about two minutes, because the TMS allows 30 requests a minute. Then choose **View** and contact customers from the list. They are sandbox customers, so nobody gets a message.
7. Write `STOP` as the customer. Relay sends nothing more.

Use fictional details only. The [runbook](docs/runbook.md) has a full demo script and the walk-through of a wrong booking.

## Setup

You need Docker with Compose 2.24 or newer. The stack brings PostgreSQL and a simulated TMS. **There is no account, key or token to fill in.**

```sh
docker compose up --build
```

Open the [customer app](http://localhost:8000/) and the [operations desk](http://localhost:8000/desk). [docs/local-demo.md](docs/local-demo.md) goes on from there, with the test suite.

Every setting is explained in [.env.example](.env.example). For a public deployment see [docs/deploy-vercel.md](docs/deploy-vercel.md).

| Setting | Needed | What it does |
| --- | --- | --- |
| `RELAY_SECRET_KEY` | Yes | Encrypts TMS keys and customer details in the database |
| `DATABASE_URL` | Yes | PostgreSQL. Compose and the Neon integration fill it in |
| `OPS_TOKEN` | No | Only for a company's own staff desk. The demo desk needs no sign-in |
| `ENABLE_EVAL_ENDPOINTS` | For evaluation | `true` opens the two routes below. Off by default |
| `MODEL_MODE=ai`, `GROQ_API_KEY`, `SARVAM_API_KEY` | No | A language model helps with messages the rules cannot read. With both keys, Sarvam stands in for Groq |

## Evaluator API

Open only when `ENABLE_EVAL_ENDPOINTS=true`. Both routes use the same engine as the customer chat and the desk, and each reply waits for any write-back it triggers. If the TMS asks to wait because its limit of 30 requests a minute is used up, Relay waits too, for up to 61 seconds, and then answers with the result.

| Route | Body | Response |
| --- | --- | --- |
| `POST /api/eval/conversations` | `{"awb": "...", "tms_api_key": "..."}` | `{"conversation_id": "...", "messages": [{"text": "..."}]}` |
| `POST /api/eval/conversations/{id}/messages` | `{"text": "..."}` | `{"messages": [{"text": "..."}]}` |

Every TMS call of a conversation uses the key supplied with it. The key is stored encrypted with an expiry, and there is no shared fallback. An empty `messages` list means that Relay stayed silent on purpose, for example after STOP or during a takeover. An empty `text` counts as silence from the customer: one reminder, then the desk.

When the TMS fails or loses its answer, Relay reads the shipment, tries again with the same key and answers with the result. With almost a third of all requests failing and half of all changes left unanswered, 40 of 40 simulated chats end with their change made once ([test](backend/tests/integration/test_lost_answers.py)). Only a TMS that stays out for longer than 45 seconds gets the evaluator an HTTP 503 with `Retry-After`. Retry the turn on the **same conversation**: Relay reuses the saved action, payload and key.

### Check a lost reply

On the [demo desk](https://relay-ndr.vercel.app/desk), choose **New test shipment** and **Lose the TMS's reply to the first change**. Ask for a valid slot in the customer chat, then confirm it. Open the shipment record and **How it was booked**. Check the agreed slot against the timeline and count the effective bookings. This exercise uses the demo's test TMS. An evaluator's key always uses the configured TMS.

[Recovery checks](docs/evidence.md#recovery-checks-26-december-2026) include a separate run against the hosted sandbox, two replays of the 300 labelled conversations and a synthetic 2,000-event import. [The runbook](docs/runbook.md) explains how to investigate a wrong booking and measure the pilot.

## How a case runs

```mermaid
flowchart TD
    A["Failed delivery"] --> B{"What does the customer need?"}
    B -->|Another time| C["Check the date and slot"]
    B -->|Another address| D["Check the landmark and PIN code"]
    B -->|Payment or refusal| E["Offer prepaid or a return"]
    C --> F["Read the change back"]
    D --> F
    E --> F
    F -->|Customer says yes| G["One write with a stored key"]
    G --> H["Result on the shipment timeline"]
    B -->|No reply| I["One reminder, as a message or a call"]
    I -->|Still silent| J["Operations desk"]
```

- **A lost reply never books twice.** The TMS may have accepted a write whose answer got lost. Relay looks for its own reference on the shipment timeline before it retries, always with the same key. An address, a payment link, a return and an opt-out are read back from the shipment in the same way. To watch it, choose **New test shipment** on the desk and tick **Lose the TMS's reply to the first change**.
- **A customer can change their mind during a retry.** If the booking is still unsent, Relay drops the old time and asks for confirmation again. If the courier may already have booked it, the desk gets the case. Relay checks the slot again just before sending.
- **Only a plain yes changes a shipment.** "Yes, but call me first" gets a question, not a booking.
- **Built-in rules read every message first**, and they alone decide STOP and yes. A [language model](docs/deploy-vercel.md#language-model) helps with messages the rules cannot read. It picks a meaning from a fixed list, and it may pick one of ten kind openings, such as "I'm so sorry for your loss." Every word a customer reads is Relay's own text. Names, streets, numbers and unknown words are hidden before anything is sent.
- **The desk sees what needs a person first**, each case with its reason. **Ask Relay** answers questions about the queue and changes nothing.

For a [pre-submission check](docs/evidence.md#submission-checks), try changing a time before confirming, repeating the confirmation and checking for one booking on the TMS timeline. STOP should produce an empty reply and one opt-out.

## Accuracy and cost

- **Accuracy:** 300 of 300 labelled conversations end in the right action with the right details. They were used during development, so expect less on messages nobody has seen: of 208 whole chats in new wording 173 were right at first, 46 of 52 in a second set and 63 of 71 in a third. Of 40 customers who wanted two things in one message only 2 got both. All 371 are now permanent tests. [Every score](docs/evidence.md).
- **Cost per rescued shipment:** about **₹5.93**, an estimate from the same 300 conversations: 831 messages at the WhatsApp price, 47 cases that need a person for three minutes, and 97 re-attempts of which 70% are assumed to be delivered. The desk time is the larger part: at six minutes a case it would be ₹10.08. [Prices and formula](docs/runbook.md#cost-model).

A booking is only a promise to try again. The desk counts a shipment as rescued when the TMS reports the delivery.

## AI usage log

**In the product**

| Where | Model | What it may do |
| --- | --- | --- |
| Customer chat | GPT-OSS 120B on Groq, with Sarvam 105B standing in | Choose a meaning for a message the rules cannot read, and one of ten kind openings for the reply. It never confirms a change, and every word in a reply is Relay's own text |
| Desk, **Ask Relay** | The same models | Choose one of eight reports. They see no desk records |
| Desk, English below a customer's message | The same models, Sarvam first | Say in English what the customer wrote. Names, numbers and unknown words are hidden before it leaves and put back on the desk. A message that may hold an address is not sent |
| Desk, an operator's English message | The same models, Sarvam first | Put it into the customer's language, and the other model says in English what the result says. The operator reads that and sends it, or does not. Hidden in the same way |
| Voice calls in the app, and voice notes in private chats | Sarvam `saaras:v4`, `bulbul:v4-flash` (`bulbul:v3` for Malayalam and Odia) | Speech to text, and Relay's own sentences read aloud. It decides nothing. Addresses are typed, never spoken |

**In building it.** AI coding assistants wrote most of the code, tests and documentation. The author set the direction, tried the versions on a phone, decided what had to change, and merged it.

| Day | Work done with AI assistance |
| --- | --- |
| 21 Dec | Reading the brief and the sample data with local scripts, the TMS client, write-back, first conversation engine, deployment |
| 22 Dec | Fourteen languages, random-conversation testing, desk actions, checks against the live TMS sandbox |
| 23 Dec | Everyday messages, live updates, notifications, the Sarvam reading. ChatGPT Codex reviewed the brief against the repository and added speech privacy guards, outcome tracking, the no-login demo and the desk Copilot |
| 24 Dec | The customer app, the current design, playing 32 customers through the evaluator routes, cost per rescued shipment, voice calls in the app, the import of the TMS feed, spelling mistakes, Groq in the customer chat |
| 25 Dec | The current look of all pages, "call me" and "I got the parcel", addresses in every script, exact location, answers by email, the check of the courier's note, a look at [how other companies do it](docs/market.md), a call that broke on "Hello" (found in the live error log), quicker first answers, a person's call only after Relay's, the address from the current location, English replies in the customer's language, the proof of a booking, a guide for visitors with a local start that needs no key, and Ola Maps as an optional second map |
| 26 Dec | An outside audit of the code, reproduced point by point: no visit booked beside another channel's, opt-outs and corrections in ordinary words, an evaluator that waits for the TMS, 371 chats in new wording, results of deliveries read by itself. A demo that works while the sandbox is out. A booking that nobody kept is booked again by Relay, where it used to go to the team. A second round on stale bookings, opt-outs during a write and proof of what the TMS did. Forty chats against a TMS that fails and loses its answers. Open pages that let a free database sleep. "The address is right, nobody came", an address inside a sentence, and two wishes in one message |
| 27 Dec | A yes in the customer's own words, house numbers in English chats, another address in any case and taking it back. Reminders and hand-overs on time with no page open, where a check with the real queue package showed before the release that the queue got no permission. After the release a live check found two faults of machines that Vercel starts and pauses |

**What the AI got wrong, and how it was found**

- "Yes, I know" to "Return this parcel?" returned it. The author's own set of 208 replies found it. The rule now accepts only a plain yes, and 1370 replies in 14 languages are permanent tests.
- After a booked time had passed, "which other day should I choose?" was passed to a person. A Telugu chat on the live site showed it. Relay now offers the open days itself.
- After a corrected address, a customer who named a day was passed to a person. Playing 32 customers on the live site found it.
- Prepaid was still offered when a brand had switched it off. A check of each brand setting against the TMS sandbox found it.
- A landmark was read in only 60 of 188 ways to write it, and "పుణె" was no city. Playing five failure reasons in 14 languages on the live site found both. Now it is 186 of 188.
- "Yes, call me first before you book it" was booked, and "please opt me out" was missed, although 300 of 300 samples passed. A second AI assistant's audit found both. The samples hold only 130 different message sequences, so chats in new wording are now scored before anything is fixed.
- That rule was then too strict: "yes, I'm around all evening" was asked again. A first fix with longer word lists helped with the author's own sentences and with none of 78 new ones. Closed topics replaced the lists, and the new sentences also showed that "haan, papa ke ghar bhej do" (send it to father's house) had been booked.
- Two new rules were too eager: "no cash right now, come on Monday" was asked to pay online, and "Old Airport Road" lost its name. The full test run and a list of street names caught both before the release.
- The Groq key was used by the desk only, and after a booking the chat gave one sentence to every message. The author found both by chatting on a phone.

No customer data from the pilot pack was given to an outside model by Relay. The pack is not in this repository or its history.
