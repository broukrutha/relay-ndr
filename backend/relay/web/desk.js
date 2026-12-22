const $ = (id) => document.getElementById(id),
  customer = location.pathname === "/chat",
  ops = "/api/ops/",
  limit = 20;
const reasons = {
  CUSTOMER_NOT_REACHABLE: "Customer unreachable",
  ADDRESS_ISSUE: "Address correction",
  COD_NOT_READY: "Cash unavailable",
  CUSTOMER_REFUSED: "Order refused",
  FUTURE_DELIVERY_REQUESTED: "Later delivery",
};
const languages = JSON.parse($("languageList").textContent);
const langs = Object.fromEntries(languages.map((l) => [l.code, l.name])); // operators read English names
const byCode = Object.fromEntries(languages.map((l) => [l.code, l]));
/* What the record shows for each audit event; anything new falls back to its name. */
const events = {
  "ndr.ingested": "Failed delivery received",
  "conversation.started": "Chat started",
  "message.sent": "Relay wrote to the customer",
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
  "action.failed": "Refused by the TMS",
  "action.already_applied": "Already in place, nothing sent",
  "action.reconcile_started": "Checking the TMS timeline",
  "action.reconciled_found": "Found on the TMS timeline",
  "action.duplicate_blocked": "Duplicate blocked",
  "action.blocked_stale_state": "Stopped: the shipment changed",
  "action.escalated": "Passed to the team",
  "action.cancelled": "Change cancelled",
  "action.lease_expired": "Sending was interrupted, checking the result",
  "action.not_resent_after_stop": "Customer opted out, not sent again",
  "action.not_sent": "The TMS could not be reached",
  "action.outcome_unknown": "No clear answer from the TMS",
  "action.precheck_deferred": "Shipment check postponed",
  "action.rate_limited": "The TMS asked Relay to slow down",
  "action.reconciled_not_found": "Not on the TMS timeline yet",
  "action.rejected": "Refused by the TMS",
  "action.rejected_after_uncertain": "Refused on a retry, checking the timeline",
  "action.stale_result_dropped": "Late result ignored",
  "action.verify_pending": "Waiting to see it on the TMS timeline",
  "action.recheck": "Operator asked the TMS again",
  "action.checked_by_desk": "Operator checked it in the TMS",
  "stop.write_already_sent": "Customer opted out after the change was sent",
  "shipment.delivered": "Delivered",
  "conversation.resolved": "Resolved",
  "conversation.escalated": "Passed to the team",
  "conversation.takeover": "Operator took over",
  "conversation.released": "Handed back to Relay",
  "conversation.closed": "Marked done by an operator",
  "conversation.opted_out": "Customer opted out",
  "agent.replied": "Operator replied",
  "customer.silent": "No reply from the customer",
  "language.switched": "Customer changed language",
  "language.unsupported": "Language needs a person",
  "privacy.payment_data_masked": "Payment details masked",
};
const kinds = { reattempt: "New attempt", address: "Address change", prepaid: "Switch to prepaid", rto: "Return", opt_out: "Opt-out" };
/* Only touch the page when the content is different: a poll that brings
   nothing new must cost no layout and lose no scroll position or focus. */
const drawn = new WeakMap();
const draw = (el, html) => {
  if (drawn.get(el) === html) return false;
  drawn.set(el, html);
  el.innerHTML = html;
  return true;
};
const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
const enter = (targets, from) => still || !targets.length || gsap.from(targets, { duration: 0.32, ease: "power3.out", clearProps: "all", ...from });
const openDialog = (dialog) => {
  dialog.showModal();
  enter([dialog], { opacity: 0, y: 16, scale: 0.985 });
};
const esc = (x) =>
  String(x ?? "").replace(
    /[&<>"']/g,
    (c) => "&#" + c.charCodeAt(0) + ";",
  );
const time = (x) =>
  new Date(x).toLocaleString("en-IN", {
    timeZone: "Asia/Kolkata",
    hour: "2-digit",
    minute: "2-digit",
    day: "numeric",
    month: "short",
  });
const clock = (x) =>
  new Date(x).toLocaleTimeString("en-IN", { timeZone: "Asia/Kolkata", hour: "2-digit", minute: "2-digit", hour12: false });
const human = (s) =>
  s
    .replaceAll("_", " ")
    .replaceAll(".", " · ")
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
  acknowledged: "Accepted by the TMS", verified: "Confirmed", failed: "Refused", cancelled: "Cancelled",
};
const tag = (s) =>
  '<span class="label ' + (tones[s] || "") + '">' + esc(names[s] || human(s)) + "</span>";
/* Why a case needs a person, and what to do about it. */
const askAgain = "Ask the TMS again. Relay uses the same reference, so nothing is sent twice.";
const whys = {
  requested_agent: ["The customer asked for a person", "Reply below, or make the change for them."],
  not_understood: ["Relay could not understand the customer", "Read the last message, then reply or make the change."],
  no_reply: ["No reply after one reminder", "Relay will not write again. Reach the customer another way, or mark this done."],
  brand_policy: ["Brand settings send this change to your team", "If the request is fine, make the change here."],
  change_after_booking: ["The customer wants to change a booked delivery", "Change the date in the TMS, tell the customer, then mark this done."],
  duplicate_write_blocked: ["A change is already recorded for this shipment", "Check the shipment record, then reply."],
  reason_not_automated_yet: ["This delivery issue always goes to your team", "Reply to the customer, or make the change they need."],
  wrote_again: ["The customer wrote again after the case was finished", "Read the last message and reply."],
  shipment_state_changed: ["The shipment changed in the TMS, so nothing was sent", "Check it in the TMS, then tell the customer."],
  write_failed: ["The TMS refused the change", "Try another option, or fix it in the TMS."],
  write_unconfirmed: ["The TMS never confirmed the change", askAgain],
  write_not_in_timeline: ["The TMS accepted the change but does not show it", askAgain],
};
const why = (reason) =>
  whys[reason] ||
  (String(reason).startsWith("unsupported_language")
    ? ["Relay does not speak this customer's language", "Someone who does should reply."]
    : [human(reason || "Needs a person"), "Reply to the customer, or make the change they need."]);
