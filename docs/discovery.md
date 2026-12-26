# Discovery: Dellivery NDR rescue pilot

Sources: client brief, kick-off transcript and pilot pack v1.1, read with `tools/profile_pilot.py` (totals only).

## Problem

About 18% of COD shipments fail the first attempt. A 40-person desk in Gurugram calls these customers from a spreadsheet, many of whom answer in Hinglish, Hindi or Tamil. It reaches about 35%, usually after the courier has marked the return. Each return (RTO) costs the brand ₹150–200, and brands are leaving over it. Calls one by one come too late. So Relay writes to every customer at once and leaves the desk the cases that need a person.

RTO is 31% today on the pilot brands. With 18% failing the first time, that can hardly mean all COD parcels. We read it as 31% of the parcels that failed at least once, and ask the client to confirm. On 2,000 such parcels, going to 24% means 140 fewer returns, or ₹21,000–28,000.

## Who needs what

Customers look under **My orders** in the company's app, or in a message. They need one clear question in their language and a way to stop. Operators need a timeline, a queue of exceptions and takeover. Brand managers set the allowed actions and the wording. The ops head needs proof that fewer parcels come back for less than it saves.

## Where to start

Of 2,000 failed attempts across ten brands, 38% were unreachable and 23% had address problems: together 61%, so these two come first. Future delivery (14%), refusal (13%) and cash not ready (12%) made up the rest. Half were second attempts. 31% of records name no language, so Relay follows the reply.

## Pilot workflow and boundaries

1. Poll the TMS. The customer's app shows the missed order, where they pick a new time, correct the address, switch to prepaid or return it. A chat from the same order, in English, Hinglish, Hindi or Tamil, asks for the detail that this failure needs. Relay writes by itself only where the worker runs with the brand's TMS key (`RELAY_POLL_KEY`). Without it, as in the demo, an operator imports the list and starts the chats.
2. Read the date and slot, address, prepaid switch or return back for a yes. Check the PIN code first. Offer dates through day three, excluding Sundays. Never guarantee a delivery time, discount or refund.
3. On confirmation, write once and verify against the TMS timeline. If a reply is lost, look for the action's reference before sending again. Hand uncertain results and a new time after a booking to the desk.
4. Send at most one reminder, as a message or a call in the app. Close abusive conversations politely. Suppress further contact after STOP. Agree on quiet hours before rollout, since 38% of attempts occurred before 09:00 IST.

**Left out:** WhatsApp delivery, calls over the phone network, collecting payment, changes to the courier app. Payment links come from the TMS.

| Decision | Given up for it |
| --- | --- |
| Five failure reasons, each finished end to end | Damaged goods, exchanges and refunds go to a person |
| Fixed replies, only a plain yes writes | Less natural small talk |
| Chat first, then a call by Relay, then a call by a person. Calls ring inside the app | Customers without the app are not called |
| Ask the TMS for new NDRs, 30 requests a minute | A few minutes' delay against the webhook, which drops events |

## Risks

| Risk | What limits it |
| --- | --- |
| The TMS books, but its reply is lost, and the parcel is booked twice | One stored key per change. Read the shipment timeline before sending again |
| The assistant misreads a date or takes a doubtful reply for a yes | Read the date back. Write only after a plain yes. Track wrong bookings daily |
| Customers feel spammed, or are contacted after STOP | One reminder, then a person. STOP is decided by fixed rules, not by a model |
| Personal data reaches an AI provider or a log | Mask names, numbers and addresses before any call. Log no message text |

## Who takes over, and how fast (proposed)

| Case | Who | Within |
| --- | --- | --- |
| The customer wants a person, complains, or stays unclear | Desk agent on shift | 15 minutes in desk hours |
| The TMS result stays uncertain, or another channel has booked | Shift lead, with the TMS owner | 30 minutes |
| Wrong booking, message after STOP, personal data exposed | Ops head and engineer on call | At once. Automation for the brand pauses |

## Four-week decision

Compare with a group called by hand: same brands, reasons and attempt numbers, equal time to follow up.

- RTO below 24%: returns divided by unique NDR shipments with a final status. Pending ones are shown beside it.
- Re-attempt success over 70%: deliveries after verified bookings divided by all verified bookings, pending ones included.
- First outreach within 30 minutes, median verified resolution under two hours. The clock starts at the failed attempt in the TMS, or at the import for a list imported by hand. Deliveries nobody has written to yet are counted too.
- Cost under ₹10 per confirmed rescue: messages, models, hosting and desk time. A rescue counts once the TMS reports the delivery. Until then it is an estimate: ₹5.93 at three minutes of desk time per case with a person, ₹10.08 at six. The desk's time decides it.

## Week one

Every day: wrong bookings, double bookings, messages after STOP and personal data exposed, all with the target zero. Also late reminders, a stale feed, and misread replies with a native speaker.
