# Relay runbook

This runbook covers a short demo, how to handle a wrong booking, the cost model and the first week of rollout. Every example uses synthetic shipments. Never demo with pilot rows or real customer details.

## Demo in four minutes

Run it on the deployment. Open [the app](https://relay-ndr.vercel.app/) in a narrow window and choose **Operations desk** there for a second one. Both show the same test shipments. (On the local stack, use the desk and the customer's chat, see [local demo](local-demo.md).)

| Time | Show | Say |
| --- | --- | --- |
| 0:00 | App → **My orders** → language *Hinglish* → open the missed order | "This is the company's app. One delivery was missed. The customer sees why, and only the days and slots the courier can still serve. Most people finish here with two taps." |
| 0:15 | **Chat with us** | "Everyone else writes. The chat opens over the order, in the customer's language, with the courier's reason." |
| 0:30 | Customer: `kal nahi, parso shaam ko` | "A correction: not tomorrow, the day after, evening. Relay reads it back as an absolute date and asks for a yes. Nothing has been written yet." |
| 0:45 | Customer: `haan` → desk timeline → **How it was booked** | "One confirmed proposal, one stored idempotency key, one TMS write. And if anybody ever says we booked the wrong time: what the customer wrote, what we read back, their yes, what we sent and what the TMS has now, next to each other." |
| 1:10 | App → **Add a test order** → *Address was not complete*, language *Hindi* → chat. Customer: `फ्लैट 9, टेस्ट रोड, पिन 11004` | "A five-digit PIN is refused locally in Hindi, and nothing goes to the courier. A six-digit PIN is checked against the TMS pincode service before we propose the address. On a phone, **Use my current location** fills in the street, area and PIN, and the customer adds the house number." |
| 1:40 | Desk → **New test shipment** → tick **Lose the TMS's reply to the first change** → **Create shipment** → **Answer as the customer**: `Monday evening`, `yes` → shipment record → **How it was booked** | "The TMS made the booking, and its reply never arrived. The record shows it: result unknown, then found on the TMS timeline by our own reference. Sent once, and the TMS holds one booking." This runs in Relay's own test TMS, because nobody can make the sandbox lose a reply. The same after a restart: `pytest tests/integration/test_writeback.py -k commit_then_500` |
| 2:10 | Same chat, customer: `किसी इंसान से बात करनी है` → desk, **Needs action** → **Change address** → fill in the four fields → **Save address** | "The customer asked for a person, so the case is first in the queue with the reason. The operator makes the change through the same single write. Relay tells the customer in Hindi, and the phone shows it at once. An operator who does not read Hindi writes English, sees the Hindi and what it says, and presses **Send in Hindi**." |
| 2:35 | Desk → **Start AI call** (on another open order) → answer in the customer's window, say `kal shaam` | "Someone who does not type can talk. It is the same conversation: the same read-back, the same plain yes. Relay calls in place of the one reminder." |
| 2:45 | A third order → **Start AI call** → decline → customer writes `I want to talk to a person` → **Back to the desk** → **Call manually** | "Relay always tries first, and the server holds to that. Only what it cannot settle costs a person's time, and that person knows before the first word when Relay called, what was said and what is still open. The two browsers talk directly; nothing is recorded." |
| 2:50 | Desk → **Import** | "The TMS gives 50 at a time and 30 requests a minute. Relay reads all 2,000 inside that limit, asks again when a page fails, and goes on where it stopped." |
| 3:00 | Customer: `STOP` | "STOP is immediate. Unsent writes are cancelled, the opt-out is recorded in the TMS and nothing more is sent, including reminders." |

## Incident: a wrong booking

**Scenario.** The ops head reports that a customer was booked for Saturday morning but says they asked for Saturday evening.

1. **Contain (minutes).** Open the conversation on the desk and **Take over** so the assistant stops replying. A booking is only a request for another attempt. If the courier has not attempted yet, correct the slot through the TMS with an operator-confirmed change. Relay sends changes made after booking to the desk rather than making a second automatic write.
2. **Look at the evidence.** In the shipment record press **How it was booked**. It puts five steps below each other: what the customer wrote, what Relay read back, their yes, what Relay sent with its `RL-…` reference, and what the TMS has at this moment. The line above them says where two of them differ:

   | What it says | Where the fault is |
   | --- | --- |
   | Booked as agreed, and the TMS still has it | After the booking: the courier. Or the customer meant something else than Relay read back and agreed to it. The first two lines show that |
   | Changed in the TMS afterwards, and not by Relay | At the courier partner, with the time of the change |
   | Relay sent something else than was agreed | In Relay's write path |
   | The TMS recorded something else than Relay sent | In the TMS |

   **Copy for the courier partner** gives the facts and times without anything the customer wrote.
3. **Coordinate.** Tell the customer through the desk what will happen, in their language. Tell the courier partner through the usual channel. Never promise a refund or discount.
4. **Scope.** Find other cases with the same pattern. Search events for the same template and slot, and query `actions` for re-attempts whose payload slot differs from the slot mentioned in the confirming message. Count affected shipments that have not been attempted yet and fix those first.
5. **Explain the cause** in one sentence an ops lead can repeat. For example: "a Hinglish phrase meaning evening was read as morning when it followed a time".
6. **Test the fix.** Add the exact phrasing as a failing synthetic regression test in `backend/tests`. Fix the parser or policy, run the full suite and the 300-sample replay, then deploy.
7. **Monitor.** For a week, review false reschedules daily: bookings changed by operators within 24 hours, broken down by language and template.

### What to say to the ops head

> I’m taking this shipment out of automation while we check the customer’s words, the slot we read back, their confirmation and the courier’s current record. I’ll ask dispatch to hold the wrong slot if there’s still time. We’ll confirm what the customer wants before any correction. In 30 minutes I’ll report what changed, how many other shipments could be affected and whether we’ve paused that flow.

### Reading the desk

**Pilot targets** starts the clock at the courier’s attempt, including imported backlogs. The denominator is valid timed contacts plus overdue uncontacted cases. A case inside its first 30 minutes stays out until contacted or late. Missing or future timestamps are excluded. The original `within_30m` API field remains available for measuring time since import among contacted cases. Use `outreach.on_time_pct` for the pilot.

The latest attempt owns the shipment outcome. A newer failure removes the previous booking from the projected delivery count. Explicit TMS returns enter the final count on write or reconciliation. Delivery credit requires TMS evidence. Operators can refresh a result, including a later correction.

The worker or a scheduled pass checks one eligible booking at most every 30 seconds across processes. Checks start after the booked slot ends in IST and repeat at most every six hours per shipment through the fifth day after the booked date, while the key is valid. Practice accounts, opt-outs, superseded attempts and pending returns are excluded. Background reads yield when the key has used 24 requests in the rolling minute. Watch the size of the queue and refresh urgent cases by hand.

## Cost model

The desk shows **Cost per rescued shipment** under **Pilot targets**, and the Copilot answers it. Until you enter your real spend it is an estimate, and it says so.

**Estimate** = (messages × message price + model tokens × token price + speech in calls + cases with a person × desk time) ÷ (deliveries the TMS confirmed + 70% of the re-attempts still open). Every chat counts, also those that end without a booking.

| Part | Price used | Where it comes from |
| --- | --- | --- |
| Message to the customer | ₹0.145 | A WhatsApp utility message in India, the higher of two published resale prices ([₹0.145](https://m.aisensy.com/blog/whatsapp-pricing-update-october-2026/), others list ₹0.115), before GST. Check it against Meta's own rate card. The web chat in use today costs nothing per message |
| Language model | ₹25 per million tokens | Sarvam 105B, [price of output tokens](https://docs.sarvam.ai/api/pricing), used for all tokens of both companies. Input is cheaper |
| Speech in a call | ₹30 per hour of speech to text, ₹20 per 10,000 characters read aloud (₹30 in Malayalam and Odia, which the faster voice does not speak) | Sarvam, [published prices](https://docs.sarvam.ai/api/pricing). About ₹1 for a call that ends in a booking. The browser's own speech costs nothing |
| Case with a person | ₹6 | **An assumption:** three minutes at ₹2 a minute. Replace it with your own figure |
| Open re-attempt | 70% of a delivery | The brief's target. **An assumption** until outcomes are in |
| Hosting | Not included | A fixed monthly fee, not a cost per case |

**On the 300 sample conversations:** 831 messages (₹120) and 47 cases with a person (₹282) for 97 re-attempts, 68 of them assumed delivered: **₹5.93 per rescued shipment**, against a limit of ₹10. Corrected addresses and switches to prepaid also rescue shipments but are left out of the count. At six minutes per case the figure is ₹10.08, so the desk's time decides it, not messages or the model. Run it with `RELAY_SAMPLE_FILE=<the file> pytest -s tests/test_replay.py`.

**Actual cost.** Set `RELAY_TOTAL_COST_INR` to the spend for the same cases. The desk then divides it by the deliveries the TMS confirmed and shows that figure instead.

Judge the ₹10 limit only when every shipment in the group has a final status. To know how many deliveries Relay added, compare with a matched group handled the old way.

## Three questions from the operations head

**"You booked the wrong time. What happened?"** "I am sorry. That parcel is now in your team's hands, and Relay stays silent on it. Here is what happened, in order: what the customer wrote, what we read back, the yes, what we sent, and what the TMS has now." Press **How it was booked** and read the line on top. "So it was us [or the courier, or a change made elsewhere at 14:10]. We tell the customer today and correct the time with the courier. We looked for the same pattern and found [number] more. The sentence that misled us is a permanent test since this morning." Then stop talking. Promise no compensation.

**"What did you leave out, and why?"** "Two reasons make up 61% of the failures: nobody reached, and a wrong address. We finished those and the other three end to end instead of starting more. There is no WhatsApp sending and no phone line: chats and calls run in your app, so a customer without the app is not reached yet. Rules decide and a model only helps with odd wording, so replies are less chatty, but nobody gets a refund promised by a machine. And we ask the TMS for new failures instead of waiting for its webhook, which costs minutes and misses nothing."

**"How will we know in week one?"** Read these every day, for one or two brands, beside a group that is called by hand:

| Figure | Aim | Stop and look when |
| --- | --- | --- |
| Double bookings, wrong bookings, messages after STOP, personal data exposed | 0 | There is one |
| First message within 30 minutes, of **all** failed deliveries | 100% | Below 90%, or anything under **Overdue** |
| Median time to resolve | Under 2 hours | Above 4 |
| Share of cases that need a person | About 16%, as in the samples | Above 30%. At three minutes each, a rescue then costs more than ₹10 |
| Bookings the TMS confirmed, and deliveries after them | Above 70% delivered | Not before enough of them have ended |

Return rate and cost per rescue need three to four weeks, because a parcel needs days to end one way or the other. The limits in the last column are our proposal, not the client's.

## Day-one tradeoffs

- **Deterministic understanding first.** Rules are predictable and auditable in 14 languages, but they miss phrasings nobody wrote down. Unknown turns get a clarifying question, never a guess, and the desk sees everything.
- **Customer told on acknowledgement.** A 2xx from the TMS is enough to say "booked". Verification against the timeline continues in the background. An acknowledged write that never appears goes to the desk after eight checks.
- **Serverless hosting.** A delayed queue message wakes Relay for the next deadline, also with no page open. Open pages, customers' messages, GitHub's schedule and a daily cron do the same work, so a failed queue costs time and nothing else. The evaluator route runs each write before it answers.
- **Shared desk token.** Simple for a pilot. An exception to a brand's rule asks for a name, but the name is typed, not proven. Production needs named operator identities and expiring customer links.

## Week-one guardrails

- Start with one or two brands and leave `RELAY_POLL_KEY` unset until outreach volume is agreed.
- Review every escalation daily, and treat any message after STOP as a severity-one incident.
- Track duplicates (more than one live re-attempt per NDR, also blocked by a database constraint), false reschedules, privacy incidents and post-STOP messages, alongside contacted, replied, resolved and delivered.
- Keep `RELAY_STOP_ACK` and brand language settings fixed during the week, so results stay comparable.

## Three largest remaining risks

1. **Two writers.** A lost reply is safe. But another system that books in the same second as Relay makes a second booking, because the TMS has no conditional write. Relay sees it and tells the desk. Ask the TMS owner for one.
2. **Unseen phrasings.** The 300 samples were used during development. Ordinary chats in new wording were right in 173 of 208 cases at first, then in 46 of 52 and 63 of 71 of two later sets. Expect one chat in six to nine to need one more question or a person. No native speaker has reviewed the wording.
3. **Operational access.** One shared desk token spans all tenants, and customer chat links do not expire. Both are fine for a supervised pilot and not for production.

## Idle maintenance

For the pilot, watch `delayed_work` on [/healthz](https://relay-ndr.vercel.app/healthz): the queue's last delivery and its last failure. If it fails, use a continuously running worker or the [optional two-minute timer](deploy-vercel.md#keeping-reminders-on-time-when-nobody-has-the-app-open). Monitor the time between passes as well as the result of each pass.

The production workflow in `.github/workflows/maintenance.yml` requests a pass twice an hour once on main. More often would keep a free database awake all month ([limits](deploy-vercel.md#what-the-free-plans-allow)). It uses a short-lived GitHub identity scoped to the workflow, project, branch, event and audience. It has no checkout step or desk access. Scheduled runs can be delayed. Verify the response counts for actions, followups, notices and outcomes. Zero is normal when nothing is due.

**The email "Relay maintenance: run failed"** means that a pass was made and changes or reminders are still more than ten minutes late, or that the site did not answer. Open [/healthz](https://relay-ndr.vercel.app/healthz): `background` shows the seconds since the last pass, how many are late and the age of the oldest. Open the desk: under the safety figures, **Overdue** counts the same for its cases. If the TMS is out, wait: the changes go out when it answers. Otherwise start Actions → Relay maintenance → Run workflow on main.

A 404 indicates a different deployment or missing Vercel system variables. For 401 check the GitHub repository ID, workflow path, audience and branch. For 503 check issuer connectivity and retry. Never log the token. A trusted operator can still use the existing authenticated `POST /api/cron/tick`. This scheduler does not collect new NDR pages. The desk's **Import** reads them on request. Continuous feed ingestion needs the separate worker with an approved tenant key.
