"use strict";
/* How a booking came about, for "you booked the wrong time". Relay puts the steps next to each other,
   reads the TMS once more, and says where two of them differ. */
const proofLabel = {
  asked: (s) => (s.spoken ? "Customer said in the call" : "Customer wrote"),
  read_back: () => "Relay read back",
  agreed: () => "Customer agreed",
  chosen: () => "Customer chose on the order page",
  entered: (s) => (s.by && s.by !== "desk" ? s.by : "An operator") + " entered it for the customer",
  sent: () => "Relay sent to the TMS",
  tms: () => "The TMS has now",
};
$("events").addEventListener("click", async (e) => {
  const id = e.target.closest("[data-proof]")?.dataset.proof;
  if (!id) return;
  const at = caseUrl(cid, "proof/" + id);
  $("proofSays").className = "";
  $("proofSays").textContent = "Reading the TMS…";
  $("proofHint").textContent = $("proofSteps").textContent = "";
  $("proofCopy").hidden = true;
  $("proof").asked = at; // the answer to an earlier press does not land here
  openDialog($("proof"));
  try {
    const proof = await request(at, { timeout: 30000 });
    if ($("proof").asked === at) showProof(proof);
  } catch (problem) {
    if ($("proof").asked === at) $("proofSays").textContent = problem.message;
  }
});
function showProof({ steps, verdict, says, report }) {
  const right = steps.find((s) => s.day); // the first step that names a day: what was agreed
  $("proofSays").className = verdict === "matches" ? "fits" : ["over", "open", "unknown", "lapsed"].includes(verdict) ? "" : "differs";
  $("proofSays").textContent = says;
  $("proofSteps").innerHTML = steps
    .map((s) => {
      const what = s.day ? longDay(s.day) + ", " + slots[s.slot] : s.step === "tms" ? (!s.at ? "No answer" : s.status ? inTms(s.status) : "No next attempt") : "";
      const other = s.day && (s.day !== right.day || s.slot !== right.slot);
      const sent = s.step === "sent" && (s.times === 1 ? "Once" : s.times + " times") + (s.reference ? ", reference " + s.reference : "") +
        (s.unclear ? ". No clear reply came back, so Relay looked for this reference in the TMS." : "");
      const held = s.at && s.bookings && (s.bookings === 1 ? "1 booking" : s.bookings + " bookings") + " in the parcel's history";
      return (
        "<li" + (other ? ' class="other"' : "") + "><time>" + (s.at ? clock(s.at) : "") + "</time><div><small>" + esc(proofLabel[s.step](s)) + "</small>" +
        (what ? "<b>" + esc(what) + "</b>" : "") +
        (s.text ? '<p dir="auto">' + esc(s.text) + "</p>" : "") +
        (s.english && !what ? '<small lang="en">' + esc(s.english) + "</small>" : "") +
        (sent || held ? "<small>" + esc(sent || held) + "</small>" : "") + "</div></li>"
      );
    })
    .join("");
  $("proofHint").textContent =
    verdict === "matches" && steps[0].step === "asked"
      ? "Did the customer mean another day or time? Compare the first two lines: only there can Relay have misread them."
      : "";
  $("proofCopy").hidden = false;
  $("proofCopy").textContent = "Copy for the courier partner";
  $("proofCopy").onclick = async () => {
    try {
      await navigator.clipboard.writeText(report);
      $("proofCopy").textContent = "Copied";
    } catch {
      $("proofCopy").textContent = "Copying is not allowed here";
    }
  };
}
