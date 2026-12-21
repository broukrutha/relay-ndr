# RELAY: NDR rescue for Dellivery

India AI Open, Round 2, FDE Build challenge.

This README states the problem only. Design, architecture and code will follow in later pull requests.

## The problem

Dellivery delivers e-commerce orders for brands across India. About **18% of cash-on-delivery (COD) shipments fail on the first delivery attempt**. When that happens, the courier files a non-delivery report (NDR).

Today a 40-person NDR desk in Gurugram works these failures by phone, from a spreadsheet. The desk reaches about **35% of customers**, and usually only after the courier has already marked the shipment for return.

Each return-to-origin (RTO) costs the brand **₹150 to ₹200** in two-way freight. Brands are leaving Dellivery over RTO rates.

## What the pilot must do

1. **Reach every NDR customer within 30 minutes** of the failed attempt, on chat, in their own language.
2. **Fix what can be fixed:**
   - book a new delivery date and time slot
   - correct a wrong or incomplete address
   - switch the order from cash on delivery to online payment
3. **Write the outcome into the TMS** (Dellivery's transport management system), so the courier app shows it on the next run.
4. **Let the NDR desk see every conversation** and take over any one of them.
5. **Show the ops head how many shipments were rescued** and what each rescue costs.

## Why deliveries fail

Every NDR carries one of five reason codes. The mix across the 2,000 sample NDRs in the pilot pack, all of them COD:

| Reason code | Share |
|---|---|
| `CUSTOMER_NOT_REACHABLE` | 38% |
| `ADDRESS_ISSUE` | 23% |
| `FUTURE_DELIVERY_REQUESTED` | 14% |
| `CUSTOMER_REFUSED` | 13% |
| `COD_NOT_READY` | 12% |

About half of these NDRs are already on their second delivery attempt.

## Who the customers are

From the kick-off call with the ops head, the NDR desk lead and the TMS engineer:

- Customers in the north mostly reply in **Hinglish** (Hindi written in Roman script).
- Customers in Tamil Nadu mostly reply in **Tamil script**.
- Older customers in UP and Bihar write in **Hindi (Devanagari) script**.
- Some customers are angry or abusive. The desk ends those conversations politely.
- Some say "I never ordered this". Sometimes a family member placed the order. If the customer insists, the shipment goes back to the brand (RTO). The desk does not argue.

The 300 sample conversations are in English, Hinglish, Hindi and Tamil. The TMS gives a preferred language for most customers, but 31% of the sample NDRs have none. The reply language has to follow how the customer actually writes, including when they switch language mid-conversation.

## Business rules

| Situation | Rule |
|---|---|
| New delivery attempt | Today up to 3 days ahead. No Sundays. Slots are morning, afternoon or evening. |
| Wrong address | Collect the house number, a landmark and the pincode. Pincodes are often wrong, and the TMS rejects pincodes it does not serve, so check the pincode with the TMS before writing the address. |
| Cash not ready | The order can switch to prepaid. The TMS sends the payment link. |
| Customer refuses | Mark the shipment for return only when the customer clearly insists. |
| No reply | Send one reminder. If there is still no reply, hand the case to the desk. No spam. |
| Customer says STOP | Call the TMS opt-out endpoint. Never message that customer again. |

## Hard constraints

**The TMS is fragile.**
- The sandbox is slow, returns HTTP 500 errors, and goes down often. Do not break it.
- Rate limit: 30 requests per minute per API key.
- The NDR feed is paginated at 50 per page. A webhook exists but sometimes drops events, so the feed must be polled as well.

**Never double-book a re-attempt.** Couriers are penalised for it.
- Last quarter a vendor retried a reschedule, and a courier got the same shipment twice in one run.
- The TMS removes duplicate writes only when each write carries an `Idempotency-Key` header.
- A write can succeed in the TMS even when its response never comes back. A retry must never turn that into a second booking.

**Customer privacy is a legal requirement.**
- No customer phone numbers or addresses in third-party AI logs.
- Customers who say STOP must never be messaged again.

**Brands are sensitive about promises.**
- Nobody may promise refunds, discounts or free delivery. Last year a desk agent offered 10% off to save an RTO, and the brand billed Dellivery for it.

**Cost has to be justified.**
- The ops head wants the cost per rescued shipment. Above ₹10, finance needs a reason.

## Success in four weeks

| Measure | Today | Target |
|---|---|---|
| RTO rate on pilot brands | 31% | below 24% |
| Re-attempt success | not measured | above 70% |
| Median time to resolve an NDR | not measured | under 2 hours |
| Time to first contact after a failed attempt | usually after the return is marked | within 30 minutes |
| Customers reached | about 35% | every NDR customer contacted |
| Cost per rescued shipment | not measured | ₹10 or less, or a case for finance |

## Pilot inputs

- Client brief and kick-off call transcript
- 2,000 NDR events, as the TMS sandbox seeds them
- 300 sample customer conversations in English, Hinglish, Hindi and Tamil, each with an expected outcome, for evaluation
- A hosted TMS sandbox with its own API documentation

The pilot data contains customer details. It stays private and is not committed to this repository.
