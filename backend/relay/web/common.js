/* What the pages share: languages, the live connection, drawing without
   flicker, sound, notifications and small dialogs. */
"use strict";
const $ = (id) => document.getElementById(id);
/* Inside another site's page a browser may allow no storage at all. */
const store = (() => {
  try {
    localStorage.getItem("relay");
    return localStorage;
  } catch {
    const kept = new Map();
    return { getItem: (k) => kept.get(k) ?? null, setItem: (k, v) => kept.set(k, v), removeItem: (k) => kept.delete(k) };
  }
})();
const esc = (x) => String(x ?? "").replace(/[&<>"']/g, (c) => "&#" + c.charCodeAt(0) + ";");
const languages = JSON.parse($("languageList").textContent);
const byCode = Object.fromEntries(languages.map((l) => [l.code, l]));

/* ---- Words: customers read their own language, the desk stays in English ---- */
const english = JSON.parse($("words").textContent);
let words = english;
const t = (key, values = {}) => (words.text[key] ?? english.text[key]).replace(/\{(\w+)\}/g, (_, name) => values[name] ?? "");
/* Text that never changes by itself: data-t is the text, data-t-label the spoken name, data-t-hint the placeholder. */
function dress() {
  for (const el of document.querySelectorAll("[data-t]")) el.textContent = t(el.dataset.t);
  for (const el of document.querySelectorAll("[data-t-label]")) {
    el.setAttribute("aria-label", t(el.dataset.tLabel));
    if (el.hasAttribute("title")) el.title = t(el.dataset.tLabel);
  }
  for (const el of document.querySelectorAll("[data-t-hint]")) el.placeholder = t(el.dataset.tHint);
}
dress();
const books = { en: english };
async function learn(code) {
  for (let tries = 0; !books[code] && tries < 2; tries++)
    try {
      const res = await fetch("/chat/words/" + code + "?v=" + $("words").dataset.version, { signal: AbortSignal.timeout?.(4000) });
      if (res.ok) books[code] = await res.json();
    } catch {}
  books[code] ||= english; // the order matters more than its language
}
/* Write these parts of the page in a language it has learned. */
function speakIn(code, parts) {
  words = books[code];
  const { locale, rtl } = words === english ? byCode.en : byCode[code];
  document.documentElement.lang = locale;
  for (const id of parts) $(id).dir = rtl ? "rtl" : "ltr";
  dress();
}

/* ---- Motion: transform and opacity only, run by the compositor ---- */
const calm = matchMedia("(prefers-reduced-motion: reduce)");
const EASE = "cubic-bezier(0.16, 1, 0.3, 1)";
function enter(el, from, options) {
  if (calm.matches || document.hidden || !el.animate) return;
  el.animate([{ opacity: 0, transform: "translateY(12px)", ...from }, { opacity: 1, transform: "none" }], {
    duration: 420,
    easing: EASE,
    fill: "backwards",
    ...options,
  });
}
function openDialog(dialog) {
  if (dialog.open) return;
  dialog.showModal();
  enter(dialog, { transform: "translateY(18px) scale(0.985)" });
}
for (const dialog of document.querySelectorAll("dialog"))
  dialog.addEventListener("click", (e) => {
    const box = dialog.getBoundingClientRect(); // a click on the backdrop closes
    const inside = e.clientX >= box.left && e.clientX <= box.right && e.clientY >= box.top && e.clientY <= box.bottom;
    if (e.target.closest("[data-close]") || (e.target === dialog && !inside)) dialog.close();
  });

/* ---- Drawing: an update that changes nothing touches nothing ---- */
const drawn = new WeakMap();
function draw(el, html) {
  if (drawn.get(el) === html) return false;
  drawn.set(el, html);
  el.innerHTML = html;
  return true;
}
/* A list of [key, html]. Rows keep their element, so focus, scrolling and
   selection survive. New rows slide in and moved rows travel to their place. */
function patch(list, rows, { animate = true, moves = false } = {}) {
  const old = list.rows || new Map();
  const first = list.rows === undefined || !old.size;
  const tops = new Map();
  if (moves && !first && !calm.matches)
    for (const [key, row] of old) tops.set(key, row.el.offsetTop);
  const next = new Map();
  const added = [];
  let spot = list.firstElementChild;
  for (const [key, html] of rows) {
    let row = old.get(key);
    if (!row) {
      const box = document.createElement("template");
      box.innerHTML = html;
      row = { el: box.content.firstElementChild, html };
      added.push(row.el);
    } else if (row.html !== html) {
      const box = document.createElement("template");
      box.innerHTML = html;
      const fresh = box.content.firstElementChild;
      const focused = row.el === document.activeElement;
      if (row.el === spot) spot = fresh;
      row.el.replaceWith(fresh);
      row = { el: fresh, html };
      if (focused) fresh.focus({ preventScroll: true });
    }
    next.set(key, row);
    if (row.el === spot) spot = spot.nextElementSibling;
    else list.insertBefore(row.el, spot);
  }
  for (const [key, row] of old) if (!next.has(key)) row.el.remove();
  list.rows = next;
  if (!animate || first) return added;
  added.slice(-8).forEach((el, i) => enter(el, {}, { delay: i * 50 }));
  for (const [key, top] of tops) {
    const row = next.get(key);
    const by = row ? top - row.el.offsetTop : 0;
    if (by && Math.abs(by) < 1500)
      row.el.animate([{ transform: "translateY(" + by + "px)" }, { transform: "none" }], { duration: 520, easing: EASE });
  }
  return added;
}
/* A product's photo, or a plain parcel where there is none. */
const noPhoto = new Set(); // addresses that gave no picture
const picture = (item) =>
  '<span class="photo">' + (item?.photo && !noPhoto.has(item.photo) ? '<img src="' + esc(item.photo) + '" alt="' + esc(item.name) + '" decoding="async">' : icon("i-box")) + "</span>";
addEventListener("error", (e) => {
  if (!e.target.matches?.(".photo img")) return;
  noPhoto.add(e.target.getAttribute("src"));
  e.target.outerHTML = icon("i-box");
}, true);
/* The first time a photo arrives, it fades into its panel. */
const shownPhoto = new Set();
addEventListener("load", (e) => {
  if (!e.target.matches?.(".photo img") || shownPhoto.has(e.target.src)) return;
  shownPhoto.add(e.target.src);
  enter(e.target, { transform: "scale(1.05)" }, { duration: 700 });
}, true);
const phone = (number) => number.replace(/^(\+91)(\d{5})(\d{5})$/, "$1 $2 $3");

const icon = (name) => '<svg class="icon" aria-hidden="true"><use href="#' + name + '"></use></svg>';

/* ---- Time, always the courier's: IST ---- */
const IST = { timeZone: "Asia/Kolkata" };
const clock = (x) => new Date(x).toLocaleTimeString("en-IN", { ...IST, hour: "2-digit", minute: "2-digit", hour12: false });
const dateOf = (x) => new Date(x).toLocaleDateString("en-CA", IST); // 2027-01-09
function longDay(iso) {
  const day = new Date(iso + "T00:00:00Z"); // written as in Relay's messages, whatever the browser knows
  return words.days[(day.getUTCDay() + 6) % 7] + words.comma + day.getUTCDate() + " " + words.months[day.getUTCMonth()];
}
function dayName(iso) {
  const today = dateOf(Date.now());
  const yesterday = dateOf(Date.now() - 864e5);
  return iso === today ? t("today") : iso === yesterday ? t("yesterday") : longDay(iso);
}

/* ---- Requests ---- */
class Problem extends Error {
  constructor(text, status) {
    super(text);
    this.status = status;
  }
}
let auth = {}; // set by the page
/* The demo account: a random key, kept in this browser, that opens only its own test orders. */
function demoAccount() {
  let key = store.getItem("relay.practice");
  const fresh = !/^demo_[a-f0-9]{32}$/.test(key || "");
  if (fresh) store.setItem("relay.practice", (key = "demo_" + newRef()));
  auth = { Authorization: "Bearer " + key };
  return { fresh };
}
async function request(url, { body, method, signal, keepalive, localized, timeout = 30000 } = {}) {
  const limit = AbortSignal.timeout ? AbortSignal.timeout(timeout) : undefined;
  let res;
  try {
    res = await fetch(url, {
      method: method || (body === undefined ? "GET" : "POST"),
      headers: { ...auth, ...(body === undefined ? {} : { "Content-Type": "application/json" }) },
      body: body === undefined ? undefined : JSON.stringify(body),
      cache: "no-store",
      keepalive,
      signal: signal || limit,
    });
  } catch (e) {
    if (signal?.aborted) throw e;
    throw new Problem(navigator.onLine ? t("no_answer") : t("offline"), 0);
  }
  if (res.status === 204) return null;
  const data = await res.json().catch(() => null);
  if (res.ok && data) return data;
  const why = data?.detail; // in English, unless the page asked for its own language
  throw new Problem((localized || words === english) && typeof why === "string" && why.includes(" ") ? why : t(res.status === 429 ? "too_many" : "wrong"), res.status);
}
const newRef = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, "0")).join("");

