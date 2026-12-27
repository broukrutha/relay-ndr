/* The delivery desk, for operators (/ops) and as a practice desk (/desk). */
"use strict";
const practice = document.body.dataset.practice === "true";
const demoAvailable = document.body.dataset.public === "true";
const staffEntry = new URLSearchParams(location.search).get("staff") === "1" || !!location.hash;
$("guestDesk").hidden = !demoAvailable;
$("brandScope").hidden = !practice;
/* A pass for the TMS account somebody opened with its key; without one, this browser's own demo account. */
let pass = practice && store.getItem("relay.account");
if (pass) $("brandScope").textContent = "Changes apply to every chat in this TMS account, also those the evaluation API starts.";
const ops = practice ? "/api/preview/" : "/api/ops/";
const LIMIT = 20;
let cid = ""; // the open case
let current = null; // and what the server last said about it
let queue = null, numbers = null;
let tab = ""; // needs, active, done or all; empty until the first answer
let offset = 0;
let follows = false; // the list changed on purpose: show its first case
let busy = false; // a button is working
let changing = ""; // the change whose form is open
const seen = new Map(); // the last known state of each case, to show it at once
const SHOWN = 3; // ways to solve a case that stand outside the More menu, where there is room
let row = {}; // how many of them fit in one row, and for which ways and width
const menus = "popover" in HTMLElement.prototype;
const drafts = new Map(); // unsent text, kept per case
const checks = new Map(); // what the TMS said when an operator asked
const operator = () => (practice ? "desk" : store.getItem("relay.operator") || "desk");
const caseUrl = (id, path) => ops + "conversations/" + encodeURIComponent(id) + (path ? "/" + path : "");
const wide = matchMedia("(min-width: 721px)");
const lastId = (c) => c?.messages.at(-1)?.id || 0;
const reading = () => !document.hidden && (wide.matches || $("main").className === "reading");

const alerts = notifications({ base: () => ops.slice(0, -1), scope: () => (practice ? "practice" : "desk"), button: $("bell") });
const end = atTheEnd($("scroll"), $("end"), $("newest"));
const fit = growing($("input"), $("composer"));
const live = follow({
  url: ops + "updates",
  query() {
    const q = { limit: LIMIT + 1, offset: tab === "waiting" ? 0 : offset };
    if (tab !== "all") q.view = tab && tab !== "waiting" ? tab : "needs";
    for (const id of ["reason", "language", "q"]) if ($(id).value.trim()) q[id] = $(id).value.trim();
    if (cid) q.case = cid;
    if (current && reading()) q.seen = lastId(current);
    return q;
  },
  apply,
  state(now, problem) {
    if (now === "refused") return signIn(problem);
    $("status").textContent = { live: "Live", resting: "Live", paused: "Paused. Tap to continue.", lost: navigator.onLine ? "Reconnecting…" : "Offline" }[now];
    $("status").className = ["lost", "paused"].includes(now) ? "lost" : "live";
    $("error").hidden = now !== "lost" || !problem || !!queue;
    $("error").textContent = problem?.message || "";
    if (now !== "lost") out.retry();
  },
});

/* ---- What arrives ---- */
function apply(news, asked) {
  // First: what has arrived is not sent again, and the queue below may ask for another tab.
  if (news.metrics) renderNumbers((numbers = news.metrics));
  if (news.queue) {
    const before = queue;
    queue = news.queue;
    if (!tab) {
      // Start with the people who are waiting; with nobody waiting, show everything.
      tab = queue.counts.needs || !queue.counts.all ? "needs" : "all";
      if (tab === "all") return live.look();
    }
    if (practice && !pass && !queue.counts.all && !filtered() && !setup.started) return setup.begin();
    renderQueue(); // may open the first case by itself
    if (before && queue.counts.waiting > before.counts.waiting && !filtered()) {
      chime();
      const row = queue.items.find((r) => !before.items.some((b) => b.conversation_id === r.conversation_id));
      if (tab !== "needs") toast("A case needs a person.", { action: "Show", press: () => showTab("needs") });
      else if (row && row.conversation_id !== cid) toast("needs a person.", { strong: row.shipment.awb, action: "Open", press: () => open_(row.conversation_id) });
    }
  }
  if (news.case) showCase(news.case);
  else if (news.case === null && asked.get("case") === cid && !busy) missing();
  $("welcome").hidden = $("login").hidden = true;
  $("main").hidden = false;
  $("bell").hidden = false;
  $("exit").hidden = practice;
  $("brandsbtn").hidden = false;
  follows = false;
}
const filtered = () => ["q", "language", "reason"].some((id) => $(id).value.trim());
function missing() {
  const id = cid;
  seen.delete(id);
  open_("");
  toast(practice ? "This case belongs to a demo account on another device." : "We could not find this case.");
}

/* ---- The queue ---- */
const ago = (x) => {
  const minutes = Math.max(0, Math.round((Date.now() - new Date(x)) / 60000));
  return minutes < 1 ? "now" : minutes < 60 ? minutes + " min" : minutes < 2880 ? Math.round(minutes / 60) + " h" : Math.round(minutes / 1440) + " days";
};
const waited = (x) => (ago(x) === "now" ? "just now" : "waiting " + ago(x));
const speakers = { customer: "Customer", bot: "Relay", agent: "Team" };
function renderQueue() {
  for (const button of $("views").children) {
    button.setAttribute("aria-pressed", button.dataset.view === tab);
    button.querySelector("b").textContent = queue.counts[button.dataset.view];
  }
  backlog.line();
  if (tab === "waiting") return; // the list shows deliveries without a chat, see feed.js
  document.title = (queue.counts.needs ? "(" + queue.counts.needs + ") " : "") + "Operations desk";
  const rows = queue.items.slice(0, LIMIT);
  // The open case stays open, whatever the list does, until the operator moves on.
  const gone = !rows.some((r) => r.conversation_id === cid);
  if (!busy && !out.sending && (!cid || (follows && gone)) && (wide.matches || !cid)) {
    const id = rows[0]?.conversation_id || "";
    if (id !== cid || !current) open_(id, { stay: true });
  }
  patch(
    $("items"),
    rows.map((r) => {
      const unread = r.last?.unread && !(r.conversation_id === cid && reading());
      return [
        r.conversation_id,
        '<button class="ticket" type="button" data-cid="' + esc(r.conversation_id) + '" aria-current="' + (cid === r.conversation_id) + '">' +
          "<b>" + esc(r.shipment.awb) +
          (r.shipment.attempt_no > 1 ? ' <span class="attempt">· Attempt ' + esc(r.shipment.attempt_no) + '</span>' : "") + "</b><time>" + (r.view === "needs" ? waited(r.updated_at) : ago(r.updated_at)) + "</time>" +
          "<span>" + (tab === "all" && r.view === "needs" ? tag("needs") + " " : "") + esc(standing(r)[0]) + "</span>" +
          '<small class="' + (unread ? "unread" : "") + '">' + (unread ? '<i class="hide">New: </i>' : "") +
          esc(r.last ? speakers[r.last.actor] + ": " + r.last.text : reasons[r.shipment.reason_code] || "") + "</small></button>",
      ];
    }),
    { moves: true },
  );
  $("none").hidden = rows.length > 0;
  $("none").textContent = filtered()
    ? "No shipments match this search."
    : { needs: "No cases need your team right now.", active: "Relay has no open chats right now.", done: "No finished cases yet." }[tab] ||
      (pass
        ? "No chats in this account yet. Import its failed deliveries, or start a chat through the evaluation API."
        : "No failed deliveries yet. They appear here as soon as the TMS reports one.");
  $("pager").hidden = !offset && queue.items.length <= LIMIT;
  $("page").textContent = "Page " + (offset / LIMIT + 1);
  $("prev").disabled = !offset;
  $("next").disabled = queue.items.length <= LIMIT;
}
setInterval(() => {
  if (document.hidden || !queue || $("main").hidden) return;
  renderQueue(); // "waiting 4 min" becomes 5
  if (current) renderWhy();
}, 30000);
const refresh = () => (tab === "waiting" ? backlog.list() : live.look());
const showTab = (view) => {
  const back = tab === "waiting";
  tab = view;
  offset = 0;
  if (back) renderQueue();
  follows = true;
  refresh();
};
$("views").onclick = (e) => {
  const view = e.target.closest("[data-view]")?.dataset.view;
  if (view) showTab(view);
};
let typedAt = 0;
$("filters").oninput = () => {
  offset = 0;
  follows = true;
  clearTimeout(typedAt);
  typedAt = setTimeout(refresh, 220);
};
$("prev").onclick = $("next").onclick = (e) => {
  offset += e.currentTarget.id === "next" ? LIMIT : -LIMIT;
  follows = true;
  $("items").scrollTop = 0;
  refresh();
};
$("items").onclick = (e) => {
  const chosen = e.target.closest("[data-contact]");
  if (chosen) return backlog.contact([chosen.dataset.contact], chosen);
  const row = e.target.closest("[data-cid]");
  if (row) open_(row.dataset.cid);
};
$("items").onkeydown = (e) => {
  const step = { ArrowDown: "nextElementSibling", ArrowUp: "previousElementSibling" }[e.key];
  const next = step && e.target.closest(".ticket")?.[step];
  if (next) {
    e.preventDefault();
    next.focus();
  }
};

