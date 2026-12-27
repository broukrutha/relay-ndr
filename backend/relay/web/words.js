/* Every code the desk can meet, in words. An operator never reads a code. */
"use strict";
const reasons = {
  CUSTOMER_NOT_REACHABLE: "Customer unreachable",
  ADDRESS_ISSUE: "Address correction",
  COD_NOT_READY: "Cash unavailable",
  CUSTOMER_REFUSED: "Order refused",
  FUTURE_DELIVERY_REQUESTED: "Later delivery",
};
/* What the record shows for each audit event; anything new falls back to its name. */
const events = {
  "ndr.ingested": "Failed delivery received",
  "conversation.started": "Chat started",
  "message.sent": "Relay messaged the customer",
  "message.received": "Customer replied",
  "message.suppressed": "Message held back",
  "message.deferred": "Reminder held for quiet hours",
  "message.duplicate_ignored": "Repeated message ignored",
  "proposal.created": "Change read back to the customer",
  "proposal.confirmed": "Customer confirmed",
  "proposal.invalidated": "Proposal no longer valid",
  "proposal.withdrawn": "Proposal withdrawn",
  "action.requested": "Change queued for the TMS",
  "action.attempt": "Sent to the TMS",
  "action.settled": "TMS result recorded",
  "action.acknowledged": "Accepted by the TMS",
  "action.verified": "Confirmed on the TMS timeline",
  "action.uncertain": "Reply lost, result unknown",
  "action.failed": "Rejected by the TMS",
  "action.already_applied": "Already in place, nothing sent",
  "action.second_booking": "Another channel booked at the same moment",
  "action.reconcile_started": "Checking the TMS timeline",
  "action.reconciled_found": "Found on the TMS timeline",
  "action.duplicate_blocked": "Duplicate blocked",
  "action.blocked_stale_state": "Stopped: the shipment changed",
  "action.escalated": "Passed to the team",
  "action.cancelled": "Change cancelled",
  "booking.lapsed": "Booked time passed without a delivery",
  "action.lease_expired": "Sending was interrupted, checking the result",
  "action.not_resent_after_stop": "Customer opted out, not sent again",
  "action.not_resent_after_change": "Customer took it back, not sent again",
  "action.slot_expired": "Not sent, the booked time had passed",
  "action.address_unconfirmed": "The TMS shows another change of the address",
  "action.not_sent": "The TMS could not be reached",
  "action.outcome_unknown": "No clear reply from the TMS, result unknown",
  "shipment.moved_to_test_tms": "The TMS sandbox takes no changes now. This test shipment goes on in Relay's own test TMS",
  "action.precheck_deferred": "Shipment check postponed",
  "action.rate_limited": "The TMS asked Relay to slow down",
  "action.reconciled_not_found": "Not on the TMS timeline yet",
  "action.rejected": "Rejected by the TMS",
  "action.rejected_after_uncertain": "Rejected on a retry, checking the timeline",
  "action.stale_result_dropped": "Late result ignored",
  "action.verify_pending": "Waiting to see it on the TMS timeline",
  "action.awaiting_reference": "Slot visible, checking who booked it",
  "action.recheck": "Operator checked the TMS again",
  "action.checked_by_desk": "Operator checked it in the TMS",
  "stop.write_already_sent": "Customer opted out after the change was sent",
  "shipment.delivered": "Delivered",
  "conversation.resolved": "Resolved",
  "conversation.escalated": "Passed to the team",
  "conversation.takeover": "Operator took over",
  "conversation.released": "Handed back to Relay",
  "conversation.taken_back": "The customer came back, so Relay went on",
  "conversation.closed": "Marked as done by an operator",
  "conversation.opted_out": "Customer opted out",
  "agent.replied": "Operator replied",
  "call.ringing": "Relay rang the customer in the app",
  "call.answered": "Voice call started",
  "call.ended": "Voice call ended",
  "call.missed": "Call not answered",
  "call.declined": "Customer declined the call",
  "call.cancelled": "Ringing stopped",
  "call.speech_down": "The speech service did not answer, so the phone's own voice was used",
  "customer.asked_for_call": "Customer asked for a call",
  "customer.note": "Note for the delivery person",
  "customer.silent": "No reply from the customer",
  "language.switched": "Customer changed language",
  "address.place_shared": "Customer shared the exact location",
  "attempt.disputed": "Customer says nobody came",
  "address.stands": "Customer says the address is right",
  "model.asked": "Sent to the language model with names and numbers hidden",
  "model.read": "How the language model read it",
  "courier.named": "Delivery person assigned",
  "courier.removed": "Delivery person removed",
  "language.unsupported": "Language needs a person",
  "privacy.payment_data_masked": "Payment details masked",
  "notice.sent": "Customer notified outside the chat",
  "notice.failed": "Notification could not be sent",
  "shipment.rto_confirmed": "Returning to the seller",
  "shipment.rto": "Returning to the seller",
  "shipment.rto_initiated": "Return started",
  "shipment.lost": "Shipment lost",
  "shipment.destroyed": "Shipment destroyed",
  "shipment.returned": "Returned to the seller",
  "shipment.cancelled": "Cancelled in the TMS",
};
/* Why a voice call ended. */
/* The same moments in a call that an operator made. */
const operatorCalls = {
  "call.ringing": "An operator called the customer",
  "call.answered": "The customer answered the operator",
  "call.ended": "The operator's call ended",
  "call.missed": "Nobody answered the operator",
  "call.declined": "The customer declined the operator's call",
  "call.cancelled": "The operator's call was cancelled",
};
const endings = {
  hung_up: "The customer hung up",
  put_down: "The operator hung up",
  finished: "Everything was settled",
  stop: "The customer opted out",
  takeover: "An operator took over",
  handed_over: "Passed to the team",
  silence: "The customer went quiet",
  lost: "The connection was lost",
  time: "The time limit was reached",
  closed: "An operator finished the case",
  handed_back: "The chat went back to Relay",
  wrote: "The customer wrote instead",
  not_shown: "No open device showed it",
};
const kinds = { reattempt: "New attempt", address: "Address change", prepaid: "Switch to prepaid", rto: "Return", opt_out: "Opt-out" };
/* Why an operator makes a change that the brand has switched off. */
const exceptions = { brand_agreed: "The brand agreed to it", nothing_else: "The customer accepts nothing else", parcel_problem: "The parcel cannot be delivered as booked" };
const human = (s) =>
  s
    .replaceAll("_", " ")
    .replaceAll(".", ", ")
    .replace(/^./, (c) => c.toUpperCase());