/* ---- The live connection ----
   One request at a time. The server holds it until something on this page
   changes, then answers with the parts that did. A page in the background, or
   one nobody has touched for a while, checks in now and then instead. Where every
   look wakes a free database, a page left alone for hours pauses until somebody
   comes back (Settings.page_pause_minutes). */
const HOLD_S = 25;
const IDLE_MS = 5 * 60 * 1000;
const ALONE_MS = Number(document.body.dataset.pause) * 60 * 1000 || Infinity;
function follow({ url, query, apply, state }) {
  let since = "", turn = 0, timer = 0, failures = 0, held = null, touched = Date.now(), stopped = true, paused = false;
  const resting = () => document.hidden || Date.now() - touched > IDLE_MS;
  const alone = () => Date.now() - touched > ALONE_MS;
  async function look() {
    clearTimeout(timer);
    held?.abort();
    if (stopped) return;
    const mine = ++turn;
    const control = (held = new AbortController());
    const wait = since && !resting() && !failures && !paused ? HOLD_S : 0; // after trouble or a pause, a quick look first
    paused = false;
    const guard = setTimeout(() => control.abort(), (wait + 20) * 1000); // a line that died without a word
    const asked = performance.now();
    let pause = 0;
    try {
      const q = new URLSearchParams({ ...query(), since, wait });
      const news = await request(url + "?" + q, { signal: control.signal });
      if (mine !== turn) return;
      failures = 0;
      if (news) {
        since = news.version;
        apply(news, q);
      }
      if (mine !== turn) return; // apply asked for something else
      state(resting() ? "resting" : "live");
      if (resting()) pause = document.hidden ? 20000 : 10000;
      else pause = Math.max(0, 250 - (performance.now() - asked));
    } catch (e) {
      if (mine !== turn) return;
      if ([401, 403, 404].includes(e.status)) {
        stopped = true;
        return state("refused", e);
      }
      failures += 1;
      pause = Math.min(15000, 400 * 2 ** failures) * (0.7 + Math.random() * 0.6);
      if (failures > 1 || !navigator.onLine) state("lost", e);
    } finally {
      clearTimeout(guard);
      if (mine === turn && !stopped) {
        if ((paused = alone())) state("paused");
        else timer = setTimeout(look, pause);
      }
    }
  }
  const awake = () => {
    const rested = resting();
    touched = Date.now();
    if (rested && !document.hidden) look();
  };
  for (const kind of ["pointerdown", "pointermove", "keydown", "focus"]) addEventListener(kind, awake, { passive: true });
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) touched = Date.now();
    look();
  });
  addEventListener("online", look);
  addEventListener("offline", () => {
    failures ||= 1;
    state("lost");
  });
  addEventListener("pageshow", (e) => e.persisted && look());
  return {
    start() {
      stopped = false;
      since = ""; // everything again, also after signing in anew
      look();
    },
    stop() {
      stopped = true;
      turn += 1;
      clearTimeout(timer);
      held?.abort();
    },
    look, // ask again now, for example with another filter
    get running() {
      return !stopped;
    },
  };
}
/* Tell the other side that somebody is writing, at most every three seconds. */
function typist(send) {
  let last = 0;
  const typed = () => {
    if (Date.now() - last < 3000) return;
    last = Date.now();
    send();
  };
  typed.again = () => (last = 0); // that message is stored: the next key begins a new one
  return typed;
}