/* ---- The numbers ---- */
function costRow(n) {
  const e = n.cost_estimate, name = "Cost per rescued shipment", many = (x, one) => x + " " + one + (x === 1 ? "" : "s");
  if (n.cost_per_rescue_inr != null) return [name, "₹" + n.cost_per_rescue_inr, "Your actual spend, divided by deliveries the TMS confirmed. Target up to ₹10."];
  const used = many(e.messages, "message") + " at ₹" + e.prices_inr.message + ", " + many(e.handovers, "case") + " with your team at ₹" + e.prices_inr.handover + (e.model_tokens ? ", " + many(e.model_tokens, "model token") : "") + (e.speech_inr ? ", ₹" + e.speech_inr + " of speech in calls" : "") + ".";
  if (e.per_rescue_inr == null) return [name, "No data yet", "Shown after the first booked delivery. Target up to ₹10."];
  return [name, "About ₹" + e.per_rescue_inr, "Estimate: " + used + " An open booking counts as 70% delivered. Target up to ₹10."];
}
function renderNumbers(n) {
  const minutes = n.median_seconds == null ? "–" : n.median_seconds < 60 ? n.median_seconds + " s" : Math.round(n.median_seconds / 60) + " min";
  const coverage = n.outreach || {};
  const counts = [
    ["Contacted", n.contacted, (coverage.awaiting || 0).toLocaleString("en-IN") + " awaiting contact"],
    ["Replied", n.replied, (coverage.reminders_due || 0) + (coverage.reminders_due === 1 ? " reminder due" : " reminders due"), coverage.reminders_due],
    ["Resolved", n.resolved, n.verified_reattempts + " rebooked"],
    ["Rescued", n.rescued_pct == null ? "–" : n.rescued_pct + "%",
      n.final_shipments ? n.delivered + " of " + n.final_shipments + " final" : "No final results"],
    ["Median time", minutes, "To first resolution"],
    ["With your team", n.escalated, n.escalated ? "Needs attention" : "Queue clear", n.escalated],
  ];
  draw($("stats"), counts.map(([label, value, note, warn]) =>
    "<div" + (warn ? ' class="warn"' : "") + "><dt>" + label + "</dt><dd>" + esc(value) +
    "<small>" + esc(note) + "</small></dd></div>"
  ).join(""));
  const waiting = n.reattempts_pending_outcome;
  const missed = (coverage.late || 0) + (coverage.overdue || 0);
  $("pilotSummary").textContent = "Pilot targets" + (missed ? " · " + missed + " missed 30 min" : "") +
    (waiting ? " · " + waiting + " awaiting delivery outcome" : "");
  $("pilotSummary").classList.toggle("warn", !!missed);
  const rate = (value, numerator, denominator) =>
    value == null ? "No data yet" : value + "% (" + numerator + "/" + denominator + ")";
  const pilot = [
    ["Failed deliveries", n.failed_deliveries, n.not_contacted + " waiting for a first message."],
    ["First message within 30 min", rate(coverage.on_time_pct, coverage.on_time, coverage.measured),
      "From the courier’s attempt. " + (coverage.late || 0) + " reached late, " + (coverage.overdue || 0) + " still overdue. Target 100%."],
    ["Bookings", n.verified_reattempts, "Confirmed by the TMS. " + n.writes.bookings_open + " still being confirmed."],
    ["Deliveries confirmed", n.reattempts_delivered, "Of these bookings, delivered according to the TMS. Relay asks by itself once the booked time is over."],
    ["Return rate", rate(n.rto_pct, n.returns, n.final_shipments), "Returns among checked final shipments. Target below 24%."],
    ["Re-attempt success", rate(n.verified_reattempts > n.reattempts_pending_outcome ? n.reattempt_success_pct : null, n.reattempts_delivered, n.verified_reattempts),
      "Delivered out of verified bookings. " + n.reattempts_pending_outcome + " awaiting outcome. Target above 70%."],
    costRow(n),
  ];
  draw($("pilotRates"), pilot.map(([name, result, hint]) =>
    "<div><dt>" + esc(name) + "</dt><dd>" + esc(result) + "<small>" + esc(hint) + "</small></dd></div>"
  ).join(""));
  $("guide").hidden = !practice || !!pass;
  $("account").hidden = !pass;
  $("source").textContent =
    (n.test_tms ? "TMS sandbox, and Relay's own test TMS for new shipments (numbers with RLT) and changes that the sandbox did not take" : { simulator: "Local simulator", sandbox: "TMS sandbox" }[n.tms_mode] || "Connected TMS") +
    ", times in IST" +
    (n.cost_per_rescue_inr == null ? "" : ", ₹" + n.cost_per_rescue_inr + " per rescued shipment");
  $("demo").hidden = !n.demo;
  backlog.heard(n.feed);
  renderSafety(n);
}
const overdue = (n) => n.overdue.changes + n.overdue.reminders;
function renderSafety(stats) {
  const w = stats.writes, s = stats.safety;
  $("safety").hidden = !w || !s;
  if (!w || !s) return;
  const item = (n, label, title, warn) =>
    '<div title="' + esc(title) + '"' + (warn && n ? ' class="warn"' : "") + "><dt>" + esc(label) + "</dt><dd>" + n + "</dd></div>";
  $("safetySummary").textContent = w.needs_person
    ? w.needs_person + (w.needs_person === 1 ? " write needs" : " writes need") + " a person"
    : w.verified + (w.verified === 1 ? " update" : " updates") + " confirmed by the TMS";
  draw($("safetyList"), [
    item(w.verified, "Updates confirmed by the TMS", "Re-attempts, address, payment and return updates confirmed by the TMS"),
    item(w.confirming, "Being confirmed", "Sent or queued; Relay is still confirming the result"),
    item(w.needs_person, "Need your team", "The result is still unknown after retries, or the shipment changed. A person must check it.", true),
    item(overdue(stats), "Overdue", "Changes and reminders that should have gone out more than ten minutes ago", true),
    item(w.failed, "Rejected by the TMS", "The TMS rejected the change. The customer was told and the case came to the desk.", true),
    item(w.retries, "Safe retries", "Extra attempts sent with the same idempotency key, so nothing is applied twice"),
    item(s.lost_responses_recovered, "Lost replies recovered", "The TMS applied a write but the reply was lost; Relay found it in the timeline instead of sending it again"),
    item(s.duplicates_blocked, "Duplicate updates blocked", "Repeated confirmations or a change already in place: no second write"),
    item(s.stale_writes_blocked, "Stopped because the shipment changed", "The shipment changed elsewhere (delivered, returned, opted out) before the write"),
    item(s.messages_held, "Messages held after STOP or takeover", "Automated messages not sent because the customer opted out or a person took over"),
    item(s.reminders_deferred, "Reminders held for quiet hours", "Reminders moved out of the brand's night-time quiet hours"),
    item(s.payment_data_masked, "Payment details masked", "Card numbers, CVV, OTP or PINs typed by customers, removed before storage"),
    item(stats.disputed, "Customers who say nobody came", "The courier noted an attempt, the customer says nobody came or called. Ask Relay lists these shipments."),
    item(stats.calls.answered + " of " + stats.calls.made, "Calls answered", "AI calls in the app: in place of the reminder, when a customer asked, or when an operator started one"),
    item(stats.calls.by_operators, "Manual calls", "Calls your team made after the AI call, answered by the customer"),
    item(s.resends_ignored, "Repeated messages ignored", "A customer message sent again after a lost reply was recognised and not processed twice"),
  ].join(""));
}
for (const panel of [$("safety"), $("pilot")]) {
  document.addEventListener("click", (e) => {
    if (!panel.contains(e.target) && (panel === $("safety") || wide.matches)) panel.open = false;
  });
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || !panel.open) return;
    panel.open = false;
    panel.querySelector("summary").focus();
  });
}

