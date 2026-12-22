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
const langs = Object.fromEntries(languages.map((l) => [l.code, l.native]));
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
  "conversation.resolved": "Resolved",
  "conversation.escalated": "Passed to the team",
  "conversation.takeover": "Operator took over",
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
  resolved: "done", verified: "done", booking: "done",
  escalated: "person", human: "person", uncertain: "person",
  opted_out: "stopped", failed: "stopped",
};
const names = { human: "With an operator", assistant: "Relay", escalated: "Needs a person", uncertain: "Checking the TMS", in_flight: "Sending", awaiting_confirmation: "Waiting for a yes" };
const tag = (s) =>
  '<span class="label ' + (tones[s] || "") + '">' + esc(names[s] || human(s)) + "</span>";
const options = (id, obj) =>
  Object.entries(obj).forEach(([k, v]) => $(id).add(new Option(v, k)));
for (let id of ["language", "lang"]) options(id, langs);
for (const l of languages)
  if (l.code !== "hinglish") $("speechLang").add(new Option(l.native, l.locale));
for (let id of ["reason", "issue"]) options(id, reasons);
for (let s of [
  "opened",
  "collecting",
  "awaiting_confirmation",
  "booking",
  "escalated",
  "resolved",
  "opted_out",
  "closed",
])
  $("state").add(new Option(names[s] || human(s), s));
let key = "",
  cid = "",
  current,
  offset = 0,
  seq = 0,
  active = false,
  sending = false,
  outgoing = null,
  timer;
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
let stopAudio = null, dictated = false, note = null, shown = { cid: "", rows: [] };
function renderThread(d) {
  current = d;
  if (customer && stopAudio) {
    $("speech").hidden = d.opted_out;
    $("voiceNote").hidden = !d.calling_agent;
    if (!d.calling_agent) note?.stop();
    if (d.opted_out) stopAudio();
    $("reminderVoice").hidden = !d.reminded || d.human_takeover;
    if (!$("speechLang").dataset.selected) {
      $("speechLang").value = byCode[d.language]?.locale || "en-IN";
    }
  }
  $("title").textContent = customer ? "Delivery support" : d.shipment.awb;
  draw($("badge"), tag(
    d.opted_out
      ? "opted_out"
      : d.human_takeover
        ? "human"
        : customer
          ? "assistant"
          : d.state,
  ));
  $("controls").hidden = customer || d.opted_out;
  $("take").textContent = d.human_takeover
    ? "Hand back to Relay"
    : "Take over";
  const can = !d.opted_out && (customer || d.human_takeover);
  $("composer").hidden = !can;
  $("hint").textContent = d.opted_out
    ? "Messages stopped."
    : can
      ? customer
        ? "Reply STOP to opt out."
        : "You are replying as the operations team."
      : "Take over to reply personally.";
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
  draw(
    $("events"),
    '<p class="facts">' +
      esc(reasons[d.shipment.reason_code] || d.shipment.reason_code) +
      ", attempt " +
      esc(d.shipment.attempt_no) +
      "</p>" +
      d.actions
        .map(
          (a) =>
            '<div class="write"><b>' +
            esc(kinds[a.kind] || human(a.kind)) +
            "</b> " +
            tag(a.status) +
            "<br>" +
            esc([a.payload.date, a.payload.slot].filter(Boolean).join(", ")) +
            "<small>" +
            (a.attempts === 1 ? "Sent once" : a.attempts ? "Sent " + a.attempts + " times with one reference" : "Not sent yet") +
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
            "</span></li>",
        )
        .join("") +
      "</ol>",
  );
}
function clearThread() {
  shown = { cid: "", rows: [] };
  $("stream").textContent = "";
  draw($("events"), "");
}
function select(id) {
  if (sending) return;
  cid = id;
  current = null;
  $("input").value = "";
  $("controls").hidden = $("composer").hidden = true;
  clearThread();
  $("title").textContent = "Loading…";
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
      let q = new URLSearchParams({ limit: limit + 1, offset });
      for (const id of ["state", "reason", "language", "awb", "brand"])
        if ($(id).value) q.set(id, $(id).value.trim());
      const [stats, list] = await Promise.all([
        api(ops + "metrics"),
        api(ops + "conversations?" + q),
      ]);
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
      const rows = list.items.slice(0, limit);
      if (!rows.some((r) => r.conversation_id === cid) && !sending) {
        cid = rows[0]?.conversation_id || "";
        current = null;
        $("input").value = "";
        clearThread();
        $("controls").hidden = $("composer").hidden = true;
        $("title").textContent = "Select a shipment";
        $("badge").textContent = $("hint").textContent = "";
      }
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
              tag(r.human_takeover ? "human" : r.state) +
              "<span>" +
              esc(reasons[r.shipment.reason_code] || r.shipment.reason_code) +
              "</span><small>" +
              esc(r.shipment.brand) +
              ", " +
              esc(langs[r.language] || r.language) +
              ", " +
              time(r.updated_at) +
              "</small></button>",
          )
          .join("") ||
        '<p class="empty">' +
          (["awb", "brand", "state", "language", "reason"].some((id) => $(id).value)
            ? "No shipment matches these filters."
            : "No failed deliveries yet. They appear here as soon as the TMS reports one.") +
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
$("filters").oninput = () => {
  offset = 0;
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
    for (let k of ["state", "awb", "reason", "language", "brand"])
      $(k).value = "";
    offset = 0;
    select(r.conversation_id);
  } catch (e) {
    $("dialog").close();
    error(e);
  } finally {
    $("create").disabled = false;
  }
};
$("take").onclick = async () => {
  try {
    await api(
      ops +
        "conversations/" +
        cid +
        (current.human_takeover ? "/release" : "/takeover"),
      { agent: "desk" },
    );
    await refresh();
  } catch (e) {
    error(e);
  }
};
$("check").onclick = async () => {
  try {
    let d = await api(ops + "conversations/" + cid + "/refresh", {});
    await refresh();
    $("hint").textContent = "The TMS says: " + d.status;
  } catch (e) {
    error(e);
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
$("composer").onsubmit = async (e) => {
  e.preventDefault();
  const text = $("input").value.trim();
  if (!text || sending) return;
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
    await api(
      customer
        ? "/api/chat/" + cid
        : ops + "conversations/" + cid + "/reply",
      customer ? {text, dictated, ref: outgoing.ref} : {text},
    );
    outgoing = null;
    $("input").value = "";
    dictated = false;
    $("audioStatus").textContent = "";
    await refresh();
  } catch (err) {
    error(err);
  } finally {
    sending = false;
    $("send").disabled = false;
  }
};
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
    notice.textContent = "Transcription unavailable. Type your reply.";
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
        const first = await api(ops + "demo", {
          reason: "CUSTOMER_NOT_REACHABLE",
          language: "en",
        });
        cid = first.conversation_id;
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