/* ---- Sound: two soft notes, made here ---- */
let speaker = null;
addEventListener("pointerdown", () => {
  try {
    speaker ||= new AudioContext();
    if (speaker.state === "suspended") speaker.resume();
  } catch {}
}, { passive: true });
/* A window that the desk just opened may not make a sound before it is pressed
   once: until then it borrows the desk's. */
window.relaySound = () => (speaker?.state === "running" ? speaker : null);
function anySound() {
  try {
    return window.relaySound() || window.opener?.relaySound?.() || null;
  } catch {
    return null;
  }
}
const soundOn = () => store.getItem("relay.sound") !== "off";
function chime() {
  if (!soundOn() || !speaker || speaker.state !== "running") return;
  [[660, 0], [880, 0.09]].forEach(([pitch, at]) => {
    const start = speaker.currentTime + at;
    const tone = speaker.createOscillator();
    const volume = speaker.createGain();
    tone.frequency.value = pitch;
    volume.gain.setValueAtTime(0.0001, start);
    volume.gain.exponentialRampToValueAtTime(0.09, start + 0.015);
    volume.gain.exponentialRampToValueAtTime(0.0001, start + 0.28);
    tone.connect(volume).connect(speaker.destination);
    tone.start(start);
    tone.stop(start + 0.3);
  });
}