/* ---- The open case ---- */
function open_(id, { stay } = {}) {
  if (cid) drafts.set(cid, $("input").value);
  const changed = id !== cid;
  if (changed && cid) request(caseUrl(cid, "presence"), { body: { left: true } }).catch(() => {});
  cid = id;
  if (changed) window.dispatchEvent(new Event("relay-case-change"));
  if (!stay) look(id ? "reading" : "");
  if (changed || !id) {
    current = null;
    clearTimeout(quiet);
    closeChange();
    caseError();
    $("stream").rows = undefined;
    $("stream").textContent = "";
    $("typing").hidden = true;
    end.go();
    draw($("events"), "");
    $("input").value = drafts.get(id) || "";
    unprepare();
    fit();
    $("case").hidden = $("controls").hidden = $("foot").hidden = true;
    draw($("customer"), "");
    $("title").textContent = id ? "Loading…" : "Select a shipment";
    if (id && seen.has(id)) showCase(seen.get(id));
  }
  if (queue) for (const row of $("items").querySelectorAll(".ticket")) row.setAttribute("aria-current", row.dataset.cid === id);
  if (live.running) live.look();
}
function showCase(d) {
  if (d.conversation_id !== cid) return;
  // Both a button's answer and the live line bring the case: keep the newer one.
  if (current && (d.timeline.length < current.timeline.length || lastId(d) < lastId(current))) return;
  const before = current;
  current = d;
  seen.delete(cid); // the oldest goes first, below
  seen.set(cid, d);
  if (seen.size > 40) seen.delete(seen.keys().next().value);
  out.stored(new Set(d.messages.map((m) => m.ref)));
  // A ready reply that was not sent yet follows the customer into another language.
  const ready = before && Object.keys(before.desk.replies).find((k) => before.desk.replies[k] === $("input").value);
  if (ready) $("input").value = d.desk.replies[ready];
  if (before && before.language !== d.language && prepared) unprepare(); // it was for the old language
  $("title").textContent = d.shipment.awb;
  $("case").hidden = $("controls").hidden = $("foot").hidden = false;
  renderCustomer();
  renderWhy();
  renderThread();
  renderRecord();
  translate();
  if (before && lastId(d) > lastId(before) && d.messages.at(-1).actor === "customer" && (d.human_takeover || document.hidden)) chime();
}
let quiet = 0;
function renderCustomer() {
  clearTimeout(quiet);
  const { customer: c, shipment: s } = current;
  const facts = [s.item, s.brand, s.payment_mode === "COD" && s.cod_amount ? "₹" + s.cod_amount.toLocaleString("en-IN") + " cash" : "", s.test_tms && "Relay's own test TMS"].filter(Boolean).join(", ");
  const where = c.typing ? "writing…" : c.online ? "in the chat now" : c.last ? "last here " + (dateOf(c.last) === dateOf(Date.now()) ? "" : dayName(dateOf(c.last)) + " ") + clock(c.last) : "";
  draw(
    $("customer"),
    esc(facts) + (where ? '<span class="' + (c.online ? "online" : "") + '">Customer ' + where + "</span>" : ""),
  );
  const was = $("typing").hidden;
  $("typing").hidden = !c.typing;
  if (c.typing) {
    quiet = setTimeout(() => ((c.typing = null), renderCustomer()), 6500);
    if (was) enter($("typing"));
    if (end.there) end.go();
  }
}
function renderWhy() {
  const d = current, view = d.desk.view, [what, todo] = standing(d);
  const next = view === "needs" && !d.call && d.brief.call ? inShort(d.brief) : todo;
  const taken = d.human_takeover && d.timeline.filter((e) => e.kind === "conversation.takeover").at(-1)?.detail.agent;
  const who = taken && taken !== "desk" ? taken + " has this chat" : "";
  $("case").dataset.view = view;
  $("why").hidden = myCall?.id === cid; // the call's own line says it, and the chat keeps the space
  draw(
    $("why"),
    "<strong>" + esc(d.state === "escalated" || !who ? what : who) + "</strong>" +
      (view === "needs" ? ' <span class="wait">' + waited(d.updated_at) + "</span>" : "") + (next ? "<p>" + esc(next) + "</p>" : ""),
  );
  // Relay calls. The server offers a manual call only where that settled nothing, or cannot.
  const person = d.can_phone && canPhone() && !myCall;
  const mine = person && !d.desk.recheck && (!d.can_call || (d.state === "escalated" && ["requested_agent", "complaint"].includes(d.escalation_reason)));
  const first = d.can_call || mine ? "" : d.desk.actions.includes(suggested[d.shipment.reason_code]) ? suggested[d.shipment.reason_code] : "reattempt";
  const order = [...d.desk.actions].sort((a, b) => (b === first) - (a === first));
  const button = (kind, label, strong) =>
    '<button class="button' + (strong ? " primary" : "") + '" type="button" data-do="' + kind + '">' + label + "</button>";
  const ways = [
    practice && d.call && button("side", icon("i-chat") + "Switch to the customer", true),
    d.desk.recheck && button("recheck", "Check the TMS again", true),
    mine && button("phone", icon("i-call") + "Call manually", view !== "done"),
    d.can_call && button("call", icon("i-call") + "Start AI call", view !== "done" && !mine),
    person && !mine && button("phone", icon("i-call") + "Call manually"),
    ...order.map((kind) => button(kind, solutions[kind][0], view === "needs" && kind === first)),
    d.desk.courier && button("courier", d.courier && !d.courier.example ? "Change delivery person" : "Assign delivery person"),
    button("check", "Check in TMS"),
  ].filter(Boolean);
  // One row, so that the chat keeps its space: the likely ways first, the rest behind More.
  const fill = () => {
    draw(
      $("solve"),
      ways.slice(0, row.shown).join("") +
        (view !== "done" ? button("done", "Mark as done") : "") +
        (row.shown < ways.length ? '<button class="button" type="button" id="more" popovertarget="menu">More' + icon("i-more") + "</button>" : ""),
    );
    draw($("menu"), ways.slice(row.shown).join(""));
  };
  if (changing && changing !== "done" && !(changing === "courier" ? d.desk.courier : d.desk.actions.includes(changing))) closeChange();
  $("solve").hidden = !!changing;
  const fits = [$("case").clientWidth, !!changing, view, ...ways].join();
  if (row.fits === fits) fill();
  else {
    row = { fits, shown: !menus || ways.length <= SHOWN + 1 ? ways.length : SHOWN };
    fill();
    const { children } = $("solve");
    while (menus && row.shown > 1 && children[children.length - 1].offsetTop > children[0].offsetTop + 9) row.shown--, fill();
  }
  if (!$("solve").childElementCount) $("solve").hidden = true;
  const silent = d.human_takeover || d.state === "escalated";
  $("take").hidden = d.opted_out || view === "done" || d.desk.recheck;
  $("take").textContent = silent ? "Hand back to Relay" : "Take over";
  $("take").dataset.path = silent ? "release" : "takeover";
  $("view").hidden = d.opted_out;
  $("composer").hidden = d.opted_out;
  $("replies").hidden = d.opted_out || !!prepared;
  if (d.opted_out || (prepared && !d.translates)) unprepare();
  $("input").placeholder = d.translates ? "Write in English, the customer reads " + theirs() : "Write to the customer";
  label();
  draw(
    $("replies"),
    "<small>Ready in " + esc(langs[d.language] || d.language) + ":</small>" +
      Object.entries({ day: "Ask for a day and time", address: "Ask for the address", return: "Deliver again or return?", payment: "Offer online payment" })
        .map(([k, label]) => '<button class="chip" type="button" data-text="' + esc(d.desk.replies[k]) + '">' + label + "</button>")
        .join(""),
  );
}
function hintNow() {
  $("hint").textContent = current.opted_out
    ? "This customer opted out, so nobody can write to them here."
    : current.human_takeover
      ? "Relay is silent while you have this chat."
      : current.desk.view === "active"
        ? "Sending a message takes this chat over from Relay."
        : "";
}
/* The same in English, for an operator who does not read the customer's language.
   Relay's own words come with it. What the customer wrote is asked for once, while the case is open. */
