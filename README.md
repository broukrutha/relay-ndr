# RELAY

**Helping customers get their orders after a missed delivery.**

A courier calls while a customer is at work. The customer still wants the order and can be home tomorrow evening. By the time the operations team reaches them, the parcel may already be on its way back to the seller.

RELAY focuses on the short window between a failed delivery and a return. **How can the customer tell the courier what needs to change while there’s still time to deliver the order?**

## Where deliveries break down

Dellivery handles shipments for 2,000 direct-to-consumer brands. When a delivery attempt fails, the courier files a **non-delivery report (NDR)**. A 40-person team in Gurugram works through a spreadsheet of these reports and calls customers individually.

| What happens today | Impact |
| --- | --- |
| About **18%** of cash-on-delivery orders fail on the first attempt | Each missed delivery creates a case for the team to investigate. |
| The team reaches about **35%** of the customers it calls | Many customers never get a chance to correct the problem before the parcel heads back. |
| Each **return to origin (RTO)** costs the brand **₹150–₹200** | The brand pays for freight in both directions. |

## Why the next step depends on the customer

In a sample of 2,000 failed delivery attempts, **1,219 (61%)** involved an unreachable customer or an address issue. A missed call and a missing house number require different fixes.

| Reported reason | Cases | What the customer needs |
| --- | ---: | --- |
| Customer unreachable | 757 | A chance to choose a time when someone will be home |
| Address issue | 462 | A way to correct the address, add a landmark and check whether the PIN code is served |
| Later delivery requested | 270 | A specific date and time slot the courier can honour |
| Delivery refused | 266 | A chance to clarify who placed the order or confirm a return without pressure |
| Cash unavailable | 245 | The option to pay online through the transport system’s payment link |

## What a good recovery looks like

> **Customer** · “Kal nahi, parso shaam ko bhej dena.”
>
> **Meaning** · “Please deliver it the evening after tomorrow.”
>
> If the customer sends this on Monday, the courier needs one confirmed booking for Wednesday evening. A second booking caused by a lost system response could put the same parcel on the courier’s route twice.

```mermaid
flowchart TD
    A["Courier reports a failed delivery"] --> B["Message the customer within 30 minutes"]
    B --> C{"Customer response"}
    C -->|Wants delivery| D["Check the requested change"]
    D --> E["Confirm the details with the customer"]
    E --> F["Update the courier’s instructions once"]
    C -->|Confirms refusal| G["Record the return"]
    C -->|No reply| H["Send one reminder"]
    H -->|Still no reply| I["Hand the case to operations"]
    C -->|STOP| J["End all further outreach"]
```

Customers should be able to reply in English, Hinglish, Hindi or Tamil and switch languages mid-conversation. An operations agent should be able to take over at any point, see what the customer confirmed and check what the transport management system (TMS) recorded.

## Four-week targets for participating brands

| Measure | Target |
| --- | --- |
| Return-to-origin rate | Reduce from 31% to below 24% |
| Successful delivery on re-attempt | Above 70% |
| Median time to resolve a case | Under 2 hours |

**A shipment counts as rescued only when delivery is confirmed.** A scheduled re-attempt is still pending. That distinction matters when the team calculates the cost per rescue and investigates costs above ₹10.
