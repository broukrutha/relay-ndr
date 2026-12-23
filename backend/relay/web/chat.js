/* The customer's chat. */
"use strict";
const [cid, key] = location.hash.slice(1).split(".");
auth = { Authorization: "Bearer " + key };
const home = "/api/chat/" + encodeURIComponent(cid || "");
let chat = null; // what the server last said
let dictated = false;
let playing = null; // the voice that is reading a reply aloud
let answered = 0; // the newest message this page has shown

const alerts = notifications({ base: () => home, scope: () => cid, button: $("bell") });
const fit = growing($("input"), $("composer"));
const end = atTheEnd($("scroll"), $("end"), $("newest"));
const out = outbox({
  async deliver({ text, ref, dictated }) {
    const answer = await request(home, { body: { text, ref, dictated } });
    typed.again();
    if (answer) show(answer.chat);
  },
  changed() {
    thread();
    controls();
  },
});
const live = follow({
  url: home + "/updates",
  query: () => ({ seen: document.hidden ? 0 : lastId(chat) }),
  apply: (news) => news.chat && show(news.chat),
  state(now, problem) {
    if (now === "refused") return nothing(problem);
    $("lost").hidden = now !== "lost";
    $("lost").textContent = navigator.onLine ? "Connecting again…" : "You are offline. Messages you write are sent when you are back.";
    if (now !== "lost") out.retry();
  },
});
const lastId = (c) => c?.messages.at(-1)?.id || 0;

function nothing(problem) {
  live.stop();
  $("chat").hidden = true;
  $("nothing").hidden = false;
  if (problem && ![403, 404].includes(problem.status)) $("nothingText").textContent = problem.message;
}

/* ---- What the page shows ---- */
function show(next) {
  if (chat && lastId(next) < lastId(chat)) return; // an older answer that arrived late
  const before = chat;
  chat = next;
  out.stored(new Set(chat.messages.map((m) => m.ref)));
  $("chat").hidden = false;
  header();
  parcel();
  thread();
  controls();
  const news = chat.messages.filter((m) => m.actor !== "customer" && m.id > answered);
  answered = Math.max(answered, lastId(chat));
  if (before && news.length) {
    if (document.hidden) document.title = "(" + news.length + ") " + $("title").textContent;
    if (document.hidden || news.some((m) => m.actor === "agent")) chime();
  }
  if (!before) alerts.renew();
}
function header() {
  const { brand } = chat.shipment;
  $("title").textContent = brand ? brand + " delivery" : "Your delivery";
  if (!document.hidden) document.title = $("title").textContent;
  $("avatar").textContent = (brand || "R").trim().charAt(0).toUpperCase();
  $("practice").hidden = !chat.practice;
  const team = chat.agent;
  const text = chat.opted_out
    ? "Chat closed"
    : team
      ? team.typing ? "The team is writing…" : team.online ? "The delivery team, online" : "The delivery team"
      : chat.waiting_for_team
        ? "Waiting for our team"
        : "Relay, automatic assistant";
  $("status").textContent = text;
  $("status").classList.toggle("online", !!team?.online || (!team && !chat.waiting_for_team && !chat.opted_out));
  writing();
}
let quiet = 0;
function writing() {
  clearTimeout(quiet);
  const team = !!chat.agent?.typing;
  if (team) quiet = setTimeout(() => ((chat.agent.typing = null), header()), 6500); // no word that they stopped
  const relay = !chat.agent && !chat.waiting_for_team && out.sending;
  const was = $("typing").hidden;
  $("typing").hidden = !(team || relay);
  if (was && !$("typing").hidden) {
    enter($("typing"));
    if (end.there) end.go();
  }
}
const labels = {
  missed: ["Missed", "stopped"],
  confirming: ["Checking", "person"],
  booked: ["Booked", "done"],
  delivered: ["Delivered", "done"],
  returning: ["Returning", ""],
};
function parcel() {
  const s = chat.shipment, d = chat.delivery;
  const [label, tone] = labels[d.state];
  const slot = d.slot ? ", " + d.slot : "";
  const line = {
    missed: s.attempted_at ? "We could not deliver it on " + longDay(dateOf(s.attempted_at)) + "." : "We could not deliver it.",
    confirming: d.date ? "Checking " + longDay(d.date) + slot + " with the courier." : "Checking your change with the courier.",
    booked: d.date ? "Coming " + longDay(d.date) + slot + "." : "A new delivery is booked.",
    delivered: "It has reached you.",
    returning: "It is going back to the seller.",
  }[d.state];
  const facts = [
    s.awb,
    d.payment_link ? "Payment link sent" : s.cod_amount && !["delivered", "returning"].includes(d.state) ? "₹" + s.cod_amount.toLocaleString("en-IN") + " cash on delivery" : "",
    d.address_updated ? "Address updated" : "",
  ].filter(Boolean);
  const changed = draw(
    $("parcel"),
    '<div><strong>' + esc(s.item || "Your parcel") + '</strong><span class="label ' + tone + '">' + label + "</span></div><p>" + esc(line) + "</p><small>" + facts.map(esc).join("<i></i>") + "</small>",
  );
  if (changed && answered) enter($("parcel"), { opacity: 0.35, transform: "none" });
}
function thread() {
  const written = out.of(cid).map((m) => ({ ...m, actor: "customer", voice: m.dictated }));
  const newest = chat.messages.filter((m) => m.actor !== "customer").at(-1);
  const rows = lines([...chat.messages, ...written], {
    mine: (m) => m.actor === "customer",
    read: chat.read,
    name: (m) => (m.actor === "agent" ? "Delivery team" : ""),
    lang: byCode[chat.language]?.locale || "en-IN",
    more: (m) =>
      m === newest && canPlay(m)
        ? '<button class="quiet" type="button" data-listen>' + icon(playing ? "i-stop" : "i-listen") + (playing ? "Stop" : "Listen") + "</button>"
        : "",
  });
  end.after(patch($("stream"), rows), "mine");
  writing();
}
function controls() {
  const stopped = chat.opted_out;
  for (const id of ["hint", "bell"]) $(id).hidden = stopped;
  $("closed").hidden = !stopped;
  if (stopped) voice.cancel();
  $("composer").hidden = stopped || voice.busy;
  $("mic").hidden = !voice.offered();
  const offered = stopped || out.of(cid).length ? [] : chat.choices;
  if (draw($("choices"), offered.map((c) => '<button class="choice" type="button" data-text="' + esc(c.text) + '">' + esc(c.label) + "</button>").join("")))
    [...$("choices").children].forEach((el, i) => enter(el, {}, { delay: 80 + i * 40 }));
  $("choices").hidden = !offered.length;
  const useful = chat.waiting_for_team || chat.human_takeover || ["booked", "confirming"].includes(chat.delivery.state);
  $("nudge").hidden = stopped || !useful || alerts.on || localStorage.getItem("relay.nudge." + cid) === "no" || (!pushWorks && !onIphone);
}