const englishOf = new Map(); // message: what it says
const askedFor = new Set(); // the last message for which it was asked
const foreign = (m) => m.actor === "customer" && !["en", "hinglish"].includes(m.language || current.language);
function inEnglish(m) {
  if (m.english) englishOf.set(m.id, m.english);
  const says = englishOf.get(m.id);
  if (says) return '<span class="english" lang="en"><span class="hide">In English: </span>' + esc(says) + "</span>";
  return m.english === "" && foreign(m) && !m.text.startsWith("📍") ? '<span class="english" lang="en">Not translated, because it may hold personal details.</span>' : "";
}
async function translate() {
  const id = cid, open = current?.messages.filter((m) => foreign(m) && m.english === null && !englishOf.has(m.id));
  if (!open?.length || !reading() || askedFor.has(open.at(-1).id)) return;
  askedFor.add(open.at(-1).id);
  try {
    const { case: d } = await request(caseUrl(id, "english"), { body: {}, timeout: 20000 });
    showCase(d);
  } catch {
    // the chat stands as it was written
  }
}
function renderThread() {
  if (!current) return;
  const written = out.of(cid).map((m) => ({ ...m, actor: "agent" }));
  const said = (c) => {
    const what = c.by === "person" ? "Call by your team" : "Voice call";
    return { missed: what + " not answered", declined: what + " declined", ended: what + ", " + lasted(c.seconds || 0) }[c.status];
  };
  const rows = lines([...withCalls(current.messages, current.calls, said), ...written], {
    mine: (m) => m.actor !== "customer",
    read: current.customer.seen,
    name: (m) => ({ bot: "Relay", agent: "Team" })[m.actor],
    lang: byCode[current.language]?.locale || "en-IN",
    below: inEnglish,
  });
  end.after(patch($("stream"), rows), "agent");
}
function renderRecord() {
  const d = current;
  const asked = d.timeline.filter((e) => e.kind === "action.requested");
  const source = new Map(asked.map((e) => [e.action_id, e.actor === "agent" ? "Made by an operator. " : e.detail.via === "app" ? "Chosen by the customer on the order page. " : ""]));
  const notes = d.timeline.filter((e) => e.kind === "customer.note").map((e) => d.messages.find((m) => m.id === e.detail.message)?.text);
  const said = {"attempt.disputed": "Nobody came or called", "address.stands": "The address is right"};
  const facts = {
    "Customer's note": [...new Set(notes)].filter(Boolean).join("\n"),
    "Delivery issue": reasons[d.shipment.reason_code] || human(d.shipment.reason_code.toLowerCase()),
    "Courier's note": d.shipment.courier_remark,
    "Customer says": Object.keys(said).filter((kind) => d.timeline.some((e) => e.kind === kind)).map((kind) => said[kind]).join(". "),
    "Delivery person": d.courier && [d.courier.name + (d.courier.example ? " (sample name)" : ""), d.courier.phone && phone(d.courier.phone)].filter(Boolean).join(", "),
    Attempt: d.shipment.attempt_no,
    Payment: d.shipment.payment_mode === "COD" ? "Cash on delivery" + (d.shipment.cod_amount ? ", ₹" + d.shipment.cod_amount.toLocaleString("en-IN") : "") : d.shipment.payment_mode && human(d.shipment.payment_mode.toLowerCase()),
    Brand: d.shipment.brand,
    Language: langs[d.language] || d.language,
    "TMS status": d.shipment.tms_status && !["open", "closed"].includes(d.shipment.tms_status)
      ? inTms(d.shipment.tms_status) : checks.get(cid),
  };
  draw(
    $("events"),
    '<ul class="goods">' + d.items.map((x) => "<li>" + picture(x) + "<span><strong>" + esc(x.name) + "</strong><small>Quantity " + x.qty + (x.sku ? ", " + (/^sku/i.test(x.sku) ? "" : "SKU ") + esc(x.sku) : "") + (x.sample ? "<br>Sample photo" : "") + "</small></span></li>").join("") + "</ul>" +
      '<dl class="facts">' +
      Object.entries(facts).filter(([, v]) => v != null && v !== "" && v !== false).map(([k, v]) => "<dt>" + k + "</dt><dd>" + esc(v) + "</dd>").join("") +
      "</dl>" +
      d.actions
        .map(
          (a) =>
            '<div class="write"><b>' + esc(kinds[a.kind] || human(a.kind)) + "</b> " + tag(a.escalated && !a.settled_at ? "uncertain" : a.status) +
            (a.payload.date ? "<br>" + esc(longDay(a.payload.date) + ", " + slots[a.payload.slot]) : "") +
            "<small>" + (source.get(a.id) || "") +
            (a.attempts === 1 ? "Sent once." : a.attempts ? "Sent " + a.attempts + " times with one reference." : "Not sent yet.") +
            esc(trouble(a)) + " Reference " + esc(a.idempotency_key.slice(0, 8)) + ".</small>" +
            (a.kind === "reattempt" && a.attempts ? '<button class="quiet" type="button" data-proof="' + a.id + '">How it was booked</button>' : "") + "</div>",
        )
        .join("") +
      "<ol>" + d.timeline.slice().reverse().map(moment).join("") + "</ol>" +
      d.other_attempts
        .slice()
        .reverse()
        .map(
          (x) =>
            "<details><summary>" + esc(["Attempt " + (x.attempt_no ?? ""), x.attempted_at && dayName(dateOf(x.attempted_at))].filter(Boolean).join(", ")) + "<small>" +
            esc([reasons[x.reason_code] || human(x.reason_code.toLowerCase()), ...x.actions.map((a) => (kinds[a.kind] || human(a.kind)) + (a.payload.date ? " for " + longDay(a.payload.date) + ", " + slots[a.payload.slot] : "") + ", " + (names[a.status] || a.status).toLowerCase())].join(". ")) +
            "</small></summary><ol>" + x.timeline.slice().reverse().map(moment).join("") + "</ol></details>",
        )
        .join(""),
  );
}
/* One event of the record, in words. */
function moment(e) {
  const by = e.detail.via === "app" ? "The customer chose it on the order page"
    : (e.detail.agent && e.detail.agent !== "desk" ? "By " + e.detail.agent : "") + (e.detail.exception ? ". Switched off by the brand: " + (exceptions[e.detail.exception] || "").toLowerCase() : "");
  const heard = e.detail.problem ? "No answer (" + e.detail.problem + "). Relay used its built-in rules." : e.detail.understood || "Not sure of the meaning";
  const call = [e.kind === "call.answered" && { customer: "The customer called", relay: "Relay called", desk: "Relay called for an operator", asked: "Relay called, as the customer asked", person: e.detail.agent && e.detail.agent !== "desk" ? "By " + e.detail.agent : "" }[e.detail.by], endings[e.detail.reason], e.detail.seconds != null && lasted(e.detail.seconds)].filter(Boolean).join(", ");
  const note = e.kind === "conversation.escalated" ? why(e.detail.reason)[0] : e.kind === "model.read" ? heard : e.kind.startsWith("call.") && call ? call : by;
  return '<li><time title="' + dayName(dateOf(e.at)) + '">' + clock(e.at) + "</time><span>" + esc((e.detail.by === "person" && operatorCalls[e.kind]) || events[e.kind] || human(e.kind)) + (note ? "<small>" + esc(note) + "</small>" : "") + "</span></li>";
}
function trouble(a) {
  const stale = /^shipment changed: (?:status_)?(.+)$/.exec(a.last_error || "");
  if (stale) return " The TMS says: " + inTms(stale[1]) + ".";
  return a.status === "failed" && a.last_http_status ? " The TMS answered " + a.last_http_status + "." : "";
}
/* On a phone there is one thing at a time: the cases, a case, or its record.
   The phone's own Back button goes the same way. */
