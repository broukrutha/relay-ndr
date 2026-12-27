# Dellivery NDR rescue pilot

**Pilot decision.** Start with missed contacts and address problems. Together they account for 1,219 of the 2,000 failed attempts in the sample, about 61%. Ask customers for the missing detail in their language, confirm it and update the courier’s system before the next run.

## What happens today

About 18% of cash-on-delivery shipments fail on the first attempt. The courier files a non-delivery report (NDR) in the transport management system (TMS). A 40-person team in Gurugram works through a spreadsheet, calling customers one at a time. They reach about 35%, often after a return has already started. Each return to origin (RTO) costs the brand ₹150–₹200.

The **customer** needs a simple way to correct the problem. The **courier** needs one accurate instruction. The **operations team** needs the history and a way to intervene. The **brand** needs fewer returns without unauthorized promises.

## Five-day scope

| Failure in the pilot pack | Reports | What Relay asks or does |
| --- | ---: | --- |
| Customer unreachable | 757 | Ask when someone will be home. |
| Address issue | 462 | Collect the street, landmark, city and PIN. Check serviceability. |
| Later delivery requested | 270 | Offer eligible dates and times. |
| Customer refused | 266 | Check whether the customer recognizes the order and confirm a firm refusal. |
| Cash unavailable | 245 | Offer a prepaid link when the brand allows it. |

Start from the recorded language and adapt to the reply. The language field is missing in 31% of the reports. Prioritize English, Hindi, Hinglish and Tamil. Read back each proposed change and ask again after a correction. The desk can take over any case.

The pilot uses WhatsApp-style web chat and in-app calls. Direct WhatsApp messages, telephone calls, payment collection and changes to the courier’s own app are outside scope.

## Risks and decisions

- **Wrong or duplicate visit.** Allow today through three days ahead in India, excluding Sundays. Check the TMS before booking. Reuse the same key after a lost response and escalate conflicting evidence.
- **Late contact.** Poll for missed reports, stay within 30 requests per minute per key and track untouched cases. About 38% of attempts occurred before 09:00 IST. Agree on quiet hours with each brand.
- **Customer trust.** Mask personal details in prompts and logs. Send one reminder or in-app call before handoff. STOP blocks further contact. Close abuse politely. Never promise refunds, discounts or free delivery.

## What the ops head should measure

| Metric | Definition | Four-week target |
| --- | --- | --- |
| First contact | Time from failed attempt to first message. Count untouched overdue cases and track replies separately. | Every eligible case within 30 minutes |
| RTO rate | Returns divided by distinct shipments with a final status | From 31% to below 24% |
| Re-attempt success | Deliveries after verified bookings divided by verified bookings. Show pending outcomes separately. | Above 70% |
| Resolution time | Median time from attempted delivery to first resolution | Under two hours |

**Week one.** Start with one or two brands. Match a manual-call comparison group by brand, failure reason and attempt number. Give both groups equal follow-up time. Check the 31% baseline uses the same denominator. Review wrong bookings, duplicates, privacy incidents and post-STOP contact daily. Pause an affected flow on any safety incident. Track feed delay, operator time and [cost per rescue](runbook.md#cost-model).

Sources are the client brief, kick-off call and pilot pack v1.1. With a private copy, reproduce the counts from the repository root using `python3 -I tools/profile_pilot.py private/pilot`.
