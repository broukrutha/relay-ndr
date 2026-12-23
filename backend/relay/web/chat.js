/* The customer's chat. */
"use strict";
const [cid, key] = location.hash.slice(1).split(".");
auth = { Authorization: "Bearer " + key };
const home = "/api/chat/" + encodeURIComponent(cid || "");
let chat = null; // what the server last said
let dictated = false;
let playing = null; // the voice that is reading a reply aloud
let answered = 0; // the newest message this page has shown

/* ---- The page is written in the language of the conversation ---- */
const books = { en: english };
let written = "en";
async function learn(code) {
  for (let tries = 0; !books[code] && tries < 2; tries++)
    try {
      const res = await fetch("/chat/words/" + code + "?v=" + $("words").dataset.version, { signal: AbortSignal.timeout?.(4000) });
      if (res.ok) books[code] = await res.json();
    } catch {}
  books[code] ||= english; // the chat matters more than its language
}
function write(code) {
  if (code === written) return;
  written = code;
  words = books[code];
  const { locale, rtl } = words === english ? byCode.en : byCode[code];
  document.documentElement.lang = locale;
  for (const id of ["chat", "nothing", "alerts", "toast"]) $(id).dir = rtl ? "rtl" : "ltr";
  localStorage.setItem("relay.language." + cid, code);
  dress();
  hint();
}

$("alertsTitle").dataset.t = "get_updates";
$("alertsText").dataset.t = "alerts_text";
dress();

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
    $("lost").textContent = t(navigator.onLine ? "connecting" : "offline_queue");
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
  if (books[next.language]) write(next.language);
  else {
    const ready = learn(next.language);
    if (!chat) return ready.then(() => show(next)); // first of all in the right language
    ready.then(() => show(chat));
  }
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
  $("title").textContent = brand ? t("title_brand", { brand }) : t("title");
  if (!document.hidden) document.title = $("title").textContent;
  $("avatar").textContent = (brand || "R").trim().charAt(0).toUpperCase();
  $("practice").hidden = !chat.practice;
  const team = chat.agent;
  const now = chat.opted_out
    ? "closed"
    : team
      ? team.typing ? "writing" : team.online ? "online" : "team"
      : chat.waiting_for_team ? "waiting" : "relay";
  $("status").textContent = t("status_" + now);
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
const tones = { missed: "stopped", confirming: "person", booked: "done", delivered: "done", returning: "" };
const when = (d) => (d.date ? longDay(d.date) + (d.slot ? words.comma + words.slots[d.slot] : "") : "");
function parcel() {
  const s = chat.shipment, d = chat.delivery;
  const dated = { missed: s.attempted_at && longDay(dateOf(s.attempted_at)), confirming: when(d), booked: when(d) }[d.state];
  const line = dated ? t(d.state + "_on", { date: dated, when: dated }) : t(d.state);
  const facts = [
    d.payment_link ? t("link_sent") : s.cod_amount && !["delivered", "returning"].includes(d.state) ? t("cod", { amount: rupees(s.cod_amount) }) : s.prepaid ? t("paid") : "",
    d.address_updated ? t("address_updated") : "",
  ].filter(Boolean);
  const changed = draw(
    $("parcel"),
    '<button type="button" id="more" aria-controls="details" aria-expanded="' + !$("details").hidden + '">' + picture(s.items[0]) +
      '<span class="what"><span class="top"><strong dir="auto">' + esc(s.item || t("parcel")) + '</strong><span class="label ' + tones[d.state] + '">' + esc(t("label_" + d.state)) + "</span></span>" +
      '<span class="line">' + esc(line) + '</span><span class="facts">' + "<span>" + facts.map(esc).join(" · ") + "</span><b>" + esc(t("details")) + icon("i-more") + "</b></span></span></button>" +
      (["delivered", "returning"].includes(d.state) ? "" : courier()),
  );
  details();
  /* The wall behind the order takes the light of the agreed slot. A payment switch or a return has none. */
  $("light").dataset.slot = d.slot || (d.state === "delivered" ? "morning" : "missed");
  if (changed && answered) enter($("parcel"), { opacity: 0.35, transform: "none" });
}
const rupees = (n) => "₹" + n.toLocaleString("en-IN");
/* Who brings it. The number is a call button, never part of a message. */
function courier() {
  const c = chat.courier;
  if (!c) return "";
  const letters = c.name.split(" ").map((w) => [...w][0]).slice(0, 2).join("");
  return (
    '<div class="courier"><span class="face" aria-hidden="true">' + esc(letters) + "</span><span><strong>" + esc(c.name) + "</strong><small>" +
    esc(t(c.example ? "person_example" : "person")) + "</small></span>" +
    (c.phone ? '<a class="button" href="tel:' + esc(c.phone) + '" aria-label="' + esc(t("call_name", { name: c.name })) + '">' + icon("i-call") + esc(t("call")) + "</a>" : "") + "</div>"
  );
}
function details() {
  const s = chat.shipment, d = chat.delivery;
  const steps = [
    ["missed", s.attempt_no > 1 ? t("attempt_n", { n: s.attempt_no }) : t("attempt"), [s.attempted_at && longDay(dateOf(s.attempted_at)), words.noted[s.reason]]],
    {
      missed: ["now", t("step_new"), [t("step_choose")]],
      confirming: ["now", t("step_new"), [when(d), t("step_wait")]],
      booked: ["done", t("step_booked"), [when(d)]],
      delivered: ["done", t("step_out"), [when(d)]],
      returning: ["now", t("returning"), []],
    }[d.state],
    d.state === "delivered" ? ["done", t("label_delivered"), []] : d.state !== "returning" && ["", t("step_end"), []],
  ].filter(Boolean);
  const rows = [
    ["tracking", s.awb],
    ["seller", s.brand],
    ["payment", d.payment_link ? t("link_sent") : s.cod_amount ? t("cod", { amount: rupees(s.cod_amount) }) : s.prepaid ? t("paid") : ""],
    ["going_to", s.place && (d.address_updated ? t("updated", { place: s.place }) : s.place)],
    ["row_person", chat.courier ? "" : t("person_later")],
  ].filter(([, value]) => value);
  const goods = (x) =>
    "<li>" + picture(x) + '<span><strong dir="auto">' + esc(x.name) + "</strong><small>" + esc(t("quantity", { n: x.qty })) + (x.sku ? words.comma + "<bdi>" + esc(x.sku) + "</bdi>" : "") + "</small>" +
    (x.photo && !noPhoto.has(x.photo) ? "" : "<small>" + esc(t("drawing")) + "</small>") + "</span></li>";
  draw(
    $("details"),
    (s.items.length ? '<ul class="goods">' + s.items.map(goods).join("") + "</ul>" : "") +
      '<ol class="steps">' + steps.map(([state, title, notes]) => '<li class="' + state + '"><strong>' + esc(title) + "</strong>" + notes.filter(Boolean).map((note) => "<small>" + esc(note) + "</small>").join("") + "</li>").join("") + "</ol>" +
      "<dl>" + rows.map(([name, value]) => "<div><dt>" + esc(t(name)) + "</dt><dd><bdi>" + esc(value) + "</bdi></dd></div>").join("") + "</dl>",
  );
}
function unfold(open) {
  if (open === !$("details").hidden) return;
  $("details").hidden = !open;
  $("more")?.setAttribute("aria-expanded", open);
  if (open) enter($("details"), { transform: "translateY(-12px)" });
}
$("parcel").onclick = (e) => e.target.closest("#more") && unfold($("details").hidden);
document.addEventListener("pointerdown", (e) => !e.target.closest("#details, #parcel") && unfold(false));
document.addEventListener("keydown", (e) => {
  if (e.key !== "Escape" || $("details").hidden) return;
  unfold(false);
  $("more").focus();
});
$("input").addEventListener("focus", () => unfold(false));

