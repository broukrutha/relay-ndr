/* The customer's chat. */
"use strict";
const [cid, key] = location.hash.slice(1).split(".");
auth = { Authorization: "Bearer " + key };
const home = "/api/chat/" + encodeURIComponent(cid || "");
let chat = null; // what the server last said
let dictated = false;
let playing = null; // the voice that is reading a reply aloud
let answered = 0; // the newest message this page has shown
/* Inside the company's app the chat is a sheet over the order: see embed.js.
   In another site's page a browser gives no notifications, so none are offered. */
const inside = parent !== window;
const guest = inside && (() => {
  try {
    return !parent.location.href;
  } catch {
    return true;
  }
})();
const leave = () => parent.postMessage("relay:close", "*");
$("leave").hidden = !inside;
$("leave").onclick = leave;
/* While its sheet is closed the chat rests: no call, no connection, nothing counts as read. */
addEventListener("message", ({ source, data }) => {
  if (!inside || source !== parent || !key) return;
  if (data === "relay:closed" && live.running) {
    dialer.hangUp();
    voice.cancel();
    playing?.stop();
    gone();
    live.stop();
  } else if (data === "relay:opened" && !live.running && $("nothing").hidden) live.start();
});

/* The demo desk opened this window for whoever plays both sides. One press goes back to it. */
function demoDesk() {
  try {
    return !inside && window.opener?.name.startsWith("relay-desk-") && !window.opener.closed && window.opener.name;
  } catch {
    return ""; // that tab is on another site by now
  }
}
$("toDesk").onclick = () => demoDesk() && window.open("", demoDesk())?.focus();
/* The desk asks which chats are open in this browser. A call rings aloud in one of them only. */
pages?.addEventListener("message", ({ data }) => (data.who ? chat && pages.postMessage({ here: cid }) : data.rings && dialer.hush(data.rings)));
addEventListener("pagehide", () => pages?.postMessage({ left: cid }));

/* ---- The page is written in the language of the conversation ---- */
let written = "en";
function write(code) {
  if (code === written) return;
  written = code;
  speakIn(code, ["chat", "nothing", "alerts", "ring", "toast"]);
  store.setItem("relay.language." + cid, code);
  hint();
  dialer.panel();
}

$("alertsTitle").dataset.t = "get_updates";
$("alertsText").dataset.t = "alerts_text";
dress();

