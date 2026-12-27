# Relay operations runbook

[Demo](#demo-in-four-minutes) · [Wrong booking](#incident-a-wrong-booking) · [Cost model](#cost-model) · [Week one](#week-one-guardrails) · [Late reminders](#idle-maintenance)

## Demo in four minutes

Open the [customer app](https://relay-ndr.vercel.app/) and the [operations desk](https://relay-ndr.vercel.app/desk) in two tabs of the same browser profile. Use fictional details and a new test shipment for each scenario. A customer chat link gives access to that conversation, so keep it private.

| Time | What to show | What to check |
| --- | --- | --- |
| 0:00 | Open the missed delivery. Choose **Chat with us**. | The first message matches the courier’s reason and the customer’s language. |
| 0:30 | Pick an available date. Ask for morning, then change to evening. Reply `haan` after checking the new summary. | Nothing was booked before confirmation. **How it was booked** shows the evening slot and one effective booking. |
| 1:15 | On the desk choose **New test shipment** and **Lose the TMS's reply to the first change**. Choose **Answer as the customer**, request an available slot and confirm it twice. | Relay’s simulator applies the change and drops the first response. The timeline shows the recovered booking with its `RL-` reference. |
| 2:15 | Create an incomplete address case. Enter a five-digit PIN, then correct it. | The invalid PIN cannot be submitted to the courier. A six-digit PIN must also be serviceable. |
| 2:50 | Ask for a person. Choose **Take over** on the desk, send a reply and then **Hand back to Relay**. | The team sees earlier messages. Automated replies pause during takeover. |
| 3:30 | On another open case send `STOP` and then `hello`. | Under the silent policy there are no further messages. The opt-out appears in the record. |

For more time, try **Import** to see paginated reports or **Start AI call** with the customer’s app open. Imports alone contact nobody. Calls depend on availability, brand rules and quiet hours. [Local demo](local-demo.md)

## Incident: a wrong booking

A customer says “I asked for Saturday evening. Why is the courier coming in the morning?”

### What to say to the ops head

> I’ll take over this case now and ask dispatch whether they can hold the morning visit. I’ll compare the customer’s request, the slot we read back, their confirmation and the courier’s record. Before changing anything, I’ll confirm the right slot with the customer. In 30 minutes I’ll report what we found, how many other shipments might be affected and whether we need to pause this flow.

### What to do

1. **Contain the issue.** Choose **Take over**. This pauses replies. It does not cancel a visit already in the TMS. Ask dispatch to hold the visit if possible.
2. **Find the first mismatch.** Open **How it was booked**. Compare the customer’s original words, the proposal, the confirmation, the payload sent and the current shipment. Use **Check in TMS** to refresh the result.
3. **Agree on one correction.** Respect any opt-out. If contact is permitted, confirm the exact date and slot in the customer’s language. Coordinate with dispatch before replacing an active visit. Avoid submitting another booking while the first is uncertain.
4. **Check other shipments.** Look for the same wording, language, date and template. Prioritize parcels that have not left for delivery. Pause the affected flow if there is a pattern.
5. **Close the loop.** Record what changed and verify the final TMS slot. Share the redacted **Copy for the courier partner** summary if needed. Add an invented regression example, repeat the [recovery tests](local-demo.md#test-recovery-under-failure) and monitor corrections for a week.

| First mismatch | Investigate |
| --- | --- |
| Request and read-back differ | Language parsing, relative dates or a missed correction. |
| Confirmed proposal and sent payload differ | Proposal version, ordering of customer messages and write logic. |
| Payload and TMS receipt differ | Courier integration or an external booking. Compare references and timestamps. |
| Receipt matches, current booking differs | Later changes on the TMS timeline. |
| All records agree | Ask what happened during dispatch. Avoid assigning blame before the courier confirms it. |

Never promise a refund, discount or free delivery.

### Reading the desk

| Figure | How to interpret it |
| --- | --- |
| Contacted / replied | A first message and a customer response are separate events. |
| First contact within 30 minutes | **Pilot targets** uses time since the courier’s failed attempt. Include overdue untouched cases. Exclude missing or invalid times. Use `outreach.on_time_pct` for this measure. |
| Resolved | A case reached a resolution. The parcel may still be in transit. |
| Rescued % | Distinct delivered shipments divided by distinct shipments with a checked final status. Only the latest attempt owns the outcome. |
| Re-attempt success | Confirmed deliveries after verified bookings divided by all verified bookings. Show pending outcomes beside the rate. |
| Median resolution time | Time to first resolution from the failed attempt, falling back to conversation start if the attempt time is absent. |

After a booked slot ends, background work can check eligible shipments for a final outcome. Each shipment is checked at most once every six hours through the fifth day after the booking date. The maintenance process skips practice accounts, expired credentials, opt-outs, superseded attempts and pending returns. Use **Check in TMS** when an operator needs an immediate update.

## Cost model

**Pilot targets** shows an estimate until the operator supplies actual spending for the same group of shipments. The estimate includes every chat, including those that ended without a booking.

| Pilot replay input | Calculation |
| --- | ---: |
| Outgoing messages | 909 × ₹0.145 ≈ ₹131.81 |
| Desk time | 125 handoffs × 3 minutes × ₹2 = ₹750 |
| Expected deliveries | 97 pending bookings × 70% = 67.9 |
| Estimated cost per rescue | ₹881.81 ÷ 67.9 ≈ **₹12.99** |

The 27 December replay after [the follow-up changes](https://github.com/broukrutha/relay-ndr/pull/17) used offline rules. The earlier [₹5.93 estimate](evidence.md#submission-checks) used 831 messages and 47 handoffs. The updated replay includes reminders and handoffs for customers who still need a delivery time after an address or payment change.

The new estimate exceeds the ₹10 target. At six minutes per handoff it rises to **₹24.03**. The replay recorded 97 bookings and no final delivery results. Measure actual handling time and successful deliveries during the pilot.

[The calculation](../backend/relay/ops/metrics.py) also includes model tokens and speech when used. It uses a messaging price assumption for comparison with WhatsApp, even though this pilot uses web chat. Fixed hosting is excluded from the projection. Replace the assumptions with the pilot’s actual charges.

**Where the prices come from.** ₹0.145 is a WhatsApp utility message in India, the higher of two [published resale prices](https://m.aisensy.com/blog/whatsapp-pricing-update-october-2026/) before GST. A language model counts as ₹25 per million tokens and speech as ₹30 per hour heard and ₹20 per 10,000 characters spoken, from [Sarvam’s price list](https://docs.sarvam.ai/api/pricing). A call that ends in a booking costs about ₹1. Three minutes of desk time at ₹2 a minute is our own assumption.

**Actual spending.** Set `RELAY_TOTAL_COST_INR` to the full spend for the same cohort to divide it by confirmed deliveries.

## Day-one tradeoffs

**Why start with missed contacts and addresses?** They account for 1,219 of 2,000 sample failures. The other three reasons also have a flow. In-app chat and calls let the team test customer decisions, safe write-back and takeover during a five-day placement. A wider launch requires channel reach, named operator accounts and expiring customer links.

**Where can it still fail?** New wording can require a clarification. A competing system can also book between Relay’s final read and write. Relay looks for the conflict and alerts the desk. Preventing that race requires a conditional write from the courier system.

## Week-one guardrails

Start with one or two brands. Compare against customers handled by the existing call team, matched by brand, failure reason and attempt number. Give both groups the same follow-up window. Agree on outreach volume, language settings and quiet hours before enabling automatic polling.

| Review daily | Pilot goal | Proposed response |
| --- | --- | --- |
| Wrong bookings, duplicates, privacy incidents or messages after STOP | Zero | Pause the affected flow on the first incident and investigate. |
| First contact within 30 minutes | 100% | Investigate below 90% or when work is overdue. Check feed latency and rate limits. |
| Median resolution time | Under two hours | Review the queue if it exceeds four hours. |
| Cases needing a person | Track by reason and language | Review wording and staffing if over 30% need help. |

After enough shipments finish, compare RTO rate, re-attempt success and actual cost per delivery with the manual group. The four-week targets are an RTO rate below 24% from a 31% baseline and re-attempt success above 70%. Review cost above ₹10 per rescue. [Discovery note](discovery.md)

## Idle maintenance

1. Open [health](https://relay-ndr.vercel.app/healthz). If `background.behind` is true, inspect `background.overdue.changes`, `first_reminders` and `handoffs`. These are more than ten minutes late. The older `reminders` field is the sum of first reminders and handoffs.
2. Look at `background.last_pass_s` and `delayed_work`. An old delivery time alone can mean nothing was due. A growing backlog or recent publication failure needs attention.
3. If the TMS is rate limiting requests, respect its cooldown. Inspect uncertain writes before retrying. Keep the original key and payload.
4. With authorization, an operator can run **Actions → Relay maintenance → Run workflow** on `main`. This processes real pending work. Recheck the overdue counts and the timeline afterward.

In production, the delayed queue wakes the app for pending deadlines. The [GitHub workflow](../.github/workflows/maintenance.yml) requests two passes per hour and Vercel Cron provides a daily fallback. Neither imports the feed. For continuous ingestion, use an approved account key with the [worker](../backend/relay/worker.py). See [deployment checks](deploy-vercel.md#how-background-work-runs-without-a-worker) for troubleshooting.