const tones = {
  verified: "done", acknowledged: "done", booking: "done", done: "done",
  needs: "person", human: "person", uncertain: "person",
  opted_out: "stopped", failed: "stopped",
};
const names = {
  human: "With an operator", assistant: "Relay", opted_out: "Opted out",
  needs: "Needs action", active: "With Relay", done: "Done",
  uncertain: "Checking the TMS", in_flight: "Sending", pending: "Waiting to send",
  acknowledged: "Accepted by the TMS", verified: "Confirmed", failed: "Rejected", cancelled: "Cancelled", lapsed: "Time passed",
};
const tag = (s) =>
  '<span class="label ' + (tones[s] || "") + '">' + esc(names[s] || human(s)) + "</span>";
/* Why a case needs a person, and what to do about it. */
const askAgain = "Check the TMS again. Relay uses the same reference, so nothing is sent twice.";
const whys = {
  requested_agent: ["The customer asked for a person", "Call them, reply below, or make the change for them."],
  complaint: ["The customer has a complaint", "Read what happened and reply below."],
  not_understood: ["Relay could not understand the customer", "Read the last message, then reply or make the change."],
  no_reply: ["No reply after one reminder", "Relay sends no second reminder. Start an AI call, make the change for them, or mark this as done."],
  brand_policy: ["Brand settings send this change to your team", "If the request is fine, make the change here."],
  change_after_booking: ["The customer wants to change a booked delivery", "Change the date in the TMS, tell the customer, then mark this as done."],
  booked_elsewhere: ["Another channel had already booked a different time", "Relay did not book a second visit. Agree on one time with the customer, set it in the TMS, then mark this as done."],
  consent_changed: ["The customer changed their mind while the booking was unconfirmed", "Check the TMS again. Relay only looks and sends nothing. Then agree on a time with the customer."],
  booked_day_passed: ["The booked time has passed and the customer is asking", "Relay could not offer a new day by itself. Check in the TMS whether the parcel was delivered, then tell the customer."],
  says_arrived: ["The customer says the parcel has arrived", "Check it in the TMS. If it was delivered, mark this as done."],
  duplicate_write_blocked: ["A change is already recorded for this shipment", "Check the shipment record, then reply."],
  reason_not_automated_yet: ["This delivery issue always goes to your team", "Reply to the customer, or make the change they need."],
  asked_again: ["The customer asked the same question twice", "Read the question and answer it."],
  wrote_again: ["The customer wrote again after the case was finished", "Read the last message and reply."],
  shipment_state_changed: ["The shipment changed in the TMS, so nothing was sent", "Check it in the TMS, then tell the customer."],
  write_failed: ["The TMS rejected the change", "Try another option, or fix it in the TMS."],
  write_unconfirmed: ["The TMS never confirmed the change", askAgain],
  write_not_in_timeline: ["The TMS accepted the change but does not show it", askAgain],
};
const why = (reason) =>
  whys[reason] ||
  (String(reason).startsWith("unsupported_language")
    ? ["Relay does not speak this customer's language", "Someone who does should reply."]
    : [human(reason || "Needs a person"), "Reply to the customer, or make the change they need."]);
