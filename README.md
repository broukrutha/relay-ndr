# RELAY

**Give customers a way to fix a missed delivery before the parcel goes back.**

A courier calls on Monday while the customer is at work. The customer still wants the order.

> **Customer** · Kal nahi, parso shaam ko bhej dena.<br>
> **RELAY** · Budhwar shaam ko delivery kar dein?<br>
> **Customer** · Haan.

In three short messages, “the day after tomorrow” becomes a confirmed request for Wednesday evening. The courier needs to see that request **exactly once**, even if the booking system loses its reply.

[Run the local demo](docs/local-demo.md) · [Read the discovery note](docs/discovery.md) · [Explore the architecture](docs/architecture.md) · [Review the tests](backend/tests)

## Why timing matters

Dellivery ships orders for 2,000 direct-to-consumer brands. About **18% of cash-on-delivery orders** fail on the first attempt. The courier records each failure in a non-delivery report (NDR).

A 40-person team in Gurugram calls customers from a spreadsheet. They reach about **35%** of them, often after the courier has marked the parcel for return. Each return to origin (RTO) costs the brand **₹150–₹200** in two-way freight.

## What went wrong at the door?

Of 2,000 failed delivery attempts in the sample, **1,219 involved a missed contact or an address problem**. The courier’s report tells the team where to start. The customer decides what happens next.

| Reported reason | Cases | What needs to be resolved |
| --- | ---: | --- |
| Customer unreachable | 757 | When will someone be available to receive the parcel? |
| Address issue | 462 | Which house number, landmark or PIN code needs correcting? |
| Later delivery requested | 270 | Which available date and time slot works? |
| Delivery refused | 266 | Does the customer recognise the order and still want it? |
| Cash unavailable | 245 | Would the customer prefer to pay online? |

## From missed delivery to a second attempt

The current backend handles rescheduling in English, Hinglish, Hindi and Tamil. It routes address, refusal and payment cases to the operations team. An operator can take over a conversation through the API.

```mermaid
flowchart TD
    A["Courier reports a failed attempt"] --> B{"What does the customer need?"}
    B -->|Another delivery time| C["Check the date and slot in Indian Standard Time"]
    B -->|Address, payment or refusal| D["Send the case to operations"]
    C --> E{"Customer confirms the slot?"}
    E -->|Changes the time| C
    E -->|Yes| F["Submit one booking to the transport system"]
    F --> G{"Did the system reply?"}
    G -->|Booking accepted| H["Record the booking"]
    G -->|Reply lost| I["Check the shipment timeline before retrying"]
    I -->|Booking found| H
    I -->|Still uncertain| J["Retry with the same booking key or escalate"]
```

A customer can say **STOP** at any time. RELAY must stop messaging them. If a booking was already in flight, the desk needs a record of what the courier’s system actually accepted.

## What success looks like

The goal is to contact eligible customers within **30 minutes** of a failed attempt. The following are four-week targets for participating brands.

| Measure | Target |
| --- | --- |
| Return-to-origin rate | From 31% to below 24% |
| Successful delivery on re-attempt | Above 70% |
| Median time to resolve a case | Under 2 hours |

**A booking is only a promise to try again.** Count a shipment as rescued when the courier confirms delivery. That distinction matters when deciding whether the cost per rescue stays within ₹10.
