# Relay runbook

This runbook covers a three-minute demo, how to handle a wrong booking, the cost model and the first week of rollout. Every example uses synthetic shipments. Never demo with pilot rows or real customer details.

## Three-minute demo

Run it on the deployment. Open [the app](https://relay-ndr.vercel.app/) in a narrow window and choose **Operations desk** there for a second one. Both show the same test shipments. (On the local stack, use the desk and the customer's chat, see [local demo](local-demo.md).)

| Time | Show | Say |
| --- | --- | --- |
| 0:00 | App → **My orders** → language *Hinglish* → open the missed order | "This is the company's app. One delivery was missed. The customer sees why, and only the days and slots the courier can still serve. Most people finish here with two taps." |
| 0:15 | **Chat with us** | "Everyone else writes. The chat opens over the order, in the customer's language, with the courier's reason." |
| 0:30 | Customer: `kal nahi, parso shaam ko` | "A correction: not tomorrow, the day after, evening. Relay reads it back as an absolute date and asks for a yes. Nothing has been written yet." |
| 0:45 | Customer: `haan` → desk timeline | "One confirmed proposal, one stored idempotency key, one TMS write. The timeline shows the TMS entry carrying our `RL-…` reference." |
| 1:10 | App → **Add a test order** → *Address was not complete*, language *Hindi* → chat. Customer: `फ्लैट 9, टेस्ट रोड, पिन 11004` | "A five-digit PIN is refused locally in Hindi, and nothing goes to the courier. A six-digit PIN is checked against the TMS pincode service before we propose the address." |
| 1:40 | Terminal: `pytest tests/integration/test_writeback.py -k commit_then_500 -v` | "The TMS applied the booking and the reply was lost. Relay marks it uncertain, checks the timeline for its own reference after a restart and finds the booking. It never sends a second one." |
| 2:10 | Same chat, customer: `किसी इंसान से बात करनी है` → desk, **Needs action** → **Correct address** → fill in the four fields → **Save address** | "The customer asked for a person, so the case is first in the queue with the reason. The operator makes the change through the same single write. Relay tells the customer in Hindi, and the phone shows it at once." |
| 2:35 | Customer: `STOP` | "STOP is immediate. Unsent writes are cancelled, the opt-out is recorded in the TMS and nothing more is sent, including reminders." |

## Incident: a wrong booking

**Scenario.** The ops head reports that a customer was booked for Saturday morning but says they asked for Saturday evening.

1. **Contain (minutes).** Open the conversation on the desk and **Take over** so the assistant stops replying. A booking is only a request for another attempt. If the courier has not attempted yet, correct the slot through the TMS with an operator-confirmed change. Relay sends changes made after booking to the desk rather than making a second automatic write.
2. **Inspect the evidence.** On the desk, compare three things side by side:
   - the customer's messages;
   - the read-back proposal the customer confirmed, with its proposal version;
   - the write: payload, idempotency key, attempts and the TMS timeline entry matched by its `RL-…` reference.

   That locates the fault. If the customer confirmed the wrong read-back, the defect is in understanding. If the read-back was right and the payload differs, the defect is in the write path. If both match, the error is downstream in the TMS or courier.
3. **Coordinate.** Tell the customer through the desk what will happen, in their language. Tell the courier partner through the usual channel. Never promise a refund or discount.
4. **Scope.** Find other cases with the same pattern. Search events for the same template and slot, and query `actions` for re-attempts whose payload slot differs from the slot mentioned in the confirming message. Count affected shipments that have not been attempted yet and fix those first.
5. **Explain the cause** in one sentence an ops lead can repeat. For example: "a Hinglish phrase meaning evening was read as morning when it followed a time".
6. **Test the fix.** Add the exact phrasing as a failing synthetic regression test in `backend/tests`. Fix the parser or policy, run the full suite and the 300-sample replay, then deploy.
7. **Monitor.** For a week, review false reschedules daily: bookings changed by operators within 24 hours, broken down by language and template.

## Cost model

Relay computes cost per rescue only from figures you supply. It never estimates one. The desk divides `RELAY_TOTAL_COST_INR` by shipments that the TMS **confirms delivered** after an NDR. A booking alone is not a rescue. With no confirmed deliveries the desk shows the cost as unavailable rather than dividing by zero.

| Component | In this build | What to enter |
| --- | --- | --- |
| Language model | `offline-rules`: no model calls. With `MODEL_MODE=sarvam`, only messages the rules cannot read call the model: at most 8 per chat and `RELAY_MODEL_DAILY_LIMIT` (500) in 24 hours. Each call is on the case record with its tokens. | The provider's invoice for the period |
| Messaging channel | Web chat link only. WhatsApp and voice are not connected. | Per-conversation channel fees once a channel exists |
| Infrastructure | One Vercel function and one Neon database, or one container and PostgreSQL | Plan fees for the period |
| Human desk time | Escalations, takeovers and replies are all on the timeline | Desk minutes on Relay cases × loaded cost per minute |

Compare against the ₹10 threshold only for a mature cohort, where every shipment has a final TMS status. To measure incremental rescues, compare that cohort with a matched control group handled the current way.

## Day-one tradeoffs

- **Deterministic understanding first.** Rules are predictable and auditable in 14 languages, but they miss phrasings nobody wrote down. Unknown turns get a clarifying question, never a guess, and the desk sees everything.
- **Customer told on acknowledgement.** A 2xx from the TMS is enough to say "booked". Verification against the timeline continues in the background. An acknowledged write that never appears goes to the desk after eight checks.
- **Serverless hosting.** The daily cron, active visitors and GitHub schedule advance existing cases. The evaluator also attempts each write synchronously.
- **Shared desk token.** Simple for a pilot. Production needs named operator identities and expiring customer links.

## Week-one guardrails

- Start with one or two brands and leave `RELAY_POLL_KEY` unset until outreach volume is agreed.
- Review every escalation daily, and treat any message after STOP as a severity-one incident.
- Track duplicates (more than one live re-attempt per NDR, also blocked by a database constraint), false reschedules, privacy incidents and post-STOP messages, alongside contacted, replied, resolved and delivered.
- Keep `RELAY_STOP_ACK` and brand language settings fixed during the week, so results stay comparable.

## Three largest remaining risks

1. **Lost responses.** The public deployment completed a sandbox booking. Repeat the controlled lost-response drill before expanding the pilot.
2. **Unseen phrasings.** The 300 samples were used during development. Agreement on them says little about new phrasings, especially outside English. No native speaker has reviewed the wording.
3. **Operational access.** One shared desk token spans all tenants, and customer chat links do not expire. Both are fine for a supervised pilot and not for production.

## Idle maintenance

The production workflow in `.github/workflows/maintenance.yml` requests a pass every five minutes once on main. It uses a short-lived GitHub identity scoped to the workflow, project, branch, event and audience. It has no checkout step or desk access. Scheduled runs can be delayed. If a scheduled run fails, check Actions → Relay maintenance → Run workflow on main. Verify the response counts for actions, followups and notices. Zero is normal when nothing is due.

A 404 indicates a different deployment or missing Vercel system variables. For 401 check the GitHub repository ID, workflow path, audience and branch. For 503 check issuer connectivity and retry. Never log the token. A trusted operator can still use the existing authenticated `POST /api/cron/tick`. This scheduler does not collect new NDR pages. Continuous feed ingestion needs the separate worker with an approved tenant key.