/* ---- Writing ---- */
function send(text, spoken = false) {
  text = text.trim();
  if (!text || !chat || chat.opted_out) return;
  playing?.stop();
  out.add(cid, text, { dictated: spoken });
}
$("stream").onclick = (e) => {
  const again = e.target.closest("[data-again]")?.dataset.again;
  if (again) out.retry(again);
  else if (e.target.closest("[data-listen]")) playing ? playing.stop() : listen();
};
$("choices").onclick = (e) => {
  const text = e.target.closest("[data-text]")?.dataset.text;
  if (text) send(text);
};
$("composer").onsubmit = (e) => {
  e.preventDefault();
  const text = $("input").value;
  if (!text.trim()) return $("input").focus();
  $("input").value = "";
  fit();
  send(text, dictated);
  dictated = false;
  hint();
};
const typed = typist(() => request(home + "/presence", { body: { typing: true } }).catch(() => {}));
$("input").addEventListener("input", () => $("input").value && typed());
const hint = (text) => ($("hint").textContent = text || "Reply STOP to opt out.");
const gone = () => chat && live.running && request(home + "/presence", { body: { left: true }, keepalive: true }).catch(() => {});
document.addEventListener("visibilitychange", () => {
  if (document.hidden) gone();
  else if (chat) document.title = $("title").textContent;
});
addEventListener("pagehide", gone);

/* ---- Voice ---- */
const canPlay = (m) => !chat.opted_out && (m.local_voice_only !== false
  ? !!deviceVoice(m.text, byCode[chat.language]?.locale || "hi-IN")
  : chat.server_voice || "speechSynthesis" in window);