function look(view, back) {
  const now = $("main").className;
  if (now === view) return;
  $("main").className = view;
  if (wide.matches) return;
  if (!back && view) history[now && view === "reading" ? "replaceState" : "pushState"]({ view }, "");
  else if (!back && history.state?.view) history.back();
  if (view === "reading") end.go();
  else scrollTo(0, 0);
  if (view !== "record" && live.running) live.look();
}
addEventListener("popstate", (e) => look(cid ? e.state?.view || "" : "", true));
$("back").onclick = () => look("");
$("record").onclick = () => look("record");
$("recordBack").onclick = () => history.back();
wide.addEventListener("change", () => live.running && live.look());

/* ---- Solving it ---- */
const solutions = {
  reattempt: ["Reschedule", "Reschedule delivery"],
  address: ["Change address", "Save address"],
  prepaid: ["Switch to prepaid", "Send payment link"],
  rto: ["Return to seller", "Return to seller"],
  courier: ["Assign delivery person", "Save"],
};
const suggested = { ADDRESS_ISSUE: "address", COD_NOT_READY: "prepaid" };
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
const choice = (name, value, label) =>
  '<label class="pick"><input type="radio" name="' + name + '" value="' + value + '" required><span>' + esc(label) + "</span></label>";
/* An address is checked while it is typed: a field nobody could deliver to says
   why, and the TMS is asked about each PIN code once. */
const servedPins = [["560034", "Bengaluru"], ["110017", "Delhi"], ["411014", "Pune"]];
const pins = new Map(); // PIN code: does the courier serve it
const letters = (text) => (text.match(/[\p{L}\p{M}]/gu) || []).length;
const isName = (text) => letters(text) >= (/^[ -~]*$/.test(text) ? 3 : 2);
const usable = {
  line1: (text) => /\p{N}/u.test(text) || letters(text) >= 5 || "Write the house number and the street.",
  landmark: (text) => isName(text) || "Write a landmark near the house.",
  city: (text) => isName(text) || "Write the name of the city.",
  pincode: (text) => pins.get(text) !== false || "The courier does not deliver to this PIN code.",
};
function checkField(field) {
  const text = field.value.trim(), fine = !text || usable[field.id]?.(text);
  field.setCustomValidity(typeof fine === "string" ? fine : "");
}
async function checkPin() {
  const pin = $("pincode").value.trim();
  const says = (text = "", kind = "") => {
    $("pinSays").textContent = text;
    $("pinSays").className = kind;
  };
  if (!/^[1-9]\d{5}$/.test(pin)) return says();
  if (!pins.has(pin)) {
    says("Checking PIN code " + pin + "…");
    let problem;
    try {
      pins.set(pin, (await request(caseUrl(cid, "pincode"), { body: { pincode: pin } })).delivers);
    } catch (e) {
      problem = e.message; // it is checked again when the address is saved
    }
    if (changing !== "address" || $("pincode").value.trim() !== pin) return;
    if (problem) return says(problem);
  }
  checkField($("pincode"));
  if (pins.get(pin)) says("The courier delivers to " + pin + ".", "good");
  else says("The courier does not deliver to " + pin + ". Ask the customer for another address.", "bad");
}
$("changeFields").addEventListener("input", ({ target }) => {
  if (changing !== "address") return;
  checkField(target);
  if (target.id === "pincode") checkPin();
});
$("changeFields").addEventListener("click", (e) => {
  if (e.target.closest("#fromSpot")) return fromSpot($("fromSpot"));
  const { pin, city } = e.target.closest("[data-pin]")?.dataset || {};
  if (!pin) return;
  $("pincode").value = pin;
  $("city").value = city;
  [$("city"), $("pincode")].forEach(checkField);
  checkPin();
});
/* The position the customer shared last, as [latitude, longitude]. */
const spotOf = (d) => d.messages.filter((m) => m.actor === "customer").map((m) => /^📍 (-?[\d.]+), (-?[\d.]+)$/.exec(m.text)).findLast(Boolean)?.slice(1).map(Number);
async function fromSpot(button) {
  const id = cid, [lat, lon] = spotOf(current);
  button.disabled = true;
  $("pinSays").textContent = "Looking up the address…";
  try {
    const { address, map } = await request(caseUrl(id, "where"), { body: { lat, lon }, timeout: 20000 });
    if (cid !== id || changing !== "address") return;
    if (!address) return ($("pinSays").textContent = "The map has no address there. Ask the customer.");
    for (const [name, value] of Object.entries(address)) if (value) $(name).value = value;
    nameMap(document.querySelector("#changeFields [data-map]"), map);
    place = "📍 " + lat + ", " + lon;
    await checkPin();
    $("line1").focus();
    $("line1").setSelectionRange(0, 0);
    $("changeNote").textContent = "Ask for the house or flat number. The exact place goes to the courier too.";
  } catch (e) {
    if (cid === id && changing === "address") $("pinSays").textContent = e.message;
  } finally {
    button.disabled = false;
  }
}
let place = ""; // goes with the address that was filled in from it
function openChange(kind) {
  place = "";
  const d = current;
  changing = kind;
  caseError();
  const field = (id, label, extra) => "<label>" + label + '<input id="' + id + '" autocomplete="off" ' + extra + "></label>";
  const named = d.courier?.example ? null : d.courier;
  $("changeFields").innerHTML = {
    reattempt:
      "<fieldset><legend>Day</legend>" + d.desk.dates.map((x) => choice("day", x.date, longDay(x.date))).join("") + "</fieldset>" +
      "<fieldset><legend>Time</legend>" + Object.keys(slots).map((x) => choice("slot", x, human(x))).join("") + "</fieldset>",
    address:
      '<div class="address">' + field("line1", "House and street", 'required maxlength="200"') + field("landmark", "Landmark", 'required maxlength="120"') +
      field("city", "City", 'required maxlength="80"') + field("pincode", "PIN code", 'required inputmode="numeric" pattern="[1-9][0-9]{5}" maxlength="6" title="Six digits"') + "</div>" +
      '<p id="pinSays" role="status"></p>' +
      (spotOf(d) ? '<div class="tools"><button class="chip" type="button" id="fromSpot">' + icon("i-pin") + 'Fill in from the customer\'s location</button><small><a data-map href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">© OpenStreetMap contributors</a></small></div>' : "") +
      (practice ? '<div class="tools" id="served"><small>Served in the TMS sandbox:</small>' + servedPins.map(([pin, city]) => '<button class="chip" type="button" data-pin="' + pin + '" data-city="' + city + '">' + pin + " " + city + "</button>").join("") + "</div>" : ""),
    prepaid: "<p>The TMS sends the customer a payment link.</p>",
    rto: "<p>The parcel goes back to the seller. Relay cannot undo this.</p>",
    courier:
      '<div class="address">' + field("courierName", "Name", 'maxlength="60" value="' + esc(named?.name || "") + '"') +
      field("courierPhone", "Mobile number", 'type="tel" maxlength="20" value="' + esc(named?.phone ? phone(named.phone) : "") + '"') + "</div>" +
      "<p>The customer sees the name at the top of their chat, with a button to call the number." + (named ? " Clear both fields to take the person off." : "") + "</p>",
    done: d.desk.recheck
      ? '<p id="unconfirmedChange">The TMS has not confirmed the last change. Look it up there before you finish.</p>'
      : "<p>Close this case and stop reminders? This leaves the shipment unchanged. A new customer request can reopen it.</p>",
  }[kind];
  if (d.switched_off.includes(kind))
    $("changeFields").insertAdjacentHTML("beforeend",
      '<div class="address" id="exception"><p>' + esc(d.shipment.brand) + " has switched this change off. Your name and the reason stay in the record.</p>" +
        field("exceptionBy", "Your name", 'required maxlength="40" value="' + esc(operator() === "desk" ? "" : operator()) + '"') +
        '<label>Why it is needed<select id="exceptionWhy" required><option value="">Choose a reason</option>' +
        Object.entries(exceptions).map(([value, label]) => '<option value="' + value + '">' + label + "</option>").join("") + "</select></label></div>");
  $("agreed").checked = false;
  $("agreed").required = kind !== "courier";
  $("agreement").hidden = kind === "courier";
  $("agreedText").textContent = kind === "done" ? (d.desk.recheck ? "I checked this change in the TMS" : "No further follow-up is needed") : "The customer agreed to this change";
  $("apply").textContent = kind === "done" ? "Mark as done" : solutions[kind][1];
  $("changeNote").textContent = kind === "done" || kind === "courier" ? "" : "Relay tells the customer in " + (langs[d.language] || d.language) + " once the TMS accepts it.";
  $("solve").hidden = true;
  $("change").hidden = false;
  enter($("change"), { transform: "translateY(-6px)" });
  $("changeFields").querySelector("input")?.focus();
}
/* A slot that has started, or that the chosen day does not have, cannot be picked. */
$("change").onchange = () => {
  const chosen = $("change").elements.day?.value;
  if (!chosen) return;
  const slotsOpen = current.desk.dates.find((x) => x.date === chosen)?.slots || [];
  for (const input of $("change").querySelectorAll('[name="slot"]')) {
    input.disabled = !slotsOpen.includes(input.value);
    if (input.disabled) input.checked = false;
  }
};
$("cancelChange").onclick = closeChange;
$("change").onsubmit = (e) => {
  e.preventDefault();
  const form = $("change").elements, kind = changing;
  if (kind === "done") return act($("apply"), "done", { checked: !!$("unconfirmedChange") }, () => "Marked as done.");
  if (kind === "courier") {
    const name = $("courierName").value.trim();
    return act($("apply"), "courier", { name, phone: $("courierPhone").value.trim() }, ({ told }) => (told ? "Saved. Relay told the customer." : name ? "Saved. The customer sees it in their chat." : "The delivery person was taken off."), true);
  }
  const body = { action: kind, customer_agreed: $("agreed").checked };
  if (kind === "reattempt") Object.assign(body, { date: form.day.value, slot: form.slot.value });
  if (kind === "address") body.address = Object.fromEntries(["line1", "landmark", "city", "pincode"].map((k) => [k, $(k).value.trim()]).concat([["place", place]]));
  if ($("exception")) Object.assign(body, { agent: $("exceptionBy").value.trim() || "desk", exception: $("exceptionWhy").value });
  const said = { ...finished, reattempt: body.date && "Delivery rescheduled for " + longDay(body.date) + ", " + body.slot }[kind];
  act($("apply"), "resolve", body, ({ status }) => outcome(status, said));
};
/* Only the TMS's own answer counts as done. */
const outcome = (status, said) =>
  status === "failed"
    ? null
    : ["verified", "acknowledged"].includes(status)
      ? said + ". The customer has been told."
      : "Sent. Relay is still confirming it with the TMS.";
