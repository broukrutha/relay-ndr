/* My orders: the list, one order, and what the customer can change in it. */
"use strict";
const API = "/api/preview";
const firstVisit = demoAccount().fresh;
const spoken = [store.getItem("relay.language"), ...navigator.languages.map((l) => l.split("-")[0])];
let language = spoken.find((code) => byCode[code]) || "en";
let account = null; // what the server last said
let making = false; // a test order is on its way
let offered = false; // the first test order was asked for
let sending = false; // a change is being sent: the page waits a moment for its result
let choice = {}; // the day and the part of the day picked for the open order
let shown = ""; // the order on the page, and what could be changed in it
let listAt = 0; // how far the list was scrolled

const all = () => (account ? [...account.orders, ...account.samples] : []);
const asked = () => location.hash.slice(1).toUpperCase(); // a tracking number needs no decoding
const find = (awb) => all().find((o) => o.awb === awb);
const waits = (o) => o.delivery.state === "missed" && o.changes.length > 0;
const capital = (x) => x.charAt(0).toLocaleUpperCase() + x.slice(1);

/* ---- The list ---- */
const actionLabel = { address: "change_address", prepaid: "pay_online", reattempt: "choose_time", rto: "return_order" };
function preferredChange(o) {
  if (o.delivery.state === "late" && o.changes.includes("reattempt")) return "reattempt";
  const need = urgent[o.shipment.reason];
  if (o.changes.includes(need)) return need;
  if (!waits(o)) return "";
  return o.changes.includes("reattempt") ? "reattempt" : o.changes[0];
}
function row(o, lead) {
  const act = waits(o);
  return (
    '<li class="' + (act ? (lead ? "act lead" : "act") : "") + '"><a href="#' + esc(o.awb) + '">' + picture(o.shipment.items[0]) + '<span class="words">' + stateLabel(o.delivery) +
    '<strong><bdi>' + esc(o.shipment.item || t("parcel")) + "</bdi></strong><span class=\"line\">" + esc(stateLine(o)) + (o.unread ? "<b>" + o.unread + '<span class="hide"> ' + esc(t("new_message")) + "</span></b>" : "") + "</span><small>" +
    [o.shipment.brand, o.awb && "•••• " + o.awb.slice(-4), ...facts(o)].filter(Boolean).map(esc).join(" · ") + "</small></span>" +
    (act ? '<span class="button primary">' + esc(t(actionLabel[preferredChange(o)] || "choose_time")) + "</span>" : icon("i-more")) + "</a></li>"
  );
}
function list() {
  const orders = all();
  const rows = [...orders.filter(waits), ...orders.filter((o) => !waits(o))].map((o, i) => [o.awb, row(o, !i)]);
  if (making || !account) rows.unshift(...["a", "b", "c"].slice(account ? 2 : 0).map((k) => ["ghost " + k, '<li class="ghost"><i></i></li>']));
  $("orders").setAttribute("aria-busy", making || !account);
  patch($("orders"), rows, { moves: true });
}

