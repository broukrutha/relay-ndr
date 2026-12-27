# Relay inside the company's app

[Back to the README](../README.md) · [How the system works](../ARCHITECTURE.md)

A signed-in customer opens **My orders** in the company’s app. The company server checks that the shipment belongs to them, then asks Relay for available dates, allowed changes and a chat link.

The [public demo](https://relay-ndr.vercel.app/) shows this flow with test shipments. The missed order normally comes from the TMS sandbox. If the sandbox is unavailable the desk can label it as a simulated shipment. Other orders are examples.

```mermaid
sequenceDiagram
    participant C as Customer
    participant A as Company app and its server
    participant R as Relay
    participant T as TMS
    C->>A: Opens the order
    A->>R: GET /api/app/orders/{awb}
    R-->>A: State, open days, possible changes, chat link
    C->>A: Picks Friday evening
    A->>R: POST /api/app/orders/{awb}/changes
    R->>T: One write with a stored key
    T-->>R: Booked
    R-->>A: The order, now booked
    Note over C,R: The same confirmation appears in the chat and on the desk
```

## 1. Switch it on

Set these on the Relay server and redeploy.

| Name | Value |
| --- | --- |
| `RELAY_APP_KEY` | A long random value. The company's server sends it with every request. Without it the routes answer `503`. |
| `RELAY_APP_ORIGINS` | Addresses of the pages that may show the chat, separated by commas, such as `https://www.example.com`. Only exact `https` addresses are accepted, and `http://localhost` while developing. |

## 2. Ask from the server, never from the browser

The key opens every order, so it must stay on the company's server. **Relay cannot know who is signed in to the company's app.** Before each call, check that the tracking number belongs to that customer.

```bash
curl -H "Authorization: Bearer $RELAY_APP_KEY" https://RELAY-ADDRESS/api/app/orders/AWB
```

`404` means that Relay has nothing to do for this order, so show the order page as usual. Otherwise the answer holds:

| Field | Meaning |
| --- | --- |
| `delivery` | `state` is `missed`, `confirming`, `booked`, `late`, `returning` or `delivered`, with the booked `date` and `slot`. `late` means that the booked time is over and the TMS has not reported a delivery. `changes` then holds `reattempt` again, so offer a new time |
| `changes` | What the customer may change now: `reattempt`, `address`, `prepaid`, `rto`. Show only these. The brand's settings are already applied. |
| `days` | Dates and slots the courier can still serve |
| `shipment`, `courier` | Product, amount to pay, city and PIN code, and the delivery person once the desk has named one |
| `chat`, `unread` | Address of this customer's chat and the number of unread messages. Empty after STOP. |
| `with_team` | A person is handling the case. A change then goes through the chat. |
| `ringing` | Relay is calling this customer now. Open the chat with `Relay.open`, and it shows the ring. |

## 3. Send a change the customer has confirmed

```bash
curl -X POST https://RELAY-ADDRESS/api/app/orders/AWB/changes \
  -H "Authorization: Bearer $RELAY_APP_KEY" -H "Content-Type: application/json" \
  -d '{"change": "reattempt", "date": "2026-12-28", "slot": "evening", "language": "hi"}'
```

- `address` needs `"address": {"line1", "landmark", "city", "pincode"}`. Relay checks the PIN code with the TMS.
- `prepaid` sends a payment link through the TMS. Relay never asks for card or UPI details.
- `rto` sends the parcel back.

The answer is the order after the change. `422` means the date, slot or address cannot be used, and `409` that the order has moved on. In both cases `detail` is a sentence for the customer in the `language` you sent.

A second tap or a repeated request does not book twice. If the TMS does not confirm in time, `state` is `confirming`, and Relay keeps checking.

## 4. Open the chat in the page

```html
<script src="https://RELAY-ADDRESS/embed.js" async></script>
<a data-relay-chat href="CHAT-FROM-THE-ANSWER">Chat with us</a>
```

On a phone the chat is a sheet over the order page, on a computer a panel beside it. The page keeps its place. From a script, use `Relay.open(chat, { title, onClose })`. The page inside it hears when it is opened and closed, so a call ends when the customer closes the sheet. Voice calls and voice notes need the microphone: if the site sends a `Permissions-Policy`, allow `microphone` for Relay's address. Without the script the link opens the chat as its own page, which also suits a message or an email.

Add `?language=ta` before the `#` of the link to open the chat in the language of the app. If the site sets a content security policy, allow Relay's address in `script-src` and `frame-src`.

Whoever holds a chat link can read and write in that chat. Show it only to that customer, and keep it out of logs and analytics.

## What stays with Relay

STOP, the confirmation rule, the brand's settings, the single write and the audit trail are the same for a tap in the app, a message in the chat and an action on the desk. All three use one path to the TMS (`relay/ops/resolve.py`, `relay/writeback/runner.py`).
