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
| 1:40 | Terminal: `pytest tests/integration/test_writeback.py -k commit_then_500 -v` | "The TMS applied the booking and the reply was lost. Relay marks it uncertain, checks the timeline for its own reference after a restart and finds the booking. It never sends a second one." |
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

The worker looks for one eligible booking every 20 seconds. A scheduled tick checks up to three with time left after higher-priority work. Checks start on the scheduled IST date, at least 30 minutes after verification. They repeat at most every 30 minutes per shipment for seven days after verification while the key is valid. Opt-outs and cancelled bookings are excluded. Background checks yield once 18 requests have used the key’s rolling minute. A large queue needs monitoring and manual checks. No delivery estimate is evidence of a final result.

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

## Day-one tradeoffs

- **Deterministic understanding first.** Rules are predictable and auditable in 14 languages, but they miss phrasings nobody wrote down. Unknown turns get a clarifying question, never a guess, and the desk sees everything.
- **Customer told on acknowledgement.** A 2xx from the TMS is enough to say "booked". Verification against the timeline continues in the background. An acknowledged write that never appears goes to the desk after eight checks.
- **Serverless hosting.** The daily cron, active visitors and GitHub schedule advance existing cases. The evaluator also attempts each write synchronously.
- **Shared desk token.** Simple for a pilot. Production needs named operator identities and expiring customer links.

## Week-one guardrails

- Start with one or two brands and leave `RELAY_POLL_KEY` unset until outreach volume is agreed.
- Review every escalation daily, and treat any message after STOP as a severity-one incident.
- Track duplicates (more than one live re-attempt per NDR, also blocked by a database constraint), false reschedules, privacy incidents and post-STOP messages, alongside contacted, replied, resolved and delivered.
- Keep `RELAY_STOP_ACK` and brand language settings fixed during the week, so results stay comparable.

## Three largest remaining risks

1. **Lost responses.** The public deployment completed a sandbox booking. Repeat the controlled lost-response drill before expanding the pilot.
2. **Unseen phrasings.** The 300 samples were used during development. Agreement on them says little about new phrasings, especially outside English. No native speaker has reviewed the wording.
3. **Operational access.** One shared desk token spans all tenants, and customer chat links do not expire. Both are fine for a supervised pilot and not for production.

## Idle maintenance

The production workflow in `.github/workflows/maintenance.yml` requests a pass every five minutes once on main. It uses a short-lived GitHub identity scoped to the workflow, project, branch, event and audience. It has no checkout step or desk access. Scheduled runs can be delayed. If a scheduled run fails, check Actions → Relay maintenance → Run workflow on main. Verify the response counts for actions, followups and notices. Zero is normal when nothing is due.

A 404 indicates a different deployment or missing Vercel system variables. For 401 check the GitHub repository ID, workflow path, audience and branch. For 503 check issuer connectivity and retry. Never log the token. A trusted operator can still use the existing authenticated `POST /api/cron/tick`. This scheduler does not collect new NDR pages. The desk's **Import** reads them on request. Continuous feed ingestion needs the separate worker with an approved tenant key.
