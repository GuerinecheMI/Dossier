/* Adding a job from a site Dossier can't read by itself. */
import { post } from "../lib/api.js";
import { go } from "../lib/router.js";
import { refresh } from "../lib/store.js";
import { ask, toast } from "../lib/ui.js";

export async function addJob() {
  const v = await ask({ title: "Add a job", text: "For jobs on LinkedIn, Indeed or anywhere else. It goes to your applications with a letter already written.", ok: "Add job", fields: [
    { key: "url", label: "Link to the job", type: "url", required: true, placeholder: "https://", wide: true }, { key: "title", label: "Job title", required: true }, { key: "company", label: "Company" },
    { key: "location", label: "Where", placeholder: "Worldwide" }, { key: "job_type", label: "Kind of work", options: ["", "Full-time", "Part-time", "Contract", "Internship"] }, { key: "description", label: "Text of the job post", rows: 7, hint: "Paste it in. The score and the letter are made from it" }] });
  if (!v) return;
  const r = await post("/api/jobs", v);
  if (r.new) await post(`/api/jobs/${r.id}/draft`).catch(() => {});
  toast(r.new ? "Added to your shortlist" : "You already have that job");
  await refresh();
  go("job/" + r.id);
}