$("solve").onclick = $("menu").onclick = (e) => {
  const button = e.target.closest("[data-do]"), kind = button?.dataset.do;
  if (!kind) return;
  if (menus) $("menu").hidePopover();
  if (kind === "check") checkInTms(button);
  else if (kind === "side") toCustomer(cid, current.shipment.awb);
  else if (kind === "recheck") act(button, "recheck", {}, ({ status }) => (status === "uncertain" ? null : outcome(status, "The TMS confirmed the change")));
  else if (kind === "call") callCustomer((says) => act(button, "call", {}, () => says("Relay is calling"), true));
  else if (kind === "phone") callCustomer((says) => callMyself(button, says));
  else openChange(kind);
};
async function act(button, path, body, says, stay) {
  if (busy) return;
  const id = cid, awb = current.shipment.awb;
  busy = true;
  button.disabled = true;
  button.classList.add("working");
  caseError();
  const label = $("apply").textContent;
  const slow = button === $("apply") && setTimeout(() => (button.textContent = body.address ? "Saving in the TMS…" : "Saving…"), 300);
  let text;
  try {
    const answer = await request(caseUrl(id, path), { body: { agent: operator(), ...body }, timeout: 45000 });
    if (answer.case) showCase(answer.case);
    text = says(answer);
    if (!text && cid === id) caseError("Nothing was changed. The TMS did not accept it.");
  } catch (e) {
    if (e.status === 401) signIn();
    else if (cid === id) caseError(e.message);
    else toast(e.message, { strong: awb });
  } finally {
    busy = false;
    button.disabled = false;
    button.classList.remove("working");
    if (slow) clearTimeout(slow), (button.textContent = label);
  }
  if (!text) return false;
  closeChange();
  if (stay) return toast(text, { strong: awb }), true;
  drafts.delete(id); // what they meant to write is settled
  if (cid === id) $("input").value = "";
  // On to the next person waiting; with nobody waiting, stay with the result.
  if (tab === "needs" && cid === id && queue.items.some((r) => r.conversation_id !== id)) open_("", { stay: wide.matches });
  toast(text, { strong: awb, action: cid === id ? "" : "Open case", press: () => (showTab("all"), open_(id)) });
  return true;
}
$("take").onclick = () => {
  const { path } = $("take").dataset;
  if (path === "takeover") return act($("take"), path, {}, () => "You have this chat. Relay is silent until you hand it back.", true);
  act($("take"), path, {}, () => "Handed back. Relay answers the customer's next message.");
};
/* The menu opens below its button, inside the window. */
$("menu").addEventListener("toggle", ({ newState }) => {
  if (newState !== "open" || !$("more")) return;
  const from = $("more").getBoundingClientRect(), menu = $("menu");
  menu.style.top = Math.min(from.bottom + 6, innerHeight - menu.offsetHeight - 8) + "px";
  menu.style.left = Math.max(8, Math.min(from.right, innerWidth - 8) - menu.offsetWidth) + "px";
  menu.querySelector("button")?.focus();
});
async function checkInTms(button) {
  const id = cid, awb = current.shipment.awb;
  button.disabled = true;
  caseError();
  try {
    const answer = await request(caseUrl(id, "refresh"), { body: {} });
    const text = inTms(answer.status);
    checks.set(id, text + ", checked " + clock(Date.now()));
    toast("In the TMS: " + text + ".", { strong: awb });
    if (answer.case) showCase(answer.case);
    if (cid === id) renderRecord();
  } catch (e) {
    if (cid === id) caseError(e.message);
  } finally {
    button.disabled = false;
  }
}

/* ---- Writing to the customer ---- */
const out = outbox({
  async deliver({ to, text, english, ref }) {
    // Validation happens before the first reply and takeover commit together.
    const answer = await request(caseUrl(to, "reply"), { body: { text, english, ref, agent: operator(), take_over: true } });
    typed.again();
    showCase(answer.case);
  },
  changed: renderThread,
});
$("composer").onsubmit = (e) => {
  e.preventDefault();
  const text = $("input").value.trim();
  if (!text || !current) return $("input").focus();
  if (!toTranslate(text)) sendIt(text);
  else if (prepared?.english !== text) prepare(text);
  else if (prepared.text) sendIt(prepared.text, prepared.text === text ? undefined : text);
};
function sendIt(text, english) {
  $("input").value = "";
  drafts.delete(cid);
  unprepare();
  fit();
  out.add(cid, text, { english });
}
/* The operator writes English, the customer reads their own language. The first press shows the message
   and what it says in English, because the operator may not be able to read it. The second sends it. */