/* ---- Notifications: this device, and email ---- */
const pushWorks = "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
const onIphone = /iPhone|iPad/.test(navigator.userAgent) || (navigator.maxTouchPoints > 1 && /Macintosh/.test(navigator.userAgent));
const bytes = (text) => Uint8Array.from(atob(text.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));
function notifications({ base, scope, button }) {
  const flag = () => "relay.push." + scope();
  const sheet = $("alerts");
  let known = null;
  const current = async () => (await (await navigator.serviceWorker.getRegistration("/"))?.pushManager.getSubscription()) || null;
  const plain = (sub) => {
    const { endpoint, keys } = sub.toJSON();
    return { endpoint, p256dh: keys.p256dh, auth: keys.auth };
  };
  async function hereOn() {
    return pushWorks && Notification.permission === "granted" && store.getItem(flag()) === "on" && !!(await current());
  }
  async function show() {
    const on = await hereOn().catch(() => false);
    const blocked = pushWorks && Notification.permission === "denied";
    $("pushSwitch").checked = on;
    $("pushSwitch").disabled = !pushWorks || (blocked && !on);
    $("pushNote").textContent = on
      ? t("push_on")
      : !pushWorks
        ? t(onIphone ? "push_iphone" : "push_none")
        : t(blocked ? "push_blocked" : "push_off");
    $("soundSwitch").checked = soundOn();
    const email = known;
    $("emailPart").hidden = !email;
    if (email) {
      $("emailOff").hidden = email.email_offered;
      $("emailOn").hidden = !email.email_on;
      $("emailTo").textContent = email.email_on ? email.email : "";
      const pending = email.email_offered && !email.email_on && $("codeForm").dataset.sent === "yes";
      $("codeForm").hidden = !pending;
      $("emailForm").hidden = !email.email_offered || email.email_on || pending;
    }
    button?.classList.toggle("on", on || !!email?.email_on);
  }
  const say = (id, text, bad) => {
    $(id).textContent = text || "";
    $(id).classList.toggle("bad", !!bad);
  };
  async function load() {
    known = await request(base() + "/alerts");
    await show();
  }
  async function turnOn() {
    if ((await Notification.requestPermission()) !== "granted") throw new Problem(t("push_refused"));
    known ||= await request(base() + "/alerts");
    await navigator.serviceWorker.register("/sw.js");
    const worker = await navigator.serviceWorker.ready;
    const key = bytes(known.push_key);
    let sub = await worker.pushManager.getSubscription();
    const its = sub?.options?.applicationServerKey;
    if (sub && its && String(new Uint8Array(its)) !== String(key)) {
      await sub.unsubscribe(); // made for another server key
      sub = null;
    }
    try {
      sub ||= await worker.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key });
    } catch {
      throw new Problem(t("push_unreached"));
    }
    known = await request(base() + "/alerts/push", { body: plain(sub) });
    store.setItem(flag(), "on");
  }
  async function turnOff() {
    const sub = await current();
    store.removeItem(flag());
    if (sub) known = await request(base() + "/alerts/push/off", { body: plain(sub) });
  }
  const during = async (control, note, job) => {
    control.disabled = true;
    say(note);
    try {
      await job();
    } catch (e) {
      say(note, e.message, true);
    } finally {
      control.disabled = false;
      const text = $(note).textContent, bad = $(note).classList.contains("bad");
      await show();
      if (bad) say(note, text, true);
    }
  };
  $("pushSwitch").onchange = (e) => during(e.target, "pushNote", e.target.checked ? turnOn : turnOff);
  $("soundSwitch").onchange = (e) => {
    store.setItem("relay.sound", e.target.checked ? "on" : "off");
    chime();
  };
  $("emailForm").onsubmit = (e) => {
    e.preventDefault();
    during(e.submitter || $("sendCode"), "emailNote", async () => {
      known = await request(base() + "/alerts/email", { body: { address: $("address").value.trim() } });
      $("codeForm").dataset.sent = "yes";
      say("emailNote", t("code_sent", { address: known.sent_to }));
    }).then(() => $("codeForm").hidden || $("code").focus());
  };
  $("codeForm").onsubmit = (e) => {
    e.preventDefault();
    during(e.submitter || $("useCode"), "emailNote", async () => {
      try {
        known = await request(base() + "/alerts/email/confirm", { body: { code: $("code").value.trim() } });
      } catch (e) {
        throw e.status === 409 && words !== english ? new Problem(t("code_wrong"), 409) : e;
      }
      $("codeForm").dataset.sent = "";
      $("code").value = $("address").value = "";
    });
  };
  $("otherAddress").onclick = () => {
    $("codeForm").dataset.sent = "";
    say("emailNote");
    show().then(() => $("address").focus());
  };
  $("emailStop").onclick = (e) =>
    during(e.target, "emailNote", async () => {
      known = await request(base() + "/alerts/email/off", { body: {} });
    });
  return {
    async open() {
      openDialog(sheet);
      say("emailNote");
      await show();
      try {
        await load();
      } catch (e) {
        say("emailNote", e.message, true);
      }
    },
    /* A browser may renew its address for notifications: register it again. */
    async renew() {
      try {
        if (!(await hereOn())) return;
        await request(base() + "/alerts/push", { body: plain(await current()) });
        button?.classList.add("on");
      } catch {}
    },
    get on() {
      return !!button?.classList.contains("on");
    },
  };
}

