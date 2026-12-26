# Dellivery NDR rescue pilot

Based on the client brief, kick-off call and pilot pack v1.1. Reproduce the aggregates with `python3 -I tools/profile_pilot.py private/pilot`.

## What to change first

About 18% of cash-on-delivery orders fail on the first attempt. The courier records a non-delivery report (NDR) in the transport management system (TMS). A 40-person team in Gurugram works through a spreadsheet, calling one customer at a time. They reach about 35%, often after the courier has marked the parcel for return. Each return to origin (RTO) costs the brand ₹150–200.

Start with missed contacts and address errors. Together they account for **1,219 of 2,000** failures across ten sample brands. The other reports describe requests for later delivery (270), refusal (266) and cash unavailable (245). About half the records are second attempts. Keep each attempt in the history and measure final outcomes once per account and shipment number (AWB).

## Five-day scope

- **Customers** need one clear question in their language. Start a private chat under the missed order. Use the preferred language when available and adapt to the reply. Language was absent in 31% of reports. Test English, Hinglish, Hindi and Tamil.
- **The desk** needs an exception queue, the whole shipment history and immediate takeover. Ask for a new day and slot, a complete address with landmark and serviceable PIN, or permission to switch to prepaid. The TMS sends any payment link. If a customer denies the order, check once and respect a firm refusal. Close abuse politely.
- **The courier** needs an accurate next run. Read back the exact change. Require explicit agreement and write once. Offer available slots from today through day three in IST, excluding Sundays. A correction requires fresh consent.
- **Brands** set language, tone and permitted actions. Never promise refunds, discounts or free delivery. Route exceptions to a person. The pilot uses in-app chat and voice. Carrier calls, WhatsApp delivery, payment collection and courier app changes remain outside scope.

## Risks and decisions

Poll because the webhook can drop events. Share the limit of 30 requests per minute across all users of a key. Persist one idempotency key per action. After a lost response, check the TMS before retrying. Send conflicting bookings to the desk. Ask the TMS owner about key retention and simultaneous changes made by other systems.

Keep phone numbers and addresses out of model requests and logs. Use silent STOP, record the opt-out and halt follow-ups. Allow one reminder or in-app call before handoff. Confirm quiet hours with each brand because 38% of attempts occurred before 09:00 IST.

## What the ops head should measure

| Measure | Definition and four-week goal |
| --- | --- |
| First contact | Send a first message within 30 minutes of the failed attempt. Include untouched overdue cases. Report customer replies separately. |
| RTO rate | Returns divided by distinct shipments with a final status. Confirm that the client's 31% baseline uses this denominator. Target below 24%. |
| Re-attempt success | Deliveries after verified bookings divided by all verified bookings. Target above 70%. Show pending outcomes separately. |
| Resolution | Median time from attempt to first resolution under two hours. Audit unverified writes separately. |
| Cost per rescue | Total messaging, model, staffing and infrastructure spend divided by confirmed deliveries. Investigate above ₹10. Label forecasts separately. |

**Week one.** Start with one or two brands. Compare against a manual-call group matched on brand, reason and attempt number with equal follow-up time. Review wrong bookings, duplicates, privacy incidents and post-STOP contact daily. Pause affected automation on any incident. Check feed lag, overdue reminders, throttling and handoff time with the desk lead. Have native speakers review ambiguous dates and short replies. Use the comparison group to estimate how many deliveries Relay added.
