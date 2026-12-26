/* The desk's failed deliveries as the TMS lists them: reading them page by page
   inside its limit, and starting chats from the list. Used by desk.js. */
"use strict";
const backlog = (() => {
  const count = (n) => Number(n).toLocaleString("en-IN");
  let feed = null; // what the server last said about the import
  let running = false;
  let goOnAt = 0; // the TMS wants a pause until then
  let failed = 0; // answers that did not come, one after the other
  let looked = 0; // only the newest answer may draw the list
  let rows = [];

  /* ---- The line above the list ---- */
  function line() {
    $("feed").hidden = !feed;
    if (!feed) return;
    const { state, read, total, waiting, repeated } = feed;
    const pause = Math.ceil((goOnAt - Date.now()) / 1000);
    const again = repeated ? ", " + count(repeated) + (repeated === 1 ? " page" : " pages") + " retried" : "";
    const [title, note, press] =
      state === "none" && !running ? ["Failed deliveries in the TMS", "Read them all, 50 at a time", "Import"]
      : state !== "done"
        ? [total ? count(read) + " of " + count(total) + " imported" : "Reading the first page",
           !running ? "Paused" : pause > 0 ? (failed ? "The TMS did not answer. Next try in " : "The TMS allows 30 requests a minute. Next page in ") + pause + " s" : "Page by page, 50 at a time" + again,
           running ? "Pause" : "Continue"]
      : [count(waiting) + " not contacted yet", count(total) + " in the TMS" + (feed.read_at ? ", read " + (ago(feed.read_at) === "now" ? "just now" : ago(feed.read_at) + " ago") : "") + again, tab === "waiting" ? "" : "View"];
    $("feedTitle").textContent = title;
    $("feedNote").textContent = note;
    $("feedGo").hidden = !press;
    $("feedGo").textContent = press;
    $("feedGo").className = press === "Import" || press === "View" ? "button primary" : "button";
    $("feedMore").hidden = tab !== "waiting";
    if (tab !== "waiting") {
      rows = []; // the next look at the list starts without "Contact these 20", which stands for what is shown
      $("contactGo").hidden = true;
    }
    $("feedCheck").hidden = state !== "done";
    $("feedBar").hidden = state === "done" || (state === "none" && !running);
    $("feedBar").max = total || 1;
    $("feedBar").value = read || 0;
  }
  setInterval(() => running && line(), 1000);

  async function read() {
    if (running) return;
    running = true;
    const known = feed?.state === "done" ? feed.waiting : null;
    line();
    try {
      while (running) {
        let wait;
        try {
          ({ wait_s: wait } = feed = await request(ops + "feed", { body: {}, timeout: 45000 }));
          failed = 0;
        } catch (e) {
          // Relay has asked for this page several times. It goes on where it stopped, up to five more times.
          if ((e.status && e.status < 500) || ++failed > 5) throw e;
          wait = 3 * failed;
        }
        if (!failed && feed.state === "done") {
          running = false;
          const fresh = known === null ? feed.waiting : Math.max(0, feed.waiting - known);
          toast(known === null ? count(feed.total) + " failed deliveries are in Relay." : fresh ? count(fresh) + " new." : "Nothing new in the TMS.",
            known === null && tab !== "waiting" ? { action: "View", press: () => showTab("waiting") } : {});
        } else goOnAt = Date.now() + wait * 1000;
        line();
        if (tab === "waiting") list();
        while (running && Date.now() < goOnAt) await new Promise((go) => setTimeout(go, 250));
      }
    } catch (e) {
      toast(e.message);
    } finally {
      running = false;
      goOnAt = failed = 0;
      line();
    }
  }

  /* ---- The deliveries nobody was contacted about ---- */
  async function list() {
    const mine = ++looked;
    renderQueue(); // the counts and the line above it
    const q = new URLSearchParams({ limit: LIMIT, offset });
    for (const id of ["reason", "language", "q"]) if ($(id).value.trim()) q.set(id, $(id).value.trim());
    let said;
    try {
      said = await request(ops + "feed?" + q);
    } catch (e) {
      if (mine === looked) toast(e.message);
      return;
    }
    if (mine !== looked || tab !== "waiting") return;
    if (!said.items.length && offset) {
      offset = Math.max(0, Math.ceil(said.found / LIMIT) - 1) * LIMIT;
      return list();
    }
    rows = said.items;
    patch(
      $("items"),
      rows.map((r) => [
        r.id,
        '<div class="ticket fresh"><b>' + esc(r.awb) + "</b><time>" + ago(r.attempted_at) + "</time>" +
          "<span>" + esc(reasons[r.reason_code] || r.reason_code) + "</span>" +
          "<small>" + esc([r.brand, byCode[r.language]?.name, r.payment_mode === "COD" && r.cod_amount ? "₹" + count(r.cod_amount) : ""].filter(Boolean).join(" · ")) + "</small>" +
          '<button class="button" type="button" data-contact="' + esc(r.id) + '" aria-label="Contact the customer of ' + esc(r.awb) + '">Contact</button></div>',
      ]),
      { animate: false },
    );
    $("none").hidden = rows.length > 0;
    $("none").textContent = filtered() ? "No deliveries match this search." : "Every failed delivery has a chat.";
    $("contactGo").hidden = !rows.length;
    $("contactGo").textContent = rows.length === 1 ? "Contact this customer" : "Contact these " + rows.length;
    $("contactGo").disabled = false;
    $("pager").hidden = said.found <= LIMIT;
    $("page").textContent = "Page " + count(offset / LIMIT + 1) + " of " + count(Math.ceil(said.found / LIMIT));
    $("prev").disabled = !offset;
    $("next").disabled = offset + LIMIT >= said.found;
  }

  async function contact(ids, button) {
    button.disabled = true;
    try {
      const { opened } = await request(ops + "feed/contact", { body: { ids }, timeout: 45000 });
      if (feed) feed.waiting -= opened.length;
      if (opened.length === 1) open_(opened[0]);
      toast(
        !opened.length ? "Somebody was faster: this customer has a chat already." : opened.length === 1 ? "Relay has written to the customer." : "Relay has written to " + opened.length + " customers.",
        opened.length > 1 ? { action: "Show", press: () => showTab("active") } : {},
      );
      if (tab === "waiting") await list();
    } catch (e) {
      toast(e.message);
    } finally {
      button.disabled = false;
    }
  }

  $("feedGo").onclick = () => {
    $("toast").hidden = true;
    if (feed.state === "done") return showTab("waiting");
    if (running) {
      running = false;
      line();
    } else read();
  };
  $("feedCheck").onclick = read;
  $("contactGo").onclick = (e) => contact(rows.map((r) => r.id), e.currentTarget);

  /* ---- Whose account this is ---- */
  const roomy = matchMedia("(min-width: 1081px)");
  const seat = () => (roomy.matches ? $("label").after($("guide"), $("account")) : $("subtitle").append($("guide"), $("account")));
  roomy.addEventListener("change", seat);
  seat();
  $("account").onclick = () => {
    store.removeItem("relay.account");
    location.reload();
  };
  $("connect").onsubmit = async (e) => {
    e.preventDefault();
    const note = $("connectNote");
    $("connectGo").disabled = true;
    note.classList.remove("bad");
    note.textContent = "Asking the TMS…";
    try {
      const { account } = await request(ops + "account", { body: { tms_api_key: $("tmsKey").value.trim() } });
      $("tmsKey").value = "";
      store.setItem("relay.account", account);
      location.replace("/desk");
    } catch (err) {
      note.textContent = err.message;
      note.classList.add("bad");
      $("connectGo").disabled = false;
    }
  };

  return {
    line,
    list,
    contact,
    heard(said) {
      if (!running) feed = said || null;
      line();
    },
  };
})();