/* A phone's keyboard takes space from the page: the chat gives way, not the newest message. */
const fitRoom = () => document.documentElement.style.setProperty("--room", Math.round(window.visualViewport?.height || innerHeight) + "px");
(window.visualViewport || window).addEventListener("resize", fitRoom);

/* ---- Messages, the same on both sides ---- */
/* Rows for patch(). `mine` says which side wrote a message, `read` up to where
   the other side has read, `more` adds to a row, `below` to a message. */
/* A call stands after what was said in it. */
function withCalls(messages, calls, say) {
  const all = [...messages];
  for (const call of calls) {
    const note = say(call);
    const at = note ? all.findIndex((m) => new Date(m.at) > new Date(call.at)) : 0;
    if (note) all.splice(at < 0 ? all.length : at, 0, { id: call.id, at: call.at, note });
  }
  return all;
}
/* The device's own position as one message, "📍 12.971600, 77.594600". It is read only
   when the customer asks for it, and refused when it is too vague to help a courier. */
const ROUGH_M = 150;
const canPlace = "geolocation" in navigator && isSecureContext;
const whereIAm = () =>
  new Promise((done, failed) =>
    navigator.geolocation.getCurrentPosition(
      ({ coords: c }) => (c.accuracy > ROUGH_M ? failed(new Error(t("place_rough"))) : done("📍 " + c.latitude.toFixed(6) + ", " + c.longitude.toFixed(6))),
      () => failed(new Error(t("place_off"))),
      { enableHighAccuracy: true, timeout: 15000, maximumAge: 0 },
    ),
  );
/* "Use my current location" in an address form. The exact place goes along with the address, and
   the server asks a map for the street, a landmark, the city and the PIN code. Nobody but the
   customer knows the number of the house, so the form then asks for it in a field of its own. */
