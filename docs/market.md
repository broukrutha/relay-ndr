# How others recover failed deliveries

Looked up on 25 December 2026. Figures below are the companies' own statements. Nobody outside them confirmed the figures, and Relay has not measured against them. Most pages were read as search extracts, not in full.

## What they do

| Who | How they handle a failed delivery | Stated result |
| --- | --- | --- |
| [Delhivery SmartNDR](https://help.delhivery.com/docs/smartndr) | For 90 minutes the customer can answer on WhatsApp, while a check decides whether the courier's note is genuine or fake. Then an AI call in English or Hindi, up to three times, two hours apart. The desk shows who needs action, with recording and summary. A separate [score](https://help.delhivery.com/docs/rto-predictor) predicts returns | [10% more deliveries](https://help.delhivery.com/docs/september) from checked notes |
| [ClickPost Parth](https://www.clickpost.ai/blog/parth-ai-ndr-agent) | A voice agent calls day and night in the customer's language, asks for day, slot or address, and writes the answer to the carrier. Before and after it: SMS, WhatsApp, IVR, email | 40% fewer returns |
| [Ringg for Ekart](https://www.ringg.ai/case-studies/ekart) | Voice calls in Hindi, then Tamil, Telugu and Kannada. A new attempt is confirmed to the customer only after the carrier accepted it | Over 100,000 calls a month |
| [Shiprocket](https://www.shiprocket.in/ndr-management/) | A link by SMS or WhatsApp where the buyer asks for a new attempt and corrects the address. Sellers can dispute a fake attempt with a recording or a chat as proof | None used here |
| [Amazon Shipping India](https://shipping.amazon.in/blog/delivery-failures-diwali-week-ndr-guide) | The seller chooses a date or adds address notes. Three attempts, one-time codes for costly items | None used here |
| [UPS My Choice](https://www.ups.com/us/en/track/change-delivery.page) | Alerts by text and email. The receiver changes day or address without calling anyone, and proves who they are with a code sent by email | None used here |

They agree on five things: be fast, ask about the reason that was noted, let the customer do it alone, call those who do not write back, and check the courier's note.

## Where Relay stands

| Practice | Relay |
| --- | --- |
| Contact at once, one conversation per reason | Yes, for all five reasons in the brief |
| Languages | Fourteen, in their own script and in English letters. Not reviewed by native speakers |
| Customer changes it alone | On the order page, in the chat, by voice note, in a call, and by answering an email |
| Call when nobody answers | Yes, inside the open app. **Not over a phone line**: that needs a provider, a number and the customer's consent |
| "Booked" only when the carrier has it | Yes. A lost answer is looked up in the timeline before anything is sent again |
| Exact place | **Use my current location** fills in the street, a landmark, the city and the PIN code, and asks for the house number. The customer can also send a map link or a [DIGIPIN](https://github.com/INDIAPOST-gov/digipin), India Post's code for a square of about 4 by 4 metres. The code goes to the TMS with the landmark |
| Check of the courier's note | "Nobody came" is noted in the shipment record and counted, and **Ask Relay** lists these shipments. Relay has no location of the courier, so it cannot say who is right |
| Prediction of returns | Not built. The pilot data has no final outcomes to learn from or to test against |
| WhatsApp and SMS | Not connected. Both need a business account and approved message texts |

## What was added because of this

Exact location, answers by email, a calendar entry for the booked time, and the count of customers who say nobody came.