const alerts = notifications({ base: () => home, scope: () => cid, button: $("bell") });
const fit = growing($("input"), $("composer"));
const end = atTheEnd($("scroll"), $("end"), $("newest"));
const out = outbox({
  async deliver({ text, ref, dictated, seen }) {
    const answer = await request(home, { body: { text, ref, dictated, seen } });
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
    $("lost").hidden = !["lost", "paused"].includes(now);
    $("lost").textContent = t(now === "paused" ? "paused" : navigator.onLine ? "connecting" : "offline_queue");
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
    // First of all in the right language. The next look then says at once that the chat is on screen.
    if (!chat) return ready.then(() => (show(next), live.look()));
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
  dialer.look();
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
  $("fromDesk").hidden = !chat.practice || !demoDesk();
  if (!before) pages?.postMessage({ here: cid });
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
function parcel() {
  const d = chat.delivery, s = chat.shipment;
  const changed = draw(
    $("parcel"),
    '<button type="button" id="more" aria-controls="details" aria-expanded="' + !$("details").hidden + '">' + picture(s.items[0]) +
      '<span class="what"><span class="top"><strong dir="auto">' + esc(s.item || t("parcel")) + "</strong>" + stateLabel(d) + "</span>" +
      '<span class="line">' + esc(stateLine(chat)) + '</span><span class="facts">' + "<span>" + facts(chat).map(esc).join(" · ") + "</span><b>" + esc(t("details")) + icon("i-more") + "</b></span></span></button>" +
      courierRow(chat),
  );
  draw($("details"), goodsList(chat) + stepList(chat, t("step_choose")) + factRows(chat));
  if (changed && answered) enter($("parcel"), { opacity: 0.35, transform: "none" });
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
  if (e.key !== "Escape" || document.querySelector("dialog[open]")) return;
  if ($("details").hidden) return inside && leave();
  unfold(false);
  $("more").focus();
});
$("input").addEventListener("focus", () => unfold(false));

/* ---- The language of the chat ---- */
$("language").innerHTML = languages.map((l) => '<option value="' + l.code + '" lang="' + l.locale + '">' + esc(l.native) + "</option>").join("");
$("language").onchange = async () => {
  try {
    show((await request(home + "/language", { body: { language: $("language").value } })).chat);
    dialer.reask();
  } catch (e) {
    toast(e.message);
    $("language").value = chat.language;
  }
};
function thread() {
  const written = out.of(cid).map((m) => ({ ...m, actor: "customer", voice: m.dictated }));
  const newest = chat.messages.filter((m) => m.actor !== "customer").at(-1);
  const said = (c) => (c.status === "missed" && !c.reason ? t("call_missed") : c.status === "ended" ? t("call_done", { time: lasted(c.seconds || 0) }) : "");
  const rows = lines([...withCalls(chat.messages, chat.calls, said), ...written], {
    mine: (m) => m.actor === "customer",
    read: chat.read,
    name: (m) => (m.actor === "agent" ? t("status_team") : ""),
    lang: byCode[chat.language]?.locale || "en-IN",
    more: (m) =>
      m === newest && !dialer.open && canPlay(m)
        ? '<button class="quiet" type="button" data-listen>' + icon(playing ? "i-stop" : "i-listen") + t(playing ? "stop" : "listen") + "</button>"
        : "",
  });
  end.after(patch($("stream"), rows), "mine");
  writing();
}
function controls() {
  const stopped = chat.opted_out, calling = dialer.live, open = dialer.open;
  $("hint").hidden = stopped || open;
  $("language").hidden = stopped;
  $("dial").hidden = open || !chat.can_call || !canCall();
  $("call").hidden = !open;
  $("bell").hidden = stopped || guest;
  if (document.activeElement !== $("language")) $("language").value = chat.language;
  $("closed").hidden = !stopped;
  if (stopped) voice.cancel();
  if (stopped || calling || !chat.asks_place) $("spot").hidden = true;
  const filling = !$("spot").hidden;
  $("composer").hidden = stopped || voice.busy || filling || (calling && !dialer.typing);
  $("mic").hidden = open || !voice.offered();
  const quiet = stopped || filling || out.of(cid).length;
  const offered = quiet ? [] : chat.choices;
  const place = !quiet && !calling && chat.asks_place && canPlace && !chat.messages.some((m) => placeCard(m.text) || /\bDIGIPIN\b/.test(m.text)) ? '<button class="choice" type="button" data-place>' + icon("i-pin") + t("use_here") + "</button>" : "";
  const answers = offered.map((c) => '<button class="choice" type="button" data-text="' + esc(c.text) + '">' + esc(c.label) + "</button>").join("");
  if (draw($("choices"), offered.length > 1 ? answers + place : place + answers)) // "Is this address right?": yes and no come first
    [...$("choices").children].forEach((el, i) => enter(el, {}, { delay: 80 + i * 40 }));
  $("choices").hidden = !offered.length && !place;
  const useful = chat.waiting_for_team || chat.human_takeover || ["booked", "confirming"].includes(chat.delivery.state);
  $("nudge").hidden = stopped || open || guest || !useful || alerts.on || store.getItem("relay.nudge." + cid) === "no" || (!pushWorks && !onIphone);
}

/* ---- Writing ---- */
function send(text, spoken = false) {
  text = text.trim();
  if (!text || !chat || chat.opted_out) return;
  playing?.stop();
  if (dialer.live) return dialer.say(text);
  out.add(cid, text, { dictated: spoken, seen: lastId(chat) });
}
$("stream").onclick = (e) => {
  const again = e.target.closest("[data-again]")?.dataset.again;
  if (again) out.retry(again);
  else if (e.target.closest("[data-listen]")) playing ? playing.stop() : listen();
};
$("choices").onclick = (e) => {
  const place = e.target.closest("[data-place]");
  if (place) return whereAmI(place);
  const text = e.target.closest("[data-text]")?.dataset.text;
  if (text) send(text);
};
/* The map's address opens in a form to complete and correct. It is sent as one message, which
   Relay reads like any other and reads back before anything changes. */
const spot = $("spot");
let digipin = "";
async function whereAmI(button) {
  button.disabled = true;
  hint(t("here_finding"));
  try {
    const found = await fillFromHere(spot, home + "/where");
    hint();
    if (!found.address) return send(spot.elements.place.value); // Relay asks for the rest
    digipin = found.digipin;
    $("spotNote").textContent = found.problem || t("place_check");
    spot.hidden = false;
    controls();
    enter(spot, { transform: "translateY(16px)" });
    spot.elements.house.focus();
  } catch (problem) {
    hint(problem.message);
  } finally {
    button.disabled = false;
  }
}
$("spotNo").onclick = () => ((spot.hidden = true), controls());
spot.onsubmit = (e) => {
  e.preventDefault();
  const { address: a, empty } = addressIn(spot);
  if (empty) return ($("spotNote").textContent = t("fill_in")), empty.focus();
  const plain = (text) => text.replace(/[,;:\n]+/g, " ");
  spot.hidden = true;
  controls();
  send(a.line1 + "\nLandmark: " + plain(a.landmark) + "\nCity: " + plain(a.city) + "\nPIN: " + a.pincode + "\nDIGIPIN " + digipin.replace(/^(...)(...)/, "$1-$2-"));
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

$("dial").onclick = () => dialer.start();

/* ---- Updates ---- */
$("bell").onclick = $("nudgeYes").onclick = () => alerts.open();
$("alerts").addEventListener("close", () => chat && controls());
$("nudgeNo").onclick = () => {
  store.setItem("relay.nudge." + cid, "no");
  controls();
};

addEventListener("hashchange", () => location.reload()); // another chat's link in the same tab
const before = store.getItem("relay.language." + cid); // most likely still the language
if (byCode[before]) learn(before).then(() => chat || write(before));
/* The app may open the chat in the language its customer picked there. */
const picked = new URLSearchParams(location.search).get("language");
if (picked) history.replaceState(null, "", location.pathname + location.hash);
if (!cid || !key) nothing();
else if (byCode[picked]) request(home + "/language", { body: { language: picked } }).catch(() => {}).then(() => live.start());
else live.start();