async function fillFromHere(form, url, more) {
  const at = await whereIAm();
  const [lat, lon] = at.match(/-?\d+\.\d+/g).map(Number);
  const found = await request(url, { body: { lat, lon, ...more }, timeout: 20000 }).catch(() => ({}));
  form.elements.place.value = at;
  for (const [name, value] of Object.entries(found.address || {})) if (value) form.elements[name].value = value;
  nameMap(form.querySelector("[data-map]"), found.map);
  askHouse(form, !!found.address);
  return found;
}
/* The map that the address came from is named beside it. Ola's terms ask for the same link. */
function nameMap(link, map) {
  link.textContent = { osm: "© OpenStreetMap contributors", ola: "Ola Maps" }[map] || link.textContent;
}
function askHouse(form, apart) {
  const house = form.elements.house.closest("label"), street = form.elements.line1.previousElementSibling;
  house.hidden = !apart;
  if (!apart) form.elements.house.value = "";
  street.textContent = t((street.dataset.t = apart ? "address_street" : "address_line"));
}
/* The address as it was typed, or the first field that is still empty. */
function addressIn(form) {
  const { house, ...address } = Object.fromEntries([...new FormData(form)].map(([name, value]) => [name, value.trim()]));
  const asked = ["house", "line1", "landmark", "city", "pincode"].map((name) => form.elements[name]);
  const empty = asked.find((input) => !input.closest("[hidden]") && !input.value.trim());
  if (house) address.line1 = house + ", " + address.line1;
  return { address, empty };
}
function placeCard(text) {
  const at = /^📍 (-?\d+\.\d+), (-?\d+\.\d+)$/.exec(text);
  return at && '<p class="spot">' + icon("i-pin") + "<span>" + t("place_shared") + '<a href="https://www.google.com/maps?q=' + at[1] + "," + at[2] + '" target="_blank" rel="noopener noreferrer">' + t("open_map") + "</a></span></p>";
}
const lasted = (seconds) => Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0");
function lines(messages, { mine, read, name, lang, more = () => "", below = () => "" }) {
  const rows = [];
  let day = "", last = null;
  for (const m of messages) {
    const its = dateOf(m.at);
    if (its !== day) {
      rows.push(["day " + its, '<p class="day">' + dayName(its) + "</p>"]);
      last = null;
    }
    day = its;
    if (m.note) {
      rows.push([m.id, '<p class="called">' + icon("i-call") + esc(m.note) + "<time>" + clock(m.at) + "</time></p>"]);
      last = null;
      continue;
    }
    if (m.blocked && m.actor === "agent") {
      rows.push([m.ref, '<div class="blockedReply" role="alert"><strong>Not sent</strong><p>' + esc(m.why) +
        '</p><button type="button" class="quiet" data-edit="' + esc(m.ref) + '">Edit reply</button>' +
        '<button type="button" class="quiet" data-discard="' + esc(m.ref) + '">Discard</button></div>']);
      last = null;
      continue;
    }
    const own = mine(m);
    const follows = last && last.actor === m.actor && new Date(m.at) - new Date(last.at) < 3e5;
    const [mark, word] =
      !own || m.state === "failed" ? [] : m.state === "sending" ? ["i-wait", t("sending")] : m.id <= read ? ["i-read", t("read")] : ["i-sent", t("sent")];
    const from = follows ? "" : name(m);
    rows.push([
      m.ref || m.id,
      '<div class="line ' + m.actor + (own ? " mine" : "") + (follows ? " follows" : "") + '"><div class="bubble">' +
        (from ? "<b>" + esc(from) + "</b>" : "") +
        (placeCard(m.text) || '<p dir="auto"' + (m.actor === "bot" ? ' lang="' + esc(lang) + '"' : "") + ">" + esc(m.text) + below(m) + "</p>") +
        '<span class="meta">' + (m.voice || m.channel === "voice" ? icon("i-mic") + '<span class="hide">' + t("by_voice") + "</span>" : m.email || m.channel === "email" ? icon("i-mail") + '<span class="hide">' + t("by_email") + "</span>" : "") + clock(m.at) +
        (mark ? '<span title="' + esc(word) + '">' + icon(mark) + '<span class="hide">' + word + "</span></span>" : "") + "</span></div>" +
        (m.state === "failed" ? '<button class="again" type="button" data-again="' + m.ref + '">' + esc(m.why || t("not_sent")) + " <u>" + t("again") + "</u></button>" : "") +
        more(m) +
        "</div>",
    ]);
    last = m;
  }
  return rows;
}
/* Stay at the newest message, unless the reader scrolled up. Text that grows
   when its font arrives, or a box that shrinks, is not the reader scrolling. */