let prepared = null; // what they wrote, and its translation once it is there
const toTranslate = (text) => current.translates && /[a-z]/i.test(text) && !/[^\u0000-\u02ff\u2000-\u20cf]/.test(text);
const theirs = () => langs[current.language] || current.language;
async function prepare(english) {
  const id = cid, mine = (prepared = { english });
  const show = (text, back) => {
    $("replies").hidden = true;
    $("ready").hidden = false;
    $("readyText").textContent = text;
    $("readyText").hidden = !text;
    $("readyBack").textContent = back;
  };
  show("", "Putting it into " + theirs() + "…");
  try {
    const { text, back } = await request(caseUrl(id, "translate"), { body: { text: english }, timeout: 30000 });
    if (prepared !== mine) return;
    mine.text = text;
    show(text, back ? "In English this says: " + back : "It could not be read back in English. Send it only if you can read it.");
  } catch (e) {
    if (prepared !== mine) return;
    mine.text = english;
    show("", e.message);
  }
  label();
  enter($("ready"), { transform: "translateY(6px)" });
}
function unprepare() {
  prepared = null;
  $("ready").hidden = true;
  $("replies").hidden = !current || current.opted_out;
  label();
}
function label() {
  const text = $("input").value.trim();
  const ready = prepared?.text && (prepared.text === prepared.english ? "Send as it is" : "Send in " + theirs());
  $("send").textContent = ready || (current && text && toTranslate(text) ? "Translate" : "Send");
  const promise = /\b(refund|cash ?back|discount|compensation|free (of cost|delivery))/i.test(text);
  $("hint").classList.toggle("warn", promise);
  if (promise) $("hint").textContent = "Nobody may promise a refund, a discount or free delivery.";
  else if (current) hintNow();
}
$("input").addEventListener("input", () => (prepared && prepared.english !== $("input").value.trim() ? unprepare() : label()));
$("stream").onclick = (e) => {
  const button = e.target.closest("[data-edit], [data-discard]");
  if (button) {
    const { edit, discard } = button.dataset;
    const message = out.of(cid).find((m) => m.ref === (edit || discard));
    if (!message?.blocked) return;
    if (edit) {
      if ($("input").value.trim()) return toast("Finish your current draft before editing this reply.");
      $("input").value = message.english || message.text;
      $("input").dispatchEvent(new Event("input", { bubbles: true }));
      $("input").focus();
    }
    out.discard(message.ref);
    return;
  }
  const again = e.target.closest("[data-again]")?.dataset.again;
  if (again) out.retry(again);
};
const typed = typist(() => (current?.human_takeover || current?.state === "escalated") && request(caseUrl(cid, "presence"), { body: { typing: true } }).catch(() => {}));
$("input").addEventListener("input", () => $("input").value && typed());
$("replies").onclick = (e) => {
  const text = e.target.closest("[data-text]")?.dataset.text;
  if (!text) return;
  $("input").value = text;
  unprepare();
  fit();
  $("input").focus();
};
const gone = () => cid && live.running && request(caseUrl(cid, "presence"), { body: { left: true }, keepalive: true }).catch(() => {});
document.addEventListener("visibilitychange", () => document.hidden && gone());
addEventListener("pagehide", gone);

/* ---- The customer's side, on another phone or next to the desk ---- */
/* One window for each case. A browser opens a window only straight from a press,
   so it opens empty and gets its page as soon as the link is known. */
const sides = new Map();
const beside = new Set(); // chats that are open in this browser, in whatever window
pages?.addEventListener("message", ({ data }) => (data.here ? beside.add(data.here) : data.left && beside.delete(data.left)));
pages?.postMessage({ who: true });
function customerSide(id) {
  const open = sides.get(id);
  if (open && !open.closed) return open.focus(), { show: (url) => open.location.href === url || open.location.replace(url), close() {} };
  const place = ",width=430,height=780,left=" + Math.max(0, screenX + outerWidth - 470) + ",top=" + (screenY + 80);
  const side = window.open("", "relay-" + id, wide.matches ? "popup" + place : "");
  if (!side) return null; // the browser does not allow it
  sides.set(id, side);
  return { show: (url) => side.location.replace(url), close: () => side.close() };
}
/* Straight from a press: the customer's window, in front. */
async function toCustomer(id, awb, side = customerSide(id)) {
  try {
    const url = location.origin + (await request(caseUrl(id, "link"))).link;
    if (side) side.show(url);
    else toast("Your browser held the customer's window back.", { strong: awb, action: "Switch to the customer", press: () => customerSide(id)?.show(url) });
  } catch {
    side?.close();
  }
}
/* In the demo one person plays both sides, so every call brings the customer's
   side in front of the desk and it rings there. A chat that is open on another
   device rings on that device. A real customer's phone rings. */
async function callCustomer(ring) {
  if (busy) return;
  const id = cid, awb = current.shipment.awb;
  const afar = current.customer.online && !sides.has(id) && !beside.has(id);
  const side = practice && !afar ? customerSide(id) : null;
  const ringing = ring((who) => who + (side ? ". Answer in the customer's window." : afar ? ". It rings where the customer's chat is open." : " the customer in the app."));
  if (!practice || afar) return;
  const shown = side && toCustomer(id, awb, side);
  if (!(await ringing)) return side?.close();
  await (shown || toCustomer(id, awb, null));
}

/* ---- The operator's own call ---- */
let myCall = null; // one at a time, whichever case is open
async function callMyself(button, says) {
  const mine = (myCall = { id: cid, awb: current.shipment.awb, muted: false });
  const url = caseUrl(mine.id, "phone");
  button.disabled = true;
  caseError();
  showPhone("Waiting for your microphone…");
  try {
    const { ice } = await request(url);
    mine.line = await openPhone(mine.id, ice, (now) => {
      if (now === "lost") return hangUp("The two devices could not connect. Start the AI call, or write to the customer.", true);
      mine.clock = callClock($("phoneTime"));
      showPhone("On the call", mine.line.bothSides ? "The window in front has the microphone." : "Make the change below while you talk.");
      renderWhy();
    });
    const offer = await mine.line.offer();
    if (myCall !== mine) return mine.line.close(), false;
    mine.rings = true;
    showCase((await request(url, { body: { agent: operator(), offer }, timeout: 20000 })).case);
    if (myCall !== mine) return false;
    showPhone("Calling the customer…");
    toast(says("Calling"), { strong: mine.awb });
    untilOver(mine);
    return true;
  } catch (e) {
    const ears = e.name === "NotFoundError" ? "No microphone was found on this device." : "Your browser did not allow the microphone. Allow it for this page, then call again.";
    if (myCall === mine) hangUp(e.microphone ? ears : e.message, false, true);
    return false;
  }
}
/* Whether the customer picked up, or the call is over. */
async function untilOver(mine) {
  while (myCall === mine) {
    await new Promise((go) => setTimeout(go, mine.clock ? 4000 : 900));
    if (myCall !== mine) return;
    try {
      const { answer, call } = await request(caseUrl(mine.id, "phone"));
      if (myCall !== mine) return;
      if (answer && !mine.answered) {
        mine.answered = true;
        showPhone("Connecting…");
        await mine.line.answered(answer);
      } else if (!["ringing", "live"].includes(call?.status)) {
        const missed = call?.reason === "not_shown" ? "The customer's app was not open, so it did not ring." : "Nobody answered.";
        const lost = call?.reason === "lost" && "The two devices could not connect. Start the AI call, or write to the customer.";
        return hangUp(lost || { missed, declined: "The customer declined the call.", cancelled: "The call was cancelled." }[call?.status]);
      }
    } catch {
      // asked again in a moment
    }
  }
}
/* `lost`: the server still has to hear that the devices did not find each other. */
function hangUp(why, lost = false, failed = false) {
  const mine = myCall;
  if (!mine) return;
  myCall = null;
  const talked = mine.clock && $("phoneTime").textContent;
  mine.clock?.();
  mine.line?.close();
  $("phone").hidden = true;
  if (failed && cid === mine.id) caseError(why);
  else toast(why || (talked ? "Call ended after " + talked + ". Now make the change you agreed on." : "Call ended."), { strong: mine.awb });
  if (mine.rings && (lost || !why))
    request(caseUrl(mine.id, "phone/end"), { body: { lost }, keepalive: true }).then(({ case: d }) => showCase(d)).catch(() => {});
  if (current) renderWhy();
}
function showPhone(state, note) {
  $("phone").hidden = false;
  $("phoneState").textContent = state;
  $("phoneNote").textContent = note ?? (myCall.id === cid ? inShort({ ...current.brief, call: "" }) : myCall.awb);
  $("phoneMute").hidden = !myCall.clock;
  if (!myCall.clock) $("phoneTime").textContent = "";
}
$("phoneMute").onclick = () => {
  myCall.muted = !myCall.muted;
  myCall.line.mute(myCall.muted);
  $("phoneMute").setAttribute("aria-pressed", myCall.muted);
  $("phoneMute").textContent = myCall.muted ? "Unmute" : "Mute";
};
$("phoneEnd").onclick = () => hangUp();
addEventListener("pagehide", () => hangUp());
let link = "";
$("view").onclick = async () => {
  $("view").disabled = true;
  try {
    link = location.origin + (await request(caseUrl(cid, "link"))).link;
    const code = qrcode(0, "M");
    code.addData(link);
    code.make();
    $("qr").innerHTML = code.createSvgTag({ cellSize: 4, margin: 0, scalable: true });
    $("inviteText").textContent = practice
      ? "Scan it with your phone and answer as the customer. The desk follows as you write."
      : "This is the customer's private link. Do not share it with anyone else.";
    $("inApp").hidden = !practice || !!pass;
    $("inApp").href = "/#" + encodeURIComponent(current.shipment.awb);
    openDialog($("invite"));
  } catch (e) {
    caseError(e.message);
  } finally {
    $("view").disabled = false;
  }
};
$("openChat").onclick = () => {
  $("invite").close();
  customerSide(cid)?.show(link);
};
$("copy").onclick = async () => {
  try {
    await navigator.clipboard.writeText(link);
    $("copy").textContent = "Copied";
  } catch {
    prompt("Copy this link", link);
  }
  setTimeout(() => ($("copy").textContent = "Copy link"), 1800);
};

