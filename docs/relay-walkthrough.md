# Relay in one minute

A courier couldn't reach a customer. Can the customer choose a new time in their language and be sure the courier gets the right one?

[Download the interactive presentation](https://github.com/broukrutha/relay-ndr/raw/refs/heads/main/docs/Relay-Dellivery.html) · [Try the customer app](https://relay-ndr.vercel.app/) · [Open the operations desk](https://relay-ndr.vercel.app/desk)

## One customer changes their mind

The courier's transport management system (TMS) reports the missed delivery. Relay opens a chat and asks when the customer will be available. Imagine it's Sunday and both Monday slots are available.

| Customer message | What Relay does | Booking in the TMS |
| --- | --- | --- |
| “Kal subah” (tomorrow morning) | Asks the customer to confirm Monday morning. | None |
| “Subah nahi, shaam ko” (evening instead) | Replaces the proposal and reads back Monday evening. | None |
| “Haan” (yes) | Sends the agreed slot and checks the result. | Monday evening |
| “Haan” again | Recognizes that the change was already made. | Still one visit |

**What if the courier's system saves the booking but the reply gets lost?** Relay checks the shipment history for the same request reference. If it finds the booking, it can confirm it without creating a second visit. If it needs to retry, it reuses the same reference.

## What an operator can check

In the desk, open the shipment and choose **How it was booked**. Compare the customer's last correction, Relay's read-back, the confirmation and the time recorded by the courier.

![The operations desk shows the case list, customer conversation and shipment record side by side.](desk.jpg)

- **Missing delivery time.** After an address or payment change, a case that still needs a slot stays active. Relay sends at most one reminder before handing it to the team.
- **Human takeover.** An operator can take over the conversation and hand it back when ready.
- **STOP.** Relay stops messaging the customer.
- **Delivery outcome.** A booking is a plan. A rescue counts when the TMS reports that the parcel was delivered.

## Explore the presentation

Save [Relay-Dellivery.html](Relay-Dellivery.html) and open it in a browser. If GitHub shows the source, choose **Download raw file**. The slides work offline. Links to the demo and repository need internet access.

| Screen | Try this |
| --- | --- |
| 3 · Pick a customer | Choose **Changes their mind** and step through the messages. |
| 4 · Try to make it book twice | Choose **Lose the reply** to compare the two approaches. |
| 9 · Cost per rescue | Change the staff minutes and second-visit success rate. Both are assumptions. |
| 11 · Test results | Select a number to see how it was measured. |

Use **←** and **→** to move, **G** for all screens, **R** to reset a screen and **Esc** to close an overlay. On a phone, scroll or choose **All**.

[Back to the README](../README.md) · [Architecture](../ARCHITECTURE.md) · [Cost calculation](runbook.md#cost-model)