const slots = { morning: "morning", afternoon: "afternoon", evening: "evening" };
const day = (iso) =>
  new Date(iso + "T00:00:00Z").toLocaleDateString("en-IN", { timeZone: "UTC", weekday: "short", day: "numeric", month: "short" });
const asking = { address: "Relay is asking for the address", prepaid: "Relay is asking how they want to pay", refusal: "Relay is asking: deliver again or return" };
const tabOf = (r) => r.view || r.desk?.view;
/* One sentence that says where any case stands, and one that says what to do. */
function standing(r) {
  if (tabOf(r) === "needs") {
    if (r.opted_out) return ["The TMS did not record this customer's opt-out", "Record it in the TMS, then mark this done."];
    if (r.state === "escalated") return why(r.escalation_reason);
    return ["An operator has this chat", "Relay stays silent until you hand it back or finish the case."];
  }
  if (r.opted_out) return ["The customer opted out", "Relay sends nothing more."];
  const last = r.actions.filter((a) => a.kind !== "opt_out" && !["failed", "cancelled"].includes(a.status)).at(-1);
  if (r.state === "resolved" && last)
    return [(last.kind === "reattempt" ? "Delivery booked for " + day(last.payload.date) + ", " + slots[last.payload.slot] : finished[last.kind]), "Relay answers if the customer writes again."];
  if (r.state === "resolved") return ["Resolved", ""];
  if (r.state === "closed") return [r.escalation_reason === "closed_by_desk" ? "Marked done by an operator" : "Closed politely by Relay", ""];
  if (r.state === "booking") return ["Being confirmed with the TMS", "Relay tells the customer as soon as the TMS accepts it."];
  if (r.state === "opened" && !r.replied) return ["Waiting for the customer's first reply", "Relay sends one reminder, then passes the case to you."];
  if (r.state === "awaiting_confirmation") return ["Waiting for the customer to say yes", "Nothing is changed before that."];
  return [asking[r.workflow] || "Relay is asking for a day and time", "Step in at any time."];
}
const finished = { address: "Address corrected", prepaid: "Switched to prepaid, payment link sent", rto: "Return to sender confirmed" };
const statuses = { ndr: "Not delivered yet", reattempt_scheduled: "New attempt booked", out_for_delivery: "Out for delivery", delivered: "Delivered", rto_confirmed: "Returning to sender" };
const inTms = (s) => statuses[String(s).toLowerCase()] || human(String(s).toLowerCase());
const waited = (x) => (ago(x) === "just now" ? "just now" : "waiting " + ago(x));
const ago = (x) => {
  const minutes = Math.max(0, Math.round((Date.now() - new Date(x)) / 60000));
  return minutes < 1 ? "just now" : minutes < 60 ? minutes + " min" : minutes < 2880 ? Math.round(minutes / 60) + " h" : Math.round(minutes / 1440) + " days";
};
const options = (id, obj) =>
  Object.entries(obj).forEach(([k, v]) => $(id).add(new Option(v, k)));
for (let id of ["language", "lang"]) options(id, Object.fromEntries(languages.map((l) => [l.code, l.name === l.native ? l.name : l.name + " (" + l.native + ")"])));
for (const l of languages)
  if (l.code !== "hinglish") $("speechLang").add(new Option(l.native, l.locale));
for (let id of ["reason", "issue"]) options(id, reasons);
let key = "",
  cid = "",
  current,
  offset = 0,
  seq = 0,
  tab = "", // needs, active, done or all
  repick = false, // the list changed on purpose: show its first case
  active = false,
  sending = false,
  busy = false,
  outgoing = null,
  timer;
const drafts = new Map(), // unsent text, kept per case
  checks = new Map(); // what the TMS said when an operator asked
