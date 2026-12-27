# AI usage log

[Back to the README](../README.md#ai-usage-log) · [Conversation design](../ARCHITECTURE.md) · [Evaluation evidence](evidence.md#submission-checks)

## Where AI helps a customer

A customer writes “Yes, but call me first.” The word “yes” is present, but the customer has added a condition. Relay must clarify before booking. The [consent check](../backend/relay/conversation/consent.py) makes that decision locally.

| Task | What the model can do | What stays in the application |
| --- | --- | --- |
| Customer chat | Suggest a meaning, a day or a slot when the local parser is unsure. It can also pick an approved opening sentence. | Detect STOP, check consent, validate dates and PIN codes, apply brand rules, select the final response and update the TMS. |
| **Ask Relay** on the desk | Choose among predefined reports using masked question text. | Scope the query to the operator’s account and calculate results. This tool only reads data. |
| Translation | Translate eligible customer messages for the desk. Translate an operator’s draft and, when available, use the other provider to translate it back for review. | Hide sensitive words, validate placeholders and let the operator review and send. Messages that look like addresses are withheld from translation. |
| In-app voice | Transcribe speech and read approved replies aloud. | Route transcribed turns through the same conversation checks. Collect street addresses by typing. |

**Providers.** The default local setup uses offline rules. With `MODEL_MODE=ai`, the deployment can use Groq GPT-OSS 120B, Sarvam 105B or both. `LLM_PROVIDER` sets the preferred provider. Optional Sarvam speech uses Saaras and Bulbul. Browser speech is available when supported. See [model settings](deploy-vercel.md#language-model) and [speech settings](deploy-vercel.md#speech).

**Privacy boundary.** Relay masks names, numbers, addresses and unknown words before sending text to a language model. Audio processing is separate. If an external speech service is enabled, it receives audio for transcription. Use fictional information for demonstrations.

## How the software was built

The author set priorities, tried the customer and operator flows on a phone, decided what had to change and chose what to ship. Coding assistants wrote most of the code, tests and documentation and examined failures. The README has the [log by day](../README.md#ai-usage-log). The private pilot files stay outside Git. The examples below use invented wording.

## Mistakes that changed the design

| What went wrong | How it surfaced | What changed |
| --- | --- | --- |
| “Yes, I know” could authorize a return. | A separate set of customer replies. | A reply must express consent to the specific change on screen. |
| A conditional yes could book a visit and “please opt me out” could be missed. | An independent review after the 300 sample cases passed. | Added tests for conditions, opt-outs and phrase variations. |
| “Yes, I’m around all evening” prompted another question, while a request to deliver to a different house could slip through. | New phrasings outside the original word lists. | Recognize safe clarifications and collect a new address when the destination changes. |
| Relay forgot a second request such as payment plus a new time. | Only 2 of 40 initial combined requests completed both changes. | Keep the second request in the draft and ask for separate consent. All 40 now serve as regression tests. |
| A missed booking was sent straight to a person. | A Telugu conversation after the booked time had passed. | Offer a new time after a confirmed booking has lapsed. Uncertain bookings still need review. |
| A disabled prepaid option appeared in chat. | Brand-by-brand sandbox checks. | Apply the brand’s policy before offering the action. |

The samples contain 130 distinct sequences across 300 rows. A passing replay shows that known cases still work. To assess generalization, keep the first score on new examples and record any subsequent corrections separately. See the [first-run scores](evidence.md#371-chats-in-wording-relay-was-not-built-for-run-on-2026-12-26).
