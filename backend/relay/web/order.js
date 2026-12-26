/* One order, written the same way in the app and in its chat. `o` holds the
   shipment, the delivery and the courier, as the server sends them. */
"use strict";
const rupees = (n) => "₹" + n.toLocaleString("en-IN");
const marks = { moving: "i-truck", missed: "i-missed", confirming: "i-wait", booked: "i-sent", late: "i-wait", delivered: "i-sent", returning: "i-return" };
const tones = { moving: "", missed: "stopped", confirming: "person", booked: "done", late: "person", delivered: "done", returning: "" };
const when = (d) => (d.date ? longDay(d.date) + (d.slot ? words.comma + words.slots[d.slot] : "") : "");
const stateName = (d) => t(d.state === "moving" ? "on_the_way" : "label_" + d.state);
const stateLabel = (d) => '<span class="label ' + tones[d.state] + '">' + esc(stateName(d)) + "</span>";
const missedOn = (s) => (s.attempted_at ? longDay(dateOf(s.attempted_at)) : "");
/* Where the parcel is, in one sentence. */
function stateLine({ shipment, delivery: d, sample }) {
  const date = d.state === "missed" ? missedOn(shipment) : d.state === "delivered" && !sample ? "" : when(d);
  const key = d.state === "moving" ? "arriving" : d.state;
  if (!date || d.state === "returning") return t(key);
  const kept = date.replace(/(\d) /g, "$1\u00a0"); // "24 Dec" stays on one line
  return t(key + "_on", { date: kept, when: kept });
}
const payment = ({ shipment: s, delivery: d }) =>
  d.payment_link ? t("link_sent") : s.cod_amount ? t("cod", { amount: rupees(s.cod_amount) }) : s.prepaid ? t("paid") : "";
const over = (d) => ["delivered", "returning"].includes(d.state);
const facts = (o) => [over(o.delivery) && o.shipment.cod_amount ? "" : payment(o), o.delivery.address_updated ? t("address_updated") : ""].filter(Boolean);
/* Who brings it. The number is a call button, never part of a message. */
function courierRow({ courier: c, delivery }) {
  if (!c || over(delivery)) return "";
  const letters = c.name.split(" ").map((w) => [...w][0]).slice(0, 2).join("");
  return (
    '<div class="courier"><span class="face" aria-hidden="true">' + esc(letters) + "</span><span><strong>" + esc(c.name) + "</strong><small>" +
    esc(t(c.example ? "person_example" : "person")) + "</small></span>" +
    (c.phone ? '<a class="button" href="tel:' + esc(c.phone) + '" aria-label="' + esc(t("call_name", { name: c.name })) + '">' + icon("i-call") + esc(t("call")) + "</a>" : "") + "</div>"
  );
}
function goodsList({ shipment: s }) {
  const one = (x) =>
    "<li>" + picture(x) + '<span><strong dir="auto">' + esc(x.name) + "</strong><small>" + esc(t("quantity", { n: x.qty })) + (x.sku ? words.comma + "<bdi>" + esc(x.sku) + "</bdi>" : "") + "</small>" +
    (x.sample ? "<small>" + esc(t("sample_photo")) + "</small>" : "") + "</span></li>";
  return s.items.length ? '<ul class="goods">' + s.items.map(one).join("") + "</ul>" : "";
}
/* What happened to the parcel, and what comes next. In the chat `todo` tells how
   to choose a new time; the app shows the courier's note at the top instead. */
function stepList({ shipment: s, delivery: d, sample }, todo) {
  const steps = (
    sample
      ? [
          ["done", t("step_shipped"), []],
          d.state === "moving" ? ["now", t("on_the_way"), [stateLine({ shipment: s, delivery: d })]] : ["done", t("step_out"), []],
          d.state === "moving" ? ["", t("step_end"), []] : ["done", t("label_delivered"), [when(d)]],
        ]
      : [
          ["missed", s.attempt_no > 1 ? t("attempt_n", { n: s.attempt_no }) : t("attempt"), [missedOn(s), (todo || d.state !== "missed") && words.noted[s.reason]]],
          {
            missed: ["now", t("step_new"), [todo]],
            confirming: ["now", t("step_new"), [when(d), t("step_wait")]],
            booked: ["done", t("step_booked"), [when(d)]],
            late: ["now", t("step_new"), [when(d), t("label_late"), todo]],
            delivered: ["done", t("step_out"), [when(d)]],
            returning: ["now", t("returning"), []],
          }[d.state],
          d.state === "delivered" ? ["done", t("label_delivered"), []] : d.state !== "returning" && ["", t("step_end"), []],
        ]
  ).filter(Boolean);
  const notes = (list) => list.filter(Boolean).map((note) => "<small>" + esc(note) + "</small>").join("");
  const keep = d.state === "booked" && d.date ? '<button class="quiet keep" type="button" data-date="' + d.date + '" data-slot="' + d.slot + '" data-item="' + esc(s.item || t("parcel")) + '">' + icon("i-day") + t("add_calendar") + "</button>" : "";
  return '<ol class="steps">' + steps.map(([state, title, more]) => '<li class="' + state + '"><strong>' + esc(title) + "</strong>" + notes(more) + (title === t("step_booked") ? keep : "") + "</li>").join("") + "</ol>";
}
/* The booked time as a calendar file, which every phone and Gmail can open. It is
   made on the device. The hours are the ones Relay plans with (policy.py). */
const HOURS = { morning: [9, 12], afternoon: [12, 16], evening: [16, 20] };
document.addEventListener("click", (e) => {
  const { date, slot, item } = e.target.closest(".keep")?.dataset || {};
  if (!date) return;
  const at = (hour) => new Date(date + "T" + String(hour).padStart(2, "0") + ":00:00+05:30").toISOString().replace(/[-:]|\.\d+/g, "");
  const plain = (text) => text.replace(/[\\;,]/g, "\\$&").replace(/\s+/g, " ");
  const file = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Dellivery//Relay//EN", "BEGIN:VEVENT", "UID:" + date + "-" + slot + "-" + crypto.randomUUID() + "@relay",
    "DTSTAMP:" + new Date().toISOString().replace(/[-:]|\.\d+/g, ""), "DTSTART:" + at(HOURS[slot][0]), "DTEND:" + at(HOURS[slot][1]),
    "SUMMARY:" + plain(t("step_booked") + ": " + item), "END:VEVENT", "END:VCALENDAR", ""].join("\r\n");
  const link = Object.assign(document.createElement("a"), { href: URL.createObjectURL(new Blob([file], { type: "text/calendar" })), download: "delivery.ics" });
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 60000);
});
function factRows(o) {
  const { shipment: s, delivery: d } = o;
  const rows = [
    ["tracking", s.awb],
    ["seller", s.brand],
    ["payment", payment(o)],
    ["going_to", s.place && (d.address_updated ? t("updated", { place: s.place }) : s.place)],
    ["row_person", o.courier || o.sample ? "" : t("person_later")],
  ].filter(([, value]) => value);
  return '<dl class="rows">' + rows.map(([name, value]) => "<div><dt>" + esc(t(name)) + "</dt><dd><bdi>" + esc(value) + "</bdi></dd></div>").join("") + "</dl>";
}
