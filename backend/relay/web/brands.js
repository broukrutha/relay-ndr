/* Brand settings, in their own dialog. */
"use strict";
let brandData = null;
const hours = Array.from({ length: 24 }, (_, h) => [h, String(h).padStart(2, "0") + ":00"]);
for (const id of ["brandfrom", "brandto"])
  $(id).innerHTML = hours.map(([h, t]) => '<option value="' + h + '">' + t + "</option>").join("");
const actionNames = { reattempt: "Reschedule delivery", address: "Change the address", prepaid: "Switch to prepaid", rto: "Return to seller" };
function brandFill() {
  const item = brandData.items.find((b) => b.brand === $("brandpick").value);
  if (!item) return;
  const st = item.settings;
  $("brandtone").value = st.tone || "friendly";
  $("brandname").value = st.display_name || "";
  $("brandname").placeholder = item.brand;
  $("brandphotos").value = st.photos || "";
  $("brandactions").innerHTML = "<legend>Actions Relay may take</legend>" + brandData.actions
    .map((a) => '<label class="check"><input type="checkbox" name="action" value="' + a + '"' + (st.actions_enabled.includes(a) ? " checked" : "") + "> " + esc(actionNames[a] || a) + "</label>")
    .join("");
  $("brandlangs").innerHTML = "<legend>Languages for automatic actions</legend>" + brandData.languages
    .map((l) => '<label class="check"><input type="checkbox" name="lang" value="' + l + '"' + (st.languages.includes(l) ? " checked" : "") + "> " + esc(langs[l] || l) + "</label>")
    .join("");
  $("brandreminder").value = st.reminder_minutes;
  $("brandremind").value = st.remind_by;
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
    brandShow(await request(ops + "brands"));
    openDialog($("brands"));
  } catch (e) {
    toast(e.message);
  }
};
$("brandpick").onchange = brandFill;
$("brandquiet").onchange = () => ($("brandhours").hidden = !$("brandquiet").checked);
$("brandform").onsubmit = async (ev) => {
  ev.preventDefault();
  const brand = $("brandpick").value;
  const picked = (name) => [...$("brandform").querySelectorAll('input[name="' + name + '"]:checked')].map((x) => x.value);
  const quiet = $("brandquiet").checked;
  const body = {
    tone: $("brandtone").value,
    display_name: $("brandname").value.trim() || null,
    photos: $("brandphotos").value.trim() || null,
    actions_enabled: picked("action"),
    languages: picked("lang"),
    reminder_minutes: Number($("brandreminder").value),
    remind_by: $("brandremind").value,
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
    brandShow(await request(ops + "brands/" + encodeURIComponent(brand), { body, method: "PUT" }), brand);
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
    brandShow(await request(ops + "brands/" + encodeURIComponent(brand), { method: "DELETE" }), brand);
    $("brandnote").textContent = "Back to defaults for " + brand + ".";
  } catch (e) {
    $("brandnote").textContent = e.message;
  }
};