/* ---- One order ---- */
const boxes = [...document.querySelectorAll("#changes details")];
const urgent = { ADDRESS_ISSUE: "address", COD_NOT_READY: "prepaid" };
function order(o) {
  const { delivery: d, shipment: s } = o;
  const same = shown.split(" ")[0] === o.awb;
  if (!same) {
    choice = {};
    for (const form of document.querySelectorAll("#changes form")) form.reset();
    placed();
    document.querySelector('[name="city"]').value = (s.place || "").replace(/\s*\d+$/, "");
  }
  if (!o.changes.includes("reattempt")) choice = {};
  draw($("label"), stateLabel(d));
  draw($("state"), esc(stateLine(o)));
  $("why").textContent = (d.state === "missed" ? words.noted[s.reason] : d.state === "late" && o.chat && !o.with_team && !o.changes.includes("reattempt") && t("late_text")) || "";
  $("why").hidden = !$("why").textContent;
  if ($("summary").dataset.state !== d.state || !same) {
    $("summary").dataset.state = d.state;
    $("mark").innerHTML = icon(marks[d.state]);
    $("mark").classList.toggle("fresh", same && d.state === "booked"); // agreed just now, on this page
  }
  draw(
    $("product"),
    '<div class="thing">' + picture(s.items[0]) + '<div><h2><bdi>' + esc(s.item || t("parcel")) + "</bdi></h2><p>" + [s.brand, ...facts(o)].filter(Boolean).map(esc).join(" · ") + "</p></div></div>",
  );
  $("note").textContent = o.opted_out ? t("closed") : t("with_team");
  $("note").hidden = !(o.opted_out || o.with_team);
  draw($("progress"), stepList(o, "") + courierRow(o));
  draw($("about"), (s.items.length > 1 ? goodsList(o) : "") + factRows(o));
  $("talk").hidden = !o.chat;
  if (o.chat) $("talk").href = chatLink(o);
  $("unread").hidden = !o.unread;
  $("unread").textContent = o.unread;

  $("changes").hidden = !o.changes.length;
  const best = preferredChange(o);
  const now = o.awb + " " + o.changes;
  for (const box of boxes) {
    box.hidden = !o.changes.includes(box.dataset.change);
    if (now !== shown) box.open = box.dataset.change === best;
  }
  if (best && now !== shown) $("changes").prepend(boxes.find((box) => box.dataset.change === best));
  shown = now;
  times(o);
}
/* The chat opens in the language picked here, once: after that the chat decides.
   A phone set to an Indian language counts as a choice. English is only what most phones come with. */
const wanted = () => store.getItem("relay.language") || (language === "en" ? "" : language);
function chatLink(o) {
  const picked = wanted();
  const passed = store.getItem("relay.passed." + o.awb);
  return picked && picked !== o.language && passed !== picked ? o.chat.replace("#", "?language=" + picked + "#") : o.chat;
}
$("talk").addEventListener("click", () => store.setItem("relay.passed." + asked(), wanted()));

/* ---- Choosing a day and a part of the day ---- */
function times(o) {
  if (!o.days.length) return;
  const today = dateOf(Date.now());
  const open = o.days.filter((d) => d.slots.length);
  if (!open.some((d) => d.date === choice.day)) choice = { day: open[0]?.date };
  const slots = open.find((d) => d.date === choice.day)?.slots || [];
  if (!slots.includes(choice.slot)) choice.slot = "";
  const dayText = (iso) => {
    const day = new Date(iso + "T00:00:00Z");
    return [iso === today ? t("today") : words.days[(day.getUTCDay() + 6) % 7], day.getUTCDate() + " " + words.months[day.getUTCMonth()]];
  };
  const chip = (name, value, html, off) => '<label><input type="radio" name="' + name + '" value="' + value + '"' + (off ? " disabled" : "") + "><span>" + html + "</span></label>";
  draw($("days"), open.map((d) => chip("day", d.date, esc(dayText(d.date)[0]) + "<small>" + esc(dayText(d.date)[1]) + "</small>")).join(""));
  draw($("slots"), ["morning", "afternoon", "evening"].map((slot) => chip("slot", slot, esc(capital(words.slots[slot])), !slots.includes(slot))).join(""));
  for (const input of $("changes").querySelectorAll(".chips input")) input.checked = input.value === choice[input.name];
  $("book").textContent = choice.slot ? t("confirm_time", { when: when({ date: choice.day, slot: choice.slot }) }) : t("confirm");
  $("book").disabled = !choice.slot || $("book").classList.contains("busy");
}
$("changes").addEventListener("change", (e) => {
  if (e.target.type !== "radio") return;
  choice[e.target.name] = e.target.value;
  say(e.target.form);
  times(find(asked()));
});

