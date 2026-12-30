/* Moving jobs along, always with a way back. */
import { get, post } from "../lib/api.js";
import { count, STAGES } from "../lib/format.js";
import { go } from "../lib/router.js";
import { refresh } from "../lib/store.js";
import { ask, toast } from "../lib/ui.js";
import { wholeProfile } from "./whole.js";

let last = "";
const SAID = { shortlist: "Shortlisted. The letter is written", skipped: "Skipped", applied: "Marked as applied", interview: "Moved to Interview. Well done", offer: "Moved to Offer. Congratulations", rejected: "Moved to Rejected", inbox: "Back in Jobs", ready: "Approved and ready to send" };
const tell = (ids, status, token, text) => { last = token || ""; toast(text, token ? { action: "Undo", onaction: undo } : {}); dispatchEvent(new CustomEvent("dossier:moved", { detail: { ids, status } })); refresh().catch(() => {}); };

export async function move(id, status) { const job = await post(`/api/jobs/${id}/status`, { status }); tell([id], status, job.undo, SAID[status] || "Moved to " + STAGES[status]); return job; }
export async function moveMany(ids, status) { const r = await post("/api/jobs/bulk", { ids, status }); tell(ids, status, r.undo, `${count(r.moved, "job")} ${status === "skipped" ? "skipped" : status === "shortlist" ? "shortlisted" : "moved to " + STAGES[status]}`); return r; }
/* Approving checks the letter first. Resolves to the job, or null when the person stopped. */
export async function approve(id) {
  if (!(await wholeProfile())) return null;
  const job = await get("/api/jobs/" + id);
  if (!job.letter && !(await ask({ title: "Approve without a letter?", text: "This job has no letter yet. Some forms don't ask for one.", ok: "Approve" }))) return null;
  if (job.claims.length && !(await ask({ title: "Check the letter first", text: `It mentions things your profile doesn't: ${job.claims.join(", ")}. If they're true, add them to your profile. If not, take them out.`, ok: "Approve anyway", cancel: "Go back" }))) return null;
  const done = await post(`/api/jobs/${id}/approve`, { claims_ok: true });
  tell([id], "ready", done.undo, SAID.ready);
  return done;
}
export async function undo() {
  if (!last) return toast("Nothing to undo");
  const token = last;
  last = "";
  try { await post("/api/undo", { token }); } catch (e) { return toast(e.code === 410 ? "That can't be undone any more" : e.message, { bad: true }); }
  toast("Undone");
  await refresh();
  dispatchEvent(new CustomEvent("dossier:moved", { detail: { ids: [], status: "undo" } }));
}
addEventListener("keydown", (e) => { if (e.key === "z" && !e.target.closest?.("input, textarea, select") && !document.querySelector("dialog[open]")) { e.preventDefault(); undo(); } });