function atTheEnd(box, end, button) {
  let there = true;
  const go = () => {
    box.scrollTop = box.scrollHeight;
    there = true;
    button.hidden = true;
  };
  new IntersectionObserver(
    ([seen]) => {
      if (!box.clientHeight) return; // not on the page yet
      there = seen.isIntersecting;
      if (there) button.hidden = true;
    },
    { root: box, rootMargin: "0px 0px 120px 0px" },
  ).observe(end);
  const sizes = new ResizeObserver(() => there && go());
  for (const part of [box, ...box.children]) sizes.observe(part);
  button.onclick = go;
  return {
    go,
    /* After patch(): follow what was added, or offer to. */
    after(added, own) {
      if (there || added.some((el) => el.classList.contains(own))) go();
      else if (added.some((el) => el.classList.contains("line"))) {
        button.hidden = false;
        enter(button);
      }
    },
    get there() {
      return there;
    },
  };
}
/* Shown at once, sent in order, stored once: a resend carries the same ref. */
function outbox({ deliver, changed }) {
  let items = [], busy = false;
  async function work() {
    if (busy) return;
    busy = true;
    for (let next; (next = items.find((m) => m.state === "sending")); ) {
      try {
        await deliver(next);
        items = items.filter((m) => m !== next);
      } catch (e) {
        next.tries += 1;
        if ((e.status === 0 || e.status >= 500) && next.tries < 4) {
          await new Promise((go) => setTimeout(go, 900 * next.tries));
          continue;
        }
        // What was written after it waits too, so nothing arrives out of order.
        const lost = e.status === 0 || e.status >= 500;
        next.blocked = e.status === 422;
        for (const m of items)
          if (m.state === "sending" && m.to === next.to) Object.assign(m, { state: "failed", lost, why: lost ? "" : e.message });
      }
      changed();
    }
    busy = false;
  }
  return {
    of: (to) => items.filter((m) => m.to === to),
    discard(ref) {
      items = items.filter((m) => m.ref !== ref || m.state !== "failed");
      changed();
    },
    get sending() {
      return items.some((m) => m.state === "sending");
    },
    add(to, text, extra) {
      items.push({ to, text, ref: newRef(), at: new Date().toISOString(), state: "sending", tries: 0, ...extra });
      changed();
      work();
    },
    stored(refs) {
      items = items.filter((m) => !refs.has(m.ref));
    },
    /* One message by its ref, or everything a lost connection held back. */
    retry(ref) {
      const again = items.filter((m) => m.state === "failed" && (ref ? m.ref === ref : m.lost));
      if (!again.length) return;
      for (const m of again) Object.assign(m, { state: "sending", tries: 0 });
      changed();
      work();
    },
  };
}

/* ---- A line at the bottom that goes away by itself ---- */
let toastTimer = 0;
function toast(text, { strong, action, press } = {}) {
  const box = $("toast");
  clearTimeout(toastTimer);
  box.innerHTML = "<span>" + (strong ? "<b>" + esc(strong) + "</b> " : "") + esc(text) + "</span>" + (action ? '<button class="button" type="button">' + esc(action) + "</button>" : "");
  box.hidden = false;
  enter(box, { transform: "translateY(20px)" });
  if (action)
    box.querySelector("button").onclick = () => {
      box.hidden = true;
      press();
    };
  toastTimer = setTimeout(() => (box.hidden = true), 7000);
}

/* ---- Relay's pages in this browser: the desk, and the customers' chats ---- */
const pages = "BroadcastChannel" in window ? new BroadcastChannel("relay") : null;

/* ---- A text box that grows with its text ---- */
function growing(box, form) {
  const fit = () => {
    box.style.height = "auto";
    const tall = box.scrollHeight + 2;
    box.style.height = Math.min(tall, 140) + "px";
    box.style.overflowY = tall > 140 ? "auto" : "hidden"; // no scroll bar while everything shows
  };
  box.addEventListener("input", fit);
  box.addEventListener("keydown", (e) => {
    // Enter sends with a keyboard; on a phone it starts a new line, as people expect.
    if (e.key !== "Enter" || e.shiftKey || e.isComposing || matchMedia("(pointer: coarse)").matches) return;
    e.preventDefault();
    form.requestSubmit();
  });
  return fit;
}