/* ---- Making a change ---- */
const say = (form, text) => {
  const line = form.querySelector(".bad");
  line.textContent = text || "";
  line.hidden = !text;
};
$("changes").addEventListener("submit", async (e) => {
  e.preventDefault();
  const form = e.target, button = form.querySelector(".button:not([type])"), kind = form.parentElement.dataset.change, awb = asked();
  if (button.classList.contains("busy")) return;
  const body = { change: kind, language };
  if (kind === "reattempt") Object.assign(body, { date: choice.day, slot: choice.slot });
  if (kind === "address") {
    const { address, empty } = addressIn(form);
    if (empty) return say(form, t("fill_in")), empty.focus();
    body.address = address;
  }
  say(form);
  button.classList.add("busy");
  button.disabled = sending = true;
  const slow = setTimeout(() => ((sending = false), view()), 1200); // then it shows that the courier is being asked
  try {
    keep(await request(API + "/orders/" + encodeURIComponent(awb) + "/changes", { body, localized: true, timeout: 45000 }));
    if (asked() === awb) scrollTo({ top: 0, behavior: calm.matches ? "auto" : "smooth" }); // where the answer is
  } catch (problem) {
    say(form, problem.message);
    if (problem.status === 409) live.look(); // it changed meanwhile: show what is possible now
  } finally {
    clearTimeout(slow);
    button.classList.remove("busy");
    button.disabled = sending = false;
    view();
  }
});
function keep(order) {
  const at = account.orders.findIndex((o) => o.awb === order.awb);
  if (at < 0) account.orders.unshift(order);
  else account.orders[at] = order;
  live.look();
}
/* The button says what it did, and the line under it what to check. A second press takes the exact place out again. */
function placed(now = "use_here", note = "place_private") {
  const form = $("addPlace").form, words = $("addPlace").querySelector("span");
  if (now === "use_here") (form.elements.place.value = ""), askHouse(form, false);
  $("addPlace").setAttribute("aria-pressed", now === "place_added");
  $("addPlace").disabled = now === "here_finding";
  words.textContent = t((words.dataset.t = now));
  $("placeNote").textContent = t(($("placeNote").dataset.t = note));
}
$("addPlace").hidden = !canPlace;
$("addPlace").onclick = () => {
  const form = $("addPlace").form;
  say(form);
  if (form.elements.place.value) return placed();
  placed("here_finding");
  fillFromHere(form, API + "/orders/" + encodeURIComponent(asked()) + "/where", { language }).then(
    ({ address, problem }) => {
      placed("place_added", address ? "place_check" : "place_none");
      say(form, problem);
      form.elements[address ? "house" : "line1"].focus();
    },
    (problem) => (placed(), say(form, problem.message)),
  );
};
document.querySelector("[data-keep]").onclick = (e) => unfold(e.target.closest("details"));
/* One part opens and the others close. What stands below glides to its new place. */
function unfold(box) {
  const parts = [...boxes, $("talk"), $("progress"), $("about")].filter((el) => el.offsetParent);
  const tops = parts.map((el) => el.getBoundingClientRect().top);
  const open = !box.open;
  for (const other of boxes) other.open = other === box && open;
  if (open) enter(box.querySelector("form"), { transform: "translateY(-10px)" });
  if (calm.matches) return;
  parts.forEach((el, i) => {
    const by = tops[i] - el.getBoundingClientRect().top;
    if (by && Math.abs(by) < 1200) el.animate([{ transform: "translateY(" + by + "px)" }, { transform: "none" }], { duration: 520, easing: EASE });
  });
}
$("changes").addEventListener("click", (e) => {
  const head = e.target.closest("summary");
  if (!head) return;
  e.preventDefault();
  unfold(head.parentElement);
});