async function listen() {
  const reply = chat.messages.filter((m) => m.actor !== "customer").at(-1);
  const text = reply?.text;
  if (!text) return;
  let stopped = false;
  playing = { stop: () => (stopped = true) };
  const mine = playing;
  thread();
  try {
    if (chat.server_voice && reply.local_voice_only === false) {
      try {
        const res = await fetch(home + "/speak", { method: "POST", headers: auth });
        if (!res.ok) throw Error();
        const url = URL.createObjectURL(await res.blob());
        const sound = new Audio(url);
        if (!stopped) {
          const done = new Promise((resolve, reject) => {
            sound.onended = resolve;
            sound.onerror = reject;
            mine.stop = () => (sound.pause(), resolve());
          });
          await sound.play();
          await done;
        }
        return URL.revokeObjectURL(url);
      } catch {} // the browser's own voice instead
    }
    if (stopped || !("speechSynthesis" in window)) return;
    const voice = speakAloud(text, byCode[chat.language]?.locale || "hi-IN", reply.local_voice_only !== false);
    mine.stop = voice.stop;
    await voice.done;
  } catch {
    hint("This phone has no voice for this language.");
  } finally {
    if (playing === mine) playing = null;
    thread();
  }
}
const voice = {
  busy: null, // what is listening now
  own: true, // Relay's transcription, until it fails here
  offered: () => !chat.opted_out && ((voice.own && chat.calling_agent && canRecord()) || !!Recognizer),
  bar(on, text) {
    $("recorder").hidden = !on;
    $("composer").hidden = on || chat.opted_out;
    $("recorderText").textContent = text || "";
    $("recorder").classList.toggle("working", text === "Reading it…");
    if (on) enter($("recorder"), { transform: "none" });
  },
  async start() {
    playing?.stop();
    const note = voice.own && chat.calling_agent && canRecord();
    const locale = $("spoken").value;
    const mine = (voice.busy = { cancel() {}, stop() {} });
    voice.bar(true, "Listening…");
    let text = "", trouble = "";
    try {
      const ears = note ? await recordNote() : hear(locale === "auto" ? byCode[chat.language]?.locale || "hi-IN" : locale);
      if (voice.busy !== mine) return ears.cancel();
      Object.assign(mine, { stop: ears.stop, cancel: ears.cancel });
      const heard = await ears.done;
      if (voice.busy !== mine) return;
      if (note && heard) {
        voice.bar(true, "Reading it…");
        const res = await fetch(home + "/transcribe?language=" + encodeURIComponent(locale), {
          method: "POST", headers: { ...auth, "Content-Type": heard.type }, body: heard,
        });
        if (!res.ok) {
          voice.own = false;
          throw Error("service");
        }
        text = (await res.json()).text;
      } else text = heard || "";
      if (!text) trouble = "Nothing was heard. Try again, or type.";
    } catch (e) {
      trouble =
        e.message === "service"
          ? "Voice notes are not available now. " + (Recognizer ? "Press the microphone again, or type." : "Type your answer.")
          : ["NotAllowedError", "NotFoundError"].includes(e.name) || e.message === "not-allowed"
            ? "The microphone is not available. Allow it in your browser, or type."
            : "That did not work. Try again, or type.";
    }
    if (voice.busy !== mine) return;
    voice.end();
    if (text) {
      const box = $("input");
      box.value = (box.value.trim() ? box.value.trim() + " " : "") + text.slice(0, 2000);
      dictated = true;
      fit();
      box.focus();
    }
    hint(text ? "Check the words, then send." : trouble);
  },
  end() {
    voice.busy = null;
    voice.bar(false);
    controls();
  },
  cancel() {
    if (!voice.busy) return;
    const ears = voice.busy;
    voice.busy = null;
    ears.cancel();
    voice.bar(false);
    controls();
  },
};
$("spoken").innerHTML =
  '<option value="auto">Chat language</option>' +
  languages.filter((l) => l.code !== "hinglish").map((l) => '<option value="' + l.locale + '">' + esc(l.native) + "</option>").join("");
$("mic").onclick = () => voice.start();
$("spoken").onchange = () => {
  if (!voice.busy) return;
  voice.cancel();
  voice.start(); // listen again in the language they picked
};
$("recorderDone").onclick = () => voice.busy?.stop();
$("recorderCancel").onclick = () => voice.cancel();

/* ---- Updates ---- */
$("bell").onclick = $("nudgeYes").onclick = () => alerts.open();
$("alerts").addEventListener("close", () => chat && controls());
$("nudgeNo").onclick = () => {
  localStorage.setItem("relay.nudge." + cid, "no");
  controls();
};

addEventListener("hashchange", () => location.reload()); // another chat's link in the same tab
if (cid && key) live.start();
else nothing();