function error(e) {
  $("error").hidden = !e;
  $("error").textContent = e?.message || "";
  if (e) $("status").textContent = "Not connected";
}
const preview = document.body.dataset.practice === "true";
async function api(url, body, method) {
  if (preview) url = url.replace("/api/ops/", "/api/preview/").replace("/api/chat/", "/api/preview/chat/");
  const res = await fetch(url, {
    cache: "no-store",
    headers: {
      Authorization: "Bearer " + key,
      "Content-Type": "application/json",
    },
    method: method || (body ? "POST" : "GET"),
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) {
    let d = (await res.json().catch(() => ({}))).detail;
    throw Error(
      res.status === 401
        ? "Check your operations token."
        : typeof d === "string"
          ? d
          : "Request failed (" + res.status + ")",
    );
  }
  return res.json();
}
let stopAudio = null, dictated = false, note = null, browserMic = false, shown = { cid: "", rows: [] };
function renderThread(d) {
  current = d;
  if (customer && stopAudio) {
    $("speech").hidden = d.opted_out;
    // One microphone: Relay's own, or the browser's where that is not available.
    $("transcribe").hidden = !d.calling_agent;
    $("record").hidden = d.calling_agent && !browserMic;
    draw(
      $("choices"),
      d.choices.map((c) => '<button class="button" type="button" data-text="' + esc(c.text) + '">' + esc(c.label) + "</button>").join(""),
    );
    $("choices").hidden = !d.choices.length;
    if (!d.calling_agent) note?.stop();
    if (d.opted_out) stopAudio();
    $("reminderVoice").hidden = !d.reminded || d.human_takeover;
    if (!$("speechLang").dataset.selected) {
      $("speechLang").value = byCode[d.language]?.locale || "en-IN";
    }
  }
  $("title").textContent = customer ? "Delivery support" : d.shipment.awb;
  draw($("badge"), tag(customer ? (d.opted_out ? "opted_out" : d.human_takeover ? "human" : "assistant") : d.opted_out && d.desk.view === "done" ? "opted_out" : d.desk.view));
  $("composer").hidden = d.opted_out;
  $("hint").textContent = d.opted_out
    ? "Messages stopped. This customer opted out."
    : customer
      ? "Reply STOP to opt out."
      : d.human_takeover
        ? "You have this chat. Relay is silent."
        : d.desk.view === "active"
          ? "Sending a message takes this chat over from Relay."
          : "";
  if (!customer) renderCase(d);
  const rows = d.messages.map(
    (m) =>
      '<div class="bubble ' +
      ((m.actor === "customer") === customer ? "mine" : "") +
      '" dir="auto">' +
      esc(m.text) +
      "<small>" +
      (customer && m.actor === "customer" ? "You" : { agent: "Operator", bot: "Relay", customer: "Customer" }[m.actor]) +
      (m.channel === "voice" ? ", by voice" : "") +
      ", " +
      time(m.at) +
      "</small></div>",
  );
  const stream = $("stream");
  const before = shown.cid === cid ? shown.rows : [];
  if (before.length > rows.length || before.some((row, i) => row !== rows[i])) {
    stream.innerHTML = "";
    before.length = 0;
  }
  if (rows.length > before.length) {
    if (!before.length) stream.innerHTML = "";
    const fresh = document.createElement("template");
    fresh.innerHTML = rows.slice(before.length).join("");
    const added = [...fresh.content.children];
    stream.append(...added);
    stream.scrollTop = stream.scrollHeight;
    if (before.length) enter(added, { opacity: 0, y: 14, stagger: 0.07 });
  }
  shown = { cid, rows };
  if (customer) return;
  const made = new Set(d.timeline.filter((e) => e.kind === "action.requested" && e.actor === "agent").map((e) => e.action_id));
  const facts = {
    "Delivery issue": reasons[d.shipment.reason_code] || human(d.shipment.reason_code.toLowerCase()),
    "Courier's note": d.shipment.courier_remark,
    Attempt: d.shipment.attempt_no,
    Payment: d.shipment.payment_mode === "COD" ? "Cash on delivery" : d.shipment.payment_mode && human(d.shipment.payment_mode.toLowerCase()),
    Brand: d.shipment.brand,
    Language: langs[d.language] || d.language,
    "TMS status": checks.get(cid),
  };
  draw(
    $("events"),
    '<dl class="facts">' +
      Object.entries(facts)
        .filter(([, v]) => v != null && v !== "")
        .map(([k, v]) => "<dt>" + k + "</dt><dd>" + esc(v) + "</dd>")
        .join("") +
      "</dl>" +
      d.actions
        .map(
          (a) =>
            '<div class="write"><b>' +
            esc(kinds[a.kind] || human(a.kind)) +
            "</b> " +
            tag(a.escalated && !a.settled_at ? "uncertain" : a.status) +
            (a.payload.date ? "<br>" + esc(day(a.payload.date) + ", " + slots[a.payload.slot]) : "") +
            "<small>" +
            (made.has(a.id) ? "Made by an operator. " : "") +
            (a.attempts === 1 ? "Sent once." : a.attempts ? "Sent " + a.attempts + " times with one reference." : "Not sent yet.") +
            esc(trouble(a)) +
            "</small></div>",
        )
        .join("") +
      "<ol>" +
      d.timeline
        .slice()
        .reverse()
        .map(
          (e) =>
            '<li><time title="' + time(e.at) + '">' + clock(e.at) + "</time><span>" +
            esc(events[e.kind] || human(e.kind)) +
            (e.kind === "conversation.escalated" ? "<small>" + esc(why(e.detail.reason)[0]) + "</small>" : "") +
            "</span></li>",
        )
        .join("") +
      "</ol>",
  );
}
function trouble(a) {
  const stale = /^shipment changed: (?:status_)?(.+)$/.exec(a.last_error || "");
  if (stale) return " The TMS says: " + inTms(stale[1]) + ".";
  return a.status === "failed" && a.last_http_status ? " The TMS answered " + a.last_http_status + "." : "";
}

/* ---- Solving a case ---- */
const solutions = {
  reattempt: ["Book a delivery", "Book delivery"],
  address: ["Correct address", "Save address"],
  prepaid: ["Switch to prepaid", "Send payment link"],
  rto: ["Return to sender", "Return parcel"],
};
const suggested = { ADDRESS_ISSUE: "address", COD_NOT_READY: "prepaid" };
let changing = ""; // the change whose form is open
function renderCase(d) {
  const tab = d.desk.view, [what, next] = standing(d);
  $("case").hidden = false;
  $("case").dataset.view = tab;
  draw($("why"), "<strong>" + esc(what) + "</strong>" + (tab === "needs" ? ' <span class="wait">' + waited(d.updated_at) + "</span>" : "") + (next ? "<p>" + esc(next) + "</p>" : ""));
  const first = d.desk.actions.includes(suggested[d.shipment.reason_code]) ? suggested[d.shipment.reason_code] : "reattempt";
  const order = [...d.desk.actions].sort((a, b) => (b === first) - (a === first));
  const button = (kind, label, strong) =>
    '<button class="button' + (strong ? " primary" : "") + '" type="button" data-do="' + kind + '">' + label + "</button>";
  draw(
    $("solve"),
    (d.desk.recheck ? button("recheck", "Ask the TMS again", true) : "") +
      order.map((kind) => button(kind, solutions[kind][0], tab === "needs" && kind === first)).join("") +
      (tab !== "done" ? button("done", "Mark done") : ""),
  );
  if (changing && changing !== "done" && !d.desk.actions.includes(changing)) closeChange();
  $("solve").hidden = !!changing || !$("solve").childElementCount;
  $("controls").hidden = false;
  const relaySilent = d.human_takeover || d.state === "escalated";
  $("take").hidden = d.opted_out || tab === "done" || d.desk.recheck;
  $("take").textContent = relaySilent ? "Hand back to Relay" : "Take over";
  $("take").dataset.path = relaySilent ? "release" : "takeover";
  $("replies").hidden = d.opted_out;
  draw(
    $("replies"),
    "<small>Ready in " + esc(langs[d.language] || d.language) + ":</small>" +
      Object.entries({ day: "Ask for a day and time", address: "Ask for the address", return: "Deliver again or return?", payment: "Offer online payment" })
        .map(([k, label]) => '<button class="chip" type="button" data-text="' + esc(d.desk.replies[k]) + '">' + label + "</button>")
        .join(""),
  );
}
function caseError(text) {
  $("caseError").hidden = !text;
  $("caseError").textContent = text || "";
}
function closeChange() {
  changing = "";
  $("change").hidden = true;
  $("changeFields").innerHTML = "";
  $("solve").hidden = !$("solve").childElementCount;
}
const pick = (name, value, label, off) =>
  '<label class="pick"><input type="radio" name="' + name + '" value="' + value + '" required' + (off ? " disabled" : "") + "><span>" + esc(label) + "</span></label>";
function openChange(kind) {
  const d = current;
  changing = kind;
  caseError();
  const field = (id, label, extra) => '<label>' + label + '<input id="' + id + '" required autocomplete="off" ' + extra + "></label>";
  $("changeFields").innerHTML = {
    reattempt:
      '<fieldset><legend>Day</legend>' + d.desk.dates.map((x) => pick("day", x.date, day(x.date))).join("") + "</fieldset>" +
      '<fieldset><legend>Time</legend>' + Object.keys(slots).map((x) => pick("slot", x, human(x))).join("") + "</fieldset>",
    address:
      '<div class="address">' + field("line1", "House and street", 'maxlength="200"') + field("landmark", "Landmark", 'maxlength="120"') +
      field("city", "City", 'maxlength="80"') + field("pincode", "PIN code", 'inputmode="numeric" pattern="[1-9][0-9]{5}" maxlength="6" title="Six digits"') + "</div>",
    prepaid: "<p>The TMS sends the customer a payment link.</p>",
    rto: "<p>The parcel goes back to the seller. Relay cannot undo this.</p>",
    done: "<p>The TMS has not confirmed the last change. Look it up there before you finish.</p>",
  }[kind];
  $("agreed").checked = false;
  $("agreed").required = true;
  $("agreedText").textContent = kind === "done" ? "I checked this change in the TMS" : "The customer agreed to this";
  $("apply").textContent = kind === "done" ? "Mark done" : solutions[kind][1];
  $("changeNote").textContent = kind === "done" ? "" : "Relay tells the customer in " + (langs[d.language] || d.language) + " once the TMS accepts it.";
  $("solve").hidden = true;
  $("change").hidden = false;
  enter([$("change")], { opacity: 0, y: -6 });
  $("changeFields").querySelector("input")?.focus();
}
/* A slot that has started, or that the chosen day does not have, cannot be picked. */
$("change").onchange = () => {
  const chosen = $("change").elements.day?.value;
  if (!chosen) return;
  const open = current.desk.dates.find((x) => x.date === chosen)?.slots || [];
  for (const input of $("change").querySelectorAll('[name="slot"]')) {
    input.disabled = !open.includes(input.value);
    if (input.disabled) input.checked = false;
  }
};
$("cancelChange").onclick = closeChange;
$("change").onsubmit = (e) => {
  e.preventDefault();
  const form = $("change").elements, kind = changing;
  if (kind === "done") return act($("apply"), "done", { checked: true }, () => "Marked done.");
  const body = { action: kind, customer_agreed: $("agreed").checked };
  if (kind === "reattempt") Object.assign(body, { date: form.day.value, slot: form.slot.value });
  if (kind === "address") body.address = Object.fromEntries(["line1", "landmark", "city", "pincode"].map((k) => [k, $(k).value.trim()]));
  const said = { ...finished, reattempt: body.date && "Delivery booked for " + day(body.date) + ", " + body.slot }[kind];
  act($("apply"), "resolve", body, ({ status }) => outcome(status, said));
};
/* Only the TMS's own answer counts as done. */
const outcome = (status, said) =>
  status === "failed"
    ? null
    : ["verified", "acknowledged"].includes(status)
      ? said + ". The customer has been told."
      : "Sent. Relay is still confirming it with the TMS.";
$("solve").onclick = (e) => {
  const kind = e.target.closest("[data-do]")?.dataset.do;
  if (!kind) return;
  if (kind === "recheck") act(e.target, "recheck", {}, ({ status }) => (status === "uncertain" ? null : outcome(status, "The TMS confirmed the change")));
  else if (kind === "done" && !current.desk.recheck) act(e.target, "done", {}, () => "Marked done.");
  else openChange(kind);
};
async function act(button, path, body, says, stay) {
  if (busy || sending) return;
  const id = cid, awb = current.shipment.awb;
  busy = button.disabled = true;
  caseError();
  $("status").textContent = "Working…";
  try {
    const text = says(await api(ops + "conversations/" + id + "/" + path, { agent: "desk", ...body }));
    closeChange();
    if (text) {
      toast(text, awb, id);
      if (tab === "needs" && !stay) {
        drafts.delete(id);
        cid = ""; // on to the next person waiting
        $("main").classList.remove("reading");
      }
    } else caseError("Nothing was changed. The TMS did not accept it.");
  } catch (e) {
    caseError(e.message);
  } finally {
    busy = button.disabled = false;
  }
  await refresh();
}
let toastTimer;
function toast(text, awb, id) {
  clearTimeout(toastTimer);
  $("toast").innerHTML = "<span><b>" + esc(awb) + "</b> " + esc(text) + "</span>" + (id ? '<button class="button" type="button">Open case</button>' : "");
  $("toast").hidden = false;
  enter([$("toast")], { opacity: 0, y: 20 });
  if (id)
    $("toast").querySelector("button").onclick = () => {
      $("toast").hidden = true;
      tab = "all";
      offset = 0;
      select(id);
    };
  toastTimer = setTimeout(() => ($("toast").hidden = true), 8000);
}
$("replies").onclick = (e) => {
  const text = e.target.closest("[data-text]")?.dataset.text;
  if (!text) return;
  $("input").value = text;
  $("input").focus();
};
$("choices").onclick = (e) => {
  const text = e.target.closest("[data-text]")?.dataset.text;
  if (text) send(text);
};
$("back").onclick = () => $("main").classList.remove("reading");
function clearThread() {
  shown = { cid: "", rows: [] };
  $("stream").textContent = "";
  draw($("events"), "");
}
function show(id) {
  if (cid) drafts.set(cid, $("input").value);
  cid = id;
  current = null;
  $("input").value = drafts.get(id) || "";
  closeChange();
  caseError();
  $("case").hidden = $("controls").hidden = $("composer").hidden = $("replies").hidden = true;
  $("badge").textContent = $("hint").textContent = "";
  drawn.delete($("badge"));
  clearThread();
  $("title").textContent = id ? "Loading…" : "Select a shipment";
}
function select(id) {
  if (sending || busy) return;
  if (id !== cid) show(id);
  $("main").classList.add("reading");
  refresh();
}
async function refresh() {
  const n = ++seq;
  try {
    if (customer) {
      let d = await api("/api/chat/" + cid);
      if (n !== seq) return;
      renderThread(d);
    } else {
      const wanted = (view) => {
        const q = new URLSearchParams({ limit: limit + 1, offset });
        if (view !== "all") q.set("view", view);
        for (const id of ["reason", "language", "q"]) if ($(id).value.trim()) q.set(id, $(id).value.trim());
        return api(ops + "conversations?" + q);
      };
      let [stats, list] = await Promise.all([api(ops + "metrics"), wanted(tab || "needs")]);
      if (!tab && n === seq) {
        // Start with the people who are waiting; with nobody waiting, show everything.
        tab = list.counts.needs ? "needs" : "all";
        if (tab === "all") list = await wanted("all");
      }
      if (n !== seq) return;
      $("login").hidden = true;
      $("exit").hidden = preview;
      $("demo").hidden = !(stats.demo ?? stats.simulator);
      $("subtitle").textContent =
        (preview ? "Practice data only" : ({simulator:"Local simulator",sandbox:"TMS sandbox"}[stats.tms_mode] || "Connected TMS")) +
        ", times in IST" +
        (stats.cost_per_rescue_inr == null
          ? ""
          : ", ₹" + stats.cost_per_rescue_inr + " per rescued order");
      const minutes = stats.median_seconds == null ? "–" : stats.median_seconds < 60 ? stats.median_seconds + " s" : Math.round(stats.median_seconds / 60) + " min";
      draw(
        $("stats"),
        [
          ["Contacted", stats.contacted],
          ["Replied", stats.replied],
          ["Resolved", stats.resolved],
          ["With the team", stats.escalated],
          ["Median to resolve", minutes],
          ["Delivered after rescue", stats.rescued_pct == null ? "–" : stats.rescued_pct + "%", "From " + stats.final_shipments + " shipments with a final outcome in the TMS"],
        ]
          .map(([k, v, why]) => '<div title="' + esc(why) + '"><dt>' + k + "</dt><dd>" + esc(v) + "</dd></div>")
          .join(""),
      );
      $("brandsbtn").hidden = preview;
      renderSafety(stats);
      for (const button of $("views").children) {
        button.setAttribute("aria-pressed", button.dataset.view === tab);
        button.querySelector("b").textContent = list.counts[button.dataset.view];
      }
      document.title = (list.counts.needs ? "(" + list.counts.needs + ") " : "") + "Relay desk";
      const rows = list.items.slice(0, limit);
      // The open case stays open, whatever the list does, until the operator moves on.
      if (!sending && !busy && (!cid || (repick && !rows.some((r) => r.conversation_id === cid)))) show(rows[0]?.conversation_id || "");
      repick = false;
      const list_html =
        rows
          .map(
            (r) =>
              '<button class="ticket" data-cid="' +
              esc(r.conversation_id) +
              '" aria-current="' +
              (cid === r.conversation_id) +
              '"><b>' +
              esc(r.shipment.awb) +
              "</b>" +
              tag(r.opted_out && r.view === "done" ? "opted_out" : r.view) +
              "<span>" +
              esc(standing(r)[0]) +
              "</span><small>" +
              esc([reasons[r.shipment.reason_code] || human(r.shipment.reason_code.toLowerCase()), r.shipment.brand, langs[r.language] || r.language].filter(Boolean).join(", ")) +
              ", " +
              (r.view === "needs" ? waited(r.updated_at) : ago(r.updated_at) === "just now" ? "just now" : ago(r.updated_at) + " ago") +
              "</small></button>",
          )
          .join("") ||
        '<p class="empty">' +
          (["q", "language", "reason"].some((id) => $(id).value)
            ? "No shipment matches this search."
            : { needs: "Nobody is waiting for your team.", active: "Relay has no open chats.", done: "Nothing finished yet." }[tab] ||
              "No failed deliveries yet. They appear here as soon as the TMS reports one.") +
          "</p>";
      const focused = document.activeElement?.dataset?.cid;
      if (draw($("items"), list_html) && focused) $("items").querySelector('[data-cid="' + focused + '"]')?.focus();
      $("page").textContent = "Page " + (offset / limit + 1);
      $("prev").disabled = !offset;
      $("next").disabled = list.items.length <= limit;
      if (cid) {
        const d = await api(ops + "conversations/" + cid);
        if (n !== seq) return;
        renderThread(d);
      }
    }
    $("main").hidden = false;
    active = true;
    $("status").textContent = "Up to date";
    error();
  } catch (e) {
    if (n === seq) error(e);
  }
}
const closeSafety = () => $("safety").removeAttribute("open");
document.addEventListener("click", (e) => $("safety").contains(e.target) || closeSafety());
document.addEventListener("keydown", (e) => e.key === "Escape" && closeSafety());
$("items").onclick = (e) => {
  const row = e.target.closest("[data-cid]");
  if (row) select(row.dataset.cid);
};
$("auth").onsubmit = (e) => {
  e.preventDefault();
  key = $("token").value.trim();
  $("token").value = "";
  refresh();
};
$("exit").onclick = () => location.reload();
$("prev").onclick = () => {
  offset -= limit;
  refresh();
};
$("next").onclick = () => {
  offset += limit;
  refresh();
};
$("views").onclick = (e) => {
  const view = e.target.closest("[data-view]")?.dataset.view;
  if (!view) return;
  tab = view;
  offset = 0;
  repick = true;
  refresh();
};
$("filters").oninput = () => {
  offset = 0;
  repick = true;
  clearTimeout(timer);
  timer = setTimeout(refresh, 250);
};
function renderSafety(stats) {
  const w = stats.writes, s = stats.safety;
  $("safety").hidden = !w || !s;
  if (!w || !s) return;
  const item = (n, label, title, warn) =>
    '<div title="' + esc(title) + '"' + (warn && n ? ' class="warn"' : "") +
    "><dt>" + esc(label) + "</dt><dd>" + n + "</dd></div>";
  $("safetySummary").textContent = w.needs_person
    ? w.needs_person + (w.needs_person === 1 ? " write needs" : " writes need") + " a person"
    : w.verified + (w.verified === 1 ? " write" : " writes") + " confirmed by the TMS";
  draw($("safetyList"), [
    item(w.verified, "Writes confirmed by the TMS", "Re-attempts, address, payment and return updates confirmed by the TMS"),
    item(w.confirming, "Being confirmed", "Sent or queued; Relay is still confirming the result"),
    item(w.needs_person, "Need a person", "Result unknown after retries, or the shipment changed: a person must check", true),
    item(w.failed, "Refused by the TMS", "The TMS refused the change; the customer was told and the case went to the desk", true),
    item(w.retries, "Retries with the same reference", "Extra send attempts with the same idempotency key"),
    item(s.lost_responses_recovered, "Lost replies recovered", "The TMS applied a write but the reply was lost; Relay found it in the timeline instead of sending it again"),
    item(s.duplicates_blocked, "Duplicates blocked", "Repeated confirmations or a change already in place: no second write"),
    item(s.stale_writes_blocked, "Stopped, shipment changed", "The shipment changed elsewhere (delivered, returned, opted out) before the write"),
    item(s.messages_held, "Messages held after STOP or takeover", "Automated messages not sent because the customer opted out or a person took over"),
    item(s.reminders_deferred, "Reminders held for quiet hours", "Reminders moved out of the brand's night-time quiet hours"),
    item(s.payment_data_masked, "Payment details masked", "Card numbers, CVV, OTP or PINs typed by customers, removed before storage"),
    item(s.resends_ignored, "Repeated messages ignored", "A customer message sent again after a lost reply was recognised and not processed twice"),
  ].join(""));
}
let brandData = null;
const hours = Array.from({ length: 24 }, (_, h) => [h, String(h).padStart(2, "0") + ":00"]);
for (const id of ["brandfrom", "brandto"])
  $(id).innerHTML = hours.map(([h, t]) => '<option value="' + h + '">' + t + "</option>").join("");
const actionNames = { reattempt: "Re-attempt delivery", address: "Correct the address", prepaid: "Switch to prepaid", rto: "Return to origin" };
function brandFill() {
  const item = brandData.items.find((b) => b.brand === $("brandpick").value);
  if (!item) return;
  const st = item.settings;
  $("brandname").value = st.display_name || "";
  $("brandname").placeholder = item.brand;
  $("brandactions").innerHTML = "<legend>Actions Relay may take</legend>" + brandData.actions
    .map((a) => '<label class="check"><input type="checkbox" name="action" value="' + a + '"' + (st.actions_enabled.includes(a) ? " checked" : "") + "> " + esc(actionNames[a] || a) + "</label>")
    .join("");
  $("brandlangs").innerHTML = "<legend>Languages for automatic actions</legend>" + brandData.languages
    .map((l) => '<label class="check"><input type="checkbox" name="lang" value="' + l + '"' + (st.languages.includes(l) ? " checked" : "") + "> " + esc(langs[l] || l) + "</label>")
    .join("");
  $("brandreminder").value = st.reminder_minutes;
  const quiet = st.quiet_start_hour !== st.quiet_end_hour;
  $("brandquiet").checked = quiet;
  $("brandfrom").value = quiet ? st.quiet_start_hour : 21;
  $("brandto").value = quiet ? st.quiet_end_hour : 9;
  $("brandhours").hidden = !quiet;
  $("brandreset").disabled = !item.custom;
  $("brandnote").textContent = item.custom ? "This brand has its own settings." : "This brand uses the defaults.";
}
function brandShow(data, keep) {
  brandData = data;
  const any = data.items.length > 0;
  $("brandsempty").hidden = $("brandsfoot").hidden = any;
  $("brandform").hidden = !any;
  if (!any) return;
  const pick = keep && data.items.some((b) => b.brand === keep) ? keep : data.items[0].brand;
  $("brandpick").innerHTML = data.items
    .map((b) => '<option value="' + esc(b.brand) + '">' + esc(b.brand) + (b.custom ? " (own settings)" : "") + "</option>")
    .join("");
  $("brandpick").value = pick;
  brandFill();
}
$("brandsbtn").onclick = async () => {
  try {
    brandShow(await api(ops + "brands"));
    openDialog($("brands"));
  } catch (e) {
    error(e);
  }
};
$("brandpick").onchange = brandFill;
$("brandquiet").onchange = () => ($("brandhours").hidden = !$("brandquiet").checked);
$("brandclose").onclick = $("brandsclose2").onclick = () => $("brands").close();
$("brandform").onsubmit = async (ev) => {
  ev.preventDefault();
  const brand = $("brandpick").value;
  const picked = (name) => [...$("brandform").querySelectorAll('input[name="' + name + '"]:checked')].map((x) => x.value);
  const quiet = $("brandquiet").checked;
  const body = {
    display_name: $("brandname").value.trim() || null,
    actions_enabled: picked("action"),
    languages: picked("lang"),
    reminder_minutes: Number($("brandreminder").value),
    quiet_start_hour: quiet ? Number($("brandfrom").value) : 0,
    quiet_end_hour: quiet ? Number($("brandto").value) : 0,
  };
  if (!body.languages.length) {
    $("brandnote").textContent = "Pick at least one language. To send every case to your team, switch the actions off.";
    return;
  }
  if (quiet && body.quiet_start_hour === body.quiet_end_hour) {
    $("brandnote").textContent = "Quiet hours need different start and end times.";
    return;
  }
  try {
    $("brandsave").disabled = true;
    brandShow(await api(ops + "brands/" + encodeURIComponent(brand), body, "PUT"), brand);
    $("brandnote").textContent = "Saved. New messages and actions for " + brand + " follow these settings.";
  } catch (e) {
    $("brandnote").textContent = e.message;
  } finally {
    $("brandsave").disabled = false;
  }
};
$("brandreset").onclick = async () => {
  const brand = $("brandpick").value;
  try {
    brandShow(await api(ops + "brands/" + encodeURIComponent(brand), null, "DELETE"), brand);
    $("brandnote").textContent = "Back to defaults for " + brand + ".";
  } catch (e) {
    $("brandnote").textContent = e.message;
  }
};
$("demo").onclick = () => openDialog($("dialog"));
$("cancel").onclick = () => $("dialog").close();
$("create").onclick = async () => {
  try {
    $("create").disabled = true;
    let r = await api(ops + "demo", {
      reason: $("issue").value,
      language: $("lang").value,
    });
    $("dialog").close();
    for (let k of ["q", "reason", "language"]) $(k).value = "";
    tab = "all";
    offset = 0;
    select(r.conversation_id);
  } catch (e) {
    $("dialog").close();
    error(e);
  } finally {
    $("create").disabled = false;
  }
};
$("take").onclick = () => {
  const { path } = $("take").dataset;
  if (path === "takeover") return act($("take"), path, {}, () => "You have this chat. Relay is silent until you hand it back.", true);
  act($("take"), path, {}, () => "Handed back. Relay answers the customer's next message.");
};
$("check").onclick = async () => {
  const id = cid;
  $("check").disabled = true;
  caseError();
  try {
    const d = await api(ops + "conversations/" + id + "/refresh", {});
    const text = d.note || inTms(d.status);
    checks.set(id, text + (d.note ? "" : ", checked " + clock(Date.now())));
    toast(d.note || "In the TMS: " + text + ".", current?.shipment.awb || "");
    await refresh();
  } catch (e) {
    caseError(e.message);
  } finally {
    $("check").disabled = false;
  }
};
$("view").onclick = async () => {
  let w = window.open("about:blank");
  try {
    if (!w) throw Error("Allow pop-ups to open the customer view.");
    w.opener = null;
    w.location = (await api(ops + "conversations/" + cid + "/link")).link;
  } catch (e) {
    w?.close();
    error(e);
  }
};
$("composer").onsubmit = (e) => {
  e.preventDefault();
  send($("input").value.trim());
};
async function send(text) {
  if (!text || sending || busy) return;
  stopAudio?.();
  // Sending the same draft again after a failure reuses its ref, so a
  // message that did arrive is not processed twice.
  if (!outgoing || outgoing.text !== text) {
    const bytes = crypto.getRandomValues(new Uint8Array(16));
    outgoing = {text, ref: Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("")};
  }
  sending = true;
  $("send").disabled = true;
  $("status").textContent = "Sending…";
  try {
    // Writing to the customer means taking the chat: Relay stops first.
    if (!customer && !current.human_takeover) await api(ops + "conversations/" + cid + "/takeover", { agent: "desk" });
    await api(
      customer
        ? "/api/chat/" + cid
        : ops + "conversations/" + cid + "/reply",
      customer ? {text, dictated, ref: outgoing.ref} : {text},
    );
    outgoing = null;
    $("input").value = "";
    drafts.delete(cid);
    dictated = false;
    $("audioStatus").textContent = "";
    await refresh();
  } catch (err) {
    if (customer) error(err);
    else caseError(err.message);
  } finally {
    sending = false;
    $("send").disabled = false;
  }
}
$("transcribe").onclick = async () => {
  const notice = $("audioStatus");
  if (!customer || preview || !current?.calling_agent) return;
  if (note) { note.stop(); return; }
  if (typeof noteRecorderSupported !== "function" || !noteRecorderSupported()) {
    notice.textContent = "Recording is not supported in this browser. Type instead.";
    return;
  }
  if ($("input").value.trim()) {
    notice.textContent = "Clear the current draft first.";
    return;
  }
  stopAudio?.();
  try {
    note = await startNote(30000);
  } catch {
    notice.textContent = "Microphone unavailable. Type instead.";
    return;
  }
  $("transcribe").textContent = "Stop and transcribe";
  notice.textContent = "Recording…";
  const blob = await note.done;
  note = null;
  $("transcribe").textContent = "Record voice note";
  if (!blob || blob.size > 1000000) {
    notice.textContent = blob ? "Recording too long. Keep it under 30 seconds." : "No audio captured.";
    return;
  }
  $("transcribe").disabled = true;
  notice.textContent = "Transcribing…";
  try {
    const lang = $("speechLang").dataset.selected ? $("speechLang").value : "auto";
    const res = await fetch("/api/chat/" + encodeURIComponent(cid) + "/transcribe?language=" + encodeURIComponent(lang), {
      method: "POST", headers: {Authorization: "Bearer " + key, "Content-Type": blob.type}, body: blob
    });
    if (!res.ok) throw Error();
    const data = await res.json();
    if (!current?.calling_agent || $("input").value || sending) {
      notice.textContent = "Draft or chat changed. Recording discarded.";
      return;
    }
    $("input").value = data.text;
    dictated = true;
    notice.textContent = "Review the transcript and press Send.";
  } catch {
    browserMic = !$("record").disabled;
    $("record").hidden = !browserMic;
    notice.textContent = browserMic ? "Voice notes are unavailable now. Press Speak, or type." : "Voice notes are unavailable now. Type your reply.";
  } finally {
    $("transcribe").disabled = false;
  }
};
if (preview) {
  key = localStorage.getItem("relay.practice");
  if (!key) {
    key = "demo_" + crypto.randomUUID().replaceAll("-", "");
    localStorage.setItem("relay.practice", key);
  }
}
if (customer) {
  if (preview) cid = location.hash.slice(1).split(".")[0];
  else [cid, key] = location.hash.slice(1).split(".");
  if (typeof enableSpeech === "function") {
    $("speechLang").onchange = () => { $("speechLang").dataset.selected = "yes"; };
    stopAudio = enableSpeech({
      mic: $("record"), play: $("playAudio"), status: $("audioStatus"),
      input: $("input"), language: () => $("speechLang").value,
      voice: () => byCode[current?.language]?.locale || "hi-IN",
      onTranscript: () => { dictated = true; },
      latest: () => current?.messages?.filter(m => m.actor !== "customer").at(-1)?.text,
    });
    const browserPlay = $("playAudio").onclick, browserStop = stopAudio;
    let player = null;
    stopAudio = () => {
      if (player) { player.pause(); player = null; $("playAudio").textContent = "Listen"; }
      browserStop();
    };
    $("playAudio").onclick = async () => {
      if (player) { player.pause(); player = null; $("playAudio").textContent = "Listen"; $("audioStatus").textContent = ""; return; }
      if (!current?.server_voice) return browserPlay();
      browserStop();
      $("audioStatus").textContent = "Preparing audio…";
      try {
        const res = await fetch("/api/chat/" + encodeURIComponent(cid) + "/speak", {method: "POST", headers: {Authorization: "Bearer " + key}});
        if (!res.ok) throw Error();
        const url = URL.createObjectURL(await res.blob());
        const audio = player = new Audio(url);
        audio.onended = audio.onerror = () => {
          URL.revokeObjectURL(url);
          if (player === audio) { player = null; $("playAudio").textContent = "Listen"; $("audioStatus").textContent = ""; }
        };
        $("playAudio").textContent = "Stop audio";
        $("audioStatus").textContent = "Playing latest reply…";
        await audio.play();
      } catch {
        player = null;
        $("audioStatus").textContent = "Server audio unavailable. Trying browser speech.";
        browserPlay();
      }
    };
  }
  document.body.className = "customer";
  $("label").textContent = preview ? "Practice chat, made-up details only" : "Delivery support";
  for (let k of ["desk", "queue", "activity"]) $(k).hidden = true;
  refresh();
} else if (preview) {
  $("label").textContent = "Practice desk";
  (async () => {
    try {
      const list = await api(ops + "conversations?limit=1");
      if (!list.items.length) {
        // One chat with Relay, and one customer who asked for a person.
        const made = [];
        for (const reason of ["FUTURE_DELIVERY_REQUESTED", "CUSTOMER_NOT_REACHABLE"])
          made.push((await api(ops + "demo", { reason, language: "en" })).conversation_id);
        await api("/api/chat/" + made[1], { text: "I'm travelling. Can a person help me?" });
      }
      await refresh();
    } catch (e) {
      error(e);
    }
  })();
} else $("login").hidden = false;
setInterval(() => {
  if (active && !sending && !document.hidden) refresh();
}, 4000);