/* ---- Which of the two is on the page ---- */
function view() {
  const awb = asked(), o = find(awb);
  $("order").hidden = !o;
  $("list").hidden = !!o;
  $("missing").hidden = !awb || !!o || !account || making;
  if (o) order(o);
  else shown = "";
  list();
  const calling = document.hidden && account.orders.some((x) => x.ringing); // seen in the row of tabs
  document.title = (calling ? t("call_incoming") : o?.shipment.item || t("my_orders")) + " · Dellivery";
}
/* A page comes in part by part, from the top. */
const arrive = (o) => {
  const parts = o ? [$("back"), ...document.querySelectorAll("#product, .news, #note, #changes, .side > *")] : [$("listTitle"), ...$("orders").children];
  parts.filter((el) => el.offsetParent).slice(0, 9).forEach((el, i) => enter(el, { transform: "translateY(22px)" }, { delay: i * 45, duration: 640 }));
};
const photoOf = (awb) => document.querySelector('#orders a[href="#' + CSS.escape(awb) + '"] .photo');
let before = asked();
addEventListener("hashchange", () => {
  const from = before, to = (before = asked());
  if ($("order").hidden) listAt = scrollY;
  const go = () => {
    view();
    scrollTo(0, find(to) ? 0 : listAt);
    arrive(find(to));
    if (find(to)) $("order").focus({ preventScroll: true });
    else (photoOf(from)?.parentElement || $("listTitle")).focus({ preventScroll: true });
  };
  if (!document.startViewTransition || calm.matches || document.hidden) return go();
  const name = (awb, on) => photoOf(awb)?.style.setProperty("view-transition-name", on ? "thing" : "none");
  if (find(to)) name(to, true);
  const change = document.startViewTransition(() => {
    name(to, false);
    go();
    if (!find(to)) name(from, true);
  });
  change.ready.catch(() => {}); // the window changed size on the way: the page is right, it only did not glide
  change.finished.finally(() => name(from, false));
});
history.scrollRestoration = "manual";
$("find").onsubmit = (e) => {
  e.preventDefault();
  const number = $("number").value.replace(/\s/g, "").toUpperCase();
  if (!number) return $("number").focus();
  const o = find(number) || (number.length > 3 && all().find((x) => x.awb.endsWith(number)));
  $("number").value = o ? "" : $("number").value;
  if (o || number !== asked()) location.hash = o ? o.awb : number;
};

/* ---- The language of the app ---- */
async function speak(code) {
  await learn(code);
  language = code;
  speakIn(code, ["app", "toast"]);
  $("language").value = code;
  view();
}
$("language").innerHTML = languages.map((l) => '<option value="' + l.code + '" lang="' + l.locale + '">' + esc(l.native) + "</option>").join("");
$("language").onchange = (e) => {
  store.setItem("relay.language", e.target.value);
  speak(e.target.value);
};

/* ---- The demo account ---- */
async function add(reason) {
  making = offered = true;
  $("add").disabled = true;
  $("trouble").hidden = true;
  view();
  let made = null;
  try {
    made = await request(API + "/demo", { body: { reason, language }, timeout: 45000 });
    const { awb } = made.case.shipment;
    keep(await request(API + "/orders/" + encodeURIComponent(awb)));
  } catch (problem) {
    if (!made) {
      $("troubleText").textContent = problem.message;
      $("trouble").hidden = false;
      $("retry").onclick = () => add(reason);
    }
  } finally {
    making = false;
    $("add").disabled = false;
    live.look();
    view();
  }
}
$("add").onchange = (e) => {
  const reason = e.target.value;
  e.target.value = "";
  if (asked()) location.hash = "";
  add(reason);
};

/* Relay calls about an order: its chat opens and rings there. */
const rang = new Set();
function answerRing() {
  for (const o of account.orders) {
    if (!o.ringing) rang.delete(o.awb);
    else if (!rang.has(o.awb)) {
      rang.add(o.awb);
      Relay.open(chatLink(o), { title: t("chat_with_us") });
    }
  }
}
const live = follow({
  url: API + "/orders",
  query: () => ({}),
  apply(news) {
    account = { ...account, ...news }; // only the parts that changed
    answerRing();
    if (!sending) view();
    if (!account.orders.length && !offered) add("CUSTOMER_NOT_REACHABLE");
  },
  state(now, problem) {
    $("lost").hidden = !["lost", "refused", "paused"].includes(now);
    $("lost").textContent = problem?.status ? problem.message : t(now === "paused" ? "paused" : navigator.onLine ? "connecting" : "offline");
  },
});
speak(language).then(() => live.start());