const langs = Object.fromEntries(languages.map((l) => [l.code, l.name])); // operators read English names
const slots = { morning: "morning", afternoon: "afternoon", evening: "evening" };
const asking = { address: "Relay is asking for the address", prepaid: "Relay is asking how they want to pay", refusal: "Relay is asking: deliver again or return" };
const tabOf = (r) => r.view || r.desk?.view;
/* What an operator should know before calling: what Relay's call brought, and what is open. */
const inShort = ({ call, said, open }) =>
  [call, said && "Last words: “" + said + "”", open && "Still open: " + open + "."].filter(Boolean).join(" ");
/* One sentence that says where any case stands, and one that says what to do. */
function standing(r) {
  if (r.call && r.call_by === "person") {
    if (r.call === "ringing") return ["Your team is calling the customer", "It rings in the Dellivery app."];
    return ["An operator is on a call with the customer", "Make the change below while you talk. The customer can also write here."];
  }
  if (r.call === "ringing") return ["Relay is calling the customer", "It rings in the Dellivery app. If nobody answers, the case comes back to you."];
  if (r.call === "live") return ["The customer is on a call with Relay", "What both say appears below. Taking over ends the call."];
  if (r.asks_for_call && r.can_call) return ["The customer is asking for a call", "Start the AI call. Relay talks with them in the app, and you can follow it here."];
  if (tabOf(r) === "needs") {
    if (r.opted_out) return ["The TMS did not record this customer's opt-out", "Record it in the TMS, then mark this as done."];
    if (r.state === "escalated") return why(r.escalation_reason);
    return ["An operator has this chat", "Relay stays silent until you hand it back or finish the case."];
  }
  if (r.opted_out) return ["The customer opted out", "Relay sends nothing more."];
  if (r.waiting_for_slot) return ["Waiting for delivery time", (r.workflow === "address" ? "Address updated." : "Payment link sent.") + " No delivery slot has been booked yet."];
  const last = r.actions.filter((a) => a.kind !== "opt_out" && !["failed", "cancelled", "lapsed"].includes(a.status)).at(-1);
  if (r.state === "resolved" && last?.kind === "reattempt" && last.payload.date < dateOf(Date.now()))
    return ["The booked time has passed: " + longDay(last.payload.date) + ", " + slots[last.payload.slot], "Relay offers new days when the customer writes or answers a call."];
  if (r.state === "resolved" && last)
    return [(last.kind === "reattempt" ? "Delivery rescheduled for " + longDay(last.payload.date) + ", " + slots[last.payload.slot] : finished[last.kind]), "Relay answers if the customer writes again."];
  if (r.state === "resolved") return ["Resolved", ""];
  if (r.state === "closed") return [r.escalation_reason === "closed_by_desk" ? "Marked as done by an operator" : "Closed politely by Relay", ""];
  if (r.state === "booking") return ["Being confirmed with the TMS", "Relay tells the customer as soon as the TMS accepts it."];
  const called = r.calls?.some((c) => c.by === "relay" || c.by === "desk"); // in place of the one reminder
  if (r.state === "opened" && !r.replied) return ["Waiting for the customer's first reply", called ? "Relay has called them. If they stay silent, the case comes to you." : "Relay sends one reminder, then passes the case to you."];
  if (r.state === "awaiting_confirmation") return ["Waiting for the customer to say yes", "Nothing is changed before that."];
  return [asking[r.workflow] || "Relay is asking for a day and time", "Step in at any time."];
}
const finished = { address: "Address updated", prepaid: "Switched to prepaid, payment link sent", rto: "Return to seller confirmed" };
const statuses = { ndr: "Not delivered yet", reattempt_scheduled: "New attempt booked", out_for_delivery: "Out for delivery", delivered: "Delivered", rto_confirmed: "Returning to sender" };
const inTms = (s) => statuses[String(s).toLowerCase()] || human(String(s).toLowerCase());