/* ---- The language of the chat ---- */
$("language").innerHTML = languages.map((l) => '<option value="' + l.code + '" lang="' + l.locale + '">' + esc(l.native) + "</option>").join("");
$("language").onchange = async () => {
  try {
    show((await request(home + "/language", { body: { language: $("language").value } })).chat);
  } catch (e) {
    toast(e.message);
    $("language").value = chat.language;
  }
};
function thread() {
  const written = out.of(cid).map((m) => ({ ...m, actor: "customer", voice: m.dictated }));
  const newest = chat.messages.filter((m) => m.actor !== "customer").at(-1);
  const rows = lines([...chat.messages, ...written], {
    mine: (m) => m.actor === "customer",
    read: chat.read,
    name: (m) => (m.actor === "agent" ? t("status_team") : ""),
    lang: byCode[chat.language]?.locale || "en-IN",
    more: (m) =>
      m === newest && canPlay(m)
        ? '<button class="quiet" type="button" data-listen>' + icon(playing ? "i-stop" : "i-listen") + t(playing ? "stop" : "listen") + "</button>"
        : "",
  });
  end.after(patch($("stream"), rows), "mine");
  writing();
}
function controls() {
  const stopped = chat.opted_out;
  for (const id of ["hint", "bell", "language"]) $(id).hidden = stopped;
  if (document.activeElement !== $("language")) $("language").value = chat.language;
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
const hint = (text) => ($("hint").textContent = text || t("stop_hint"));
hint();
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
    hint(t("no_voice"));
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
    $("recorder").classList.toggle("working", text === t("hearing"));
    if (on) enter($("recorder"), { transform: "none" });
  },
  async start() {
    playing?.stop();
    const note = voice.own && chat.calling_agent && canRecord();
    const locale = $("spoken").value;
    const mine = (voice.busy = { cancel() {}, stop() {} });
    voice.bar(true, t("listening"));
    let text = "", trouble = "";
    try {
      const ears = note ? await recordNote() : hear(locale === "auto" ? byCode[chat.language]?.locale || "hi-IN" : locale);
      if (voice.busy !== mine) return ears.cancel();
      Object.assign(mine, { stop: ears.stop, cancel: ears.cancel });
      const heard = await ears.done;
      if (voice.busy !== mine) return;
      if (note && heard) {
        voice.bar(true, t("hearing"));
        const res = await fetch(home + "/transcribe?language=" + encodeURIComponent(locale), {
          method: "POST", headers: { ...auth, "Content-Type": heard.type }, body: heard,
        });
        if (!res.ok) {
          voice.own = false;
          throw Error("service");
        }
        text = (await res.json()).text;
      } else text = heard || "";
      if (!text) trouble = t("heard_nothing");
    } catch (e) {
      trouble =
        e.message === "service"
          ? t(Recognizer ? "voice_failed" : "voice_off")
          : t(["NotAllowedError", "NotFoundError"].includes(e.name) || e.message === "not-allowed" ? "no_mic" : "voice_failed");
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
    hint(text ? t("check_words") : trouble);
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
  '<option value="auto" data-t="chat_language">' + esc(t("chat_language")) + "</option>" +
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
const before = localStorage.getItem("relay.language." + cid); // most likely still the language
if (byCode[before]) learn(before).then(() => chat || write(before));
if (cid && key) live.start();
else nothing();