/* ---- Test shipments ---- */
const fill = (id, entries) => entries.forEach(([value, label]) => $(id).add(new Option(label, value)));
const spoken = languages.map((l) => [l.code, l.name === l.native ? l.name : l.name + " (" + l.native + ")"]);
fill("language", spoken);
fill("lang", spoken);
fill("reason", Object.entries(reasons));
fill("issue", Object.entries(reasons));
$("loses").hidden = !practice || !!pass; // only the demo's own test TMS can lose a reply
$("demo").onclick = () => {
  $("createNote").textContent = "";
  openDialog($("dialog"));
};
$("create").onsubmit = async (e) => {
  e.preventDefault();
  $("createGo").disabled = true;
  $("createNote").textContent = "Creating it…";
  $("createNote").classList.remove("bad");
  try {
    const made = await request(ops + "demo", { body: { reason: $("issue").value, language: $("lang").value, lose_reply: $("loseReply").checked }, timeout: 45000 });
    $("dialog").close();
    for (const id of ["q", "reason", "language"]) $(id).value = "";
    seen.set(made.conversation_id, made.case);
    tab = "all";
    offset = 0;
    open_(made.conversation_id);
    const loses = $("loseReply").checked;
    $("loseReply").checked = false;
    toast((loses ? "will lose the TMS's reply to its first change." : made.case.shipment.test_tms ? "created in Relay's own test TMS, because the TMS sandbox takes no new shipments now." : "created in the TMS sandbox.") +
      " Relay has written to the customer.", { strong: made.case.shipment.awb });
  } catch (err) {
    $("createNote").textContent = err.message;
    $("createNote").classList.add("bad");
  } finally {
    $("createGo").disabled = false;
  }
};
/* The first visit: two real sandbox shipments, so there is something to solve. */
const setup = {
  started: false,
  made: [],
  async begin() {
    setup.started = true;
    live.stop();
    $("main").hidden = true;
    $("welcome").hidden = false;
    $("setupError").hidden = $("again").hidden = true;
    const steps = [...$("setup").children];
    const at = (n) => steps.forEach((el, i) => (el.className = i < n ? "done" : i === n ? "now" : ""));
    try {
      at(0);
      for (const reason of ["FUTURE_DELIVERY_REQUESTED", "CUSTOMER_NOT_REACHABLE"].slice(setup.made.length))
        setup.made.push((await request(ops + "demo", { body: { reason, language: "en" }, timeout: 45000 })).conversation_id);
      at(2);
      const { link: chat } = await request(caseUrl(setup.made[1], "link"));
      const [id, key] = chat.split("#")[1].split(".");
      const customer = await fetch("/api/chat/" + encodeURIComponent(id), {
        method: "POST",
        headers: { Authorization: "Bearer " + key, "Content-Type": "application/json" },
        body: JSON.stringify({ text: "I'm travelling. Can a person help me?", ref: "first-visit-" + id.slice(-16) }),
      });
      if (!customer.ok) throw new Problem("Relay did not answer. Please try again.", customer.status);
      at(3);
      tab = "";
      live.start();
    } catch (e) {
      $("setupError").textContent = e.message;
      $("setupError").hidden = $("again").hidden = false;
      at(setup.made.length < 2 ? 0 : 2);
    }
  },
};
$("again").onclick = setup.begin;

/* ---- Signing in ---- */
function signIn(problem) {
  live.stop();
  const first = !queue;
  if (practice) {
    $("main").hidden = true;
    $("welcome").hidden = false;
    store.removeItem("relay.account");
    $("setupError").textContent = pass
      ? "The pass for this TMS account has ended."
      : "Your demo session ended. Reload to reconnect.";
    if (pass) $("again").textContent = "Go to my demo desk";
    $("setupError").hidden = false;
    $("again").hidden = false;
    $("again").onclick = () => location.reload();
    return;
  }
  if (demoAvailable && first && !staffEntry && problem?.status === 401) {
    location.replace("/desk");
    return;
  }
  $("main").hidden = $("exit").hidden = $("bell").hidden = $("brandsbtn").hidden = $("demo").hidden = true;
  $("status").textContent = "";
  $("login").hidden = false;
  $("loginError").hidden = first;
  $("loginError").textContent = "Your session has ended. Sign in again.";
  $("operator").value = store.getItem("relay.operator") || "";
  ($("operator").value ? $("token") : $("operator")).focus();
  if (problem && problem.status !== 401) {
    $("loginError").hidden = false;
    $("loginError").textContent = problem.message;
  }
}
$("auth").onsubmit = async (e) => {
  e.preventDefault();
  $("signin").disabled = true;
  try {
    auth = { Authorization: "Bearer " + $("token").value.trim() };
    await request("/api/ops/session", { body: {} });
    store.setItem("relay.operator", $("operator").value.trim() || "desk");
    $("token").value = "";
    $("loginError").hidden = true;
    live.start();
  } catch (err) {
    $("loginError").textContent = err.status === 401 ? "That token is not correct." : err.message;
    $("loginError").hidden = false;
  } finally {
    auth = {}; // from here on the session cookie, which this page cannot read
    $("signin").disabled = false;
  }
};
$("exit").onclick = async () => {
  await request("/api/ops/session/end", { body: {} }).catch(() => {});
  location.replace("/ops?staff=1");
};
$("bell").onclick = () => alerts.open();

/* ---- Start ---- */
if (practice) window.name ||= "relay-desk-" + Math.random().toString(36).slice(2); // the customer's window finds its way back by it
$("label").textContent = !practice ? "Operations desk" : pass ? "Operations desk, your TMS account" : "Operations desk, demo";
if (practice) {
  if (pass) auth = { Authorization: "Bearer " + pass };
  else if (demoAccount().fresh) setup.started = true; // nothing to look for: a new desk is empty
  $("view").textContent = "Answer as the customer";
}
const asked = () => location.hash.slice(1);
function openAsked(id) {
  if (!/^cnv_[\w-]+$/.test(id)) return;
  history.replaceState(null, "", location.pathname);
  tab ||= "all";
  open_(id);
}
history.replaceState(null, "");
openAsked(asked());
addEventListener("hashchange", () => openAsked(asked()));
addEventListener("resize", () => current && renderWhy());
navigator.serviceWorker?.addEventListener("message", (e) => e.data?.open && openAsked(e.data.open));
if (setup.started) setup.begin();
else live.start();
// Only for somebody who tests the evaluation API with their own key: the desk itself never asks for one.
if (practice && !pass && new URLSearchParams(location.search).has("account")) openDialog($("accountDialog"));
alerts.renew();
