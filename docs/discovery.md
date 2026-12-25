# Discovery: Dellivery NDR rescue pilot

Sources: client brief, kick-off transcript, pilot pack v1.1. Data figures come from `python3 -I tools/profile_pilot.py private/pilot` (aggregates only).

## Problem

About 18% of COD shipments fail the first attempt. Each return (RTO) costs the brand ₹150–200, and brands are leaving over it. RTO is 31% today.

## Today's process

1. An attempt fails. The TMS lists it with the courier's reason.
2. A 40-person desk in Gurugram calls customers from a spreadsheet. Many answer in Hinglish, Hindi or Tamil.
3. It reaches about 35% of them, usually after the courier has marked the return.
4. Depending on the answer, the desk arranges a new slot, asks for house number, landmark and PIN code, has a payment link sent, or marks the return. A PIN code is often wrong.

Calls one after the other come too late for most parcels. So Relay writes to every customer at once and leaves the desk the cases that need a person.

## Who needs what

Customers look for a missed delivery where they look for every order: under **My orders** in the company's app, or in a message. They need one clear question in their language and a way to stop contact. Operators need a timeline, an exception queue and immediate takeover. Brand managers control allowed actions and wording. The ops head needs evidence that fewer parcels come back and that savings exceed costs.

## Where to start

Of 2,000 failed attempts across ten brands, 38% were unreachable and 23% had address problems. Future delivery (14%), refusal (13%) and cash unavailable (12%) made up the rest. About half were second attempts. Deduplicate by tenant and NDR ID, then count final shipments by tenant and AWB. Language was absent on 31% of records, so adapt to the reply. Of 300 sample conversations, 21 had no reply and 11 required rejecting a PIN.

## Pilot workflow and boundaries

1. Poll the TMS. Show the missed order in the customer's app, where they can pick a new time, correct the address, switch to prepaid or return it. Open a private chat from the same order in English, Hinglish, Hindi or Tamil, and ask for the detail that this failure needs.
2. Confirm the absolute date and slot in IST, corrected address and landmark, prepaid switch or return. Check PIN serviceability. Offer dates through day three, excluding Sundays. Never guarantee a delivery time, discount or refund.
3. On confirmation, write once and verify against the TMS timeline. If a response is lost, reconcile using the same action reference. Hand uncertain results and a new time after a booking to the desk.
4. Send at most one reminder, as a message or a call in the app. Close abusive conversations politely. Suppress further contact after STOP. The sample policy acknowledges STOP once. Agree on acknowledgement and quiet hours before rollout, since 38% of attempts occurred before 09:00 IST.

**Left out:** WhatsApp delivery, calls over the phone network, collecting payment, changes to the courier app. Payment links come from the TMS.

| Decision | Given up for it |
| --- | --- |
| Five failure reasons, each finished end to end | Damaged goods, exchanges and refunds go to a person |
| Fixed replies, only a plain yes writes | Less natural small talk |
| Chat first. A voice call rings inside the app: when the customer asks, when the desk chooses it, or in place of the one reminder | Customers without the app are not called |
| Ask the TMS for new NDRs, 30 requests a minute | A few minutes' delay against the webhook, which drops events |

## Risks

| Risk | What limits it |
| --- | --- |
| The TMS books, but its reply is lost, and the parcel is booked twice | One stored key per change. Read the shipment timeline before sending again |
| The assistant misreads a date or takes a doubtful reply for a yes | Read the date back. Write only after a plain yes. Track wrong bookings daily |
| Customers feel spammed, or are contacted after STOP | One reminder, then a person. STOP is decided by fixed rules, not by a model |
| Personal data reaches an AI provider or a log | Mask names, numbers and addresses before any call. Log no message text |
| Bookings rise but deliveries do not | Count a rescue only when the courier confirms delivery |

## Four-week decision

Compare similar brands, reasons and attempt numbers with a manual-call control using equal follow-up windows. Confirm the client's 31% baseline denominator before claiming impact.

- Target RTO below 24%. Divide returns by unique NDR shipments with a final status. Track pending shipments alongside the rate.
- Target over 70% reattempt success. Divide deliveries following verified bookings by all verified bookings, including pending ones.
- Aim for first outreach within 30 minutes and median verified resolution under two hours from the failed attempt. Track replies separately from outreach.
- Divide messaging, model, infrastructure and operator costs by confirmed rescues. Flag above ₹10. Until deliveries are confirmed, show an estimate with its assumptions. Delivery after contact alone does not establish incremental impact.

## Week one

Review wrong bookings, duplicate actions, messages after opt-out and PII incidents daily. Pause affected automation on any incident. Check stale feeds, reminder lag and throttling. Ask native speakers to review misread dates and short replies. Agree with the desk lead on handoff times and with the TMS owner on key retention.
