/* Getting ready for an interview: likely questions, what you can say from your own profile, and room for your own words. */
import { h, icon, swap } from "../lib/dom.js";
import { get, put } from "../lib/api.js";
import { count } from "../lib/format.js";
import { copy, grow, guard, toast, waiting } from "../lib/ui.js";
import { write } from "./ai.js";
import { autosave } from "./job-view.js";

const GROUPS = { ai: "For this job, from the AI", you: "About you", skills: "About your skills", work: "About how you work", old: "Your earlier notes" };

export function interviewTab(body, { job, id }) {
  let dead = false, keeps = [];
  const settle = async () => { const done = await Promise.all(keeps.map((k) => k.leave())); return !done.includes(false); };
  const question = (x) => {
    const saved = h("span", { class: "quiet saved", role: "status" }), done = h("span", { class: "tag" }, "Notes");
    done.hidden = !x.note;
    const area = grow(h("textarea", { rows: 2, "aria-label": `Your notes for: ${x.q}`, placeholder: "What you want to say, in your own words", value: x.note, dir: "auto" }));
    keeps.push(autosave(area, saved, async (note) => { await put(`/api/jobs/${id}/prep`, { q: x.q, note }); done.hidden = !note.trim(); }));
    const box = h("details", { class: "ask" }, h("summary", {}, h("span", { dir: "auto" }, x.q), done, icon("down", 18)),
      h("div", { class: "askbody" }, x.why && h("p", { class: "quiet", dir: "auto" }, x.why), x.points.length > 0 && h("ul", { class: "notable" }, x.points.map((p) => h("li", { dir: "auto" }, p))), h("div", { class: "field" }, area), saved));
    box.addEventListener("toggle", () => box.open && area.fit());
    return h("li", {}, box);
  };
  const draw = (d) => {
    if (dead) return;
    keeps = [];
    const more = guard(async () => { if (!(await settle())) return; const r = await write("prep", id); if (!r || dead) return; toast(`${count(r.changed, "question")} added at the top`); draw(await get(`/api/jobs/${id}/prep`)); });
    const list = d.ask.map((x) => `- ${x}`).join("\n");
    swap(body, h("div", {},
      h("div", { class: "between" }, h("h2", {}, "Questions they may ask"), h("button", { class: "btn small", onclick: more }, d.ai ? "New questions with AI" : "Add questions with AI")),
      h("p", { class: "quiet" }, "Say your answer out loud first, then open the question. What it suggests comes from your profile and the post."),
      Object.entries(GROUPS).map(([key, name]) => { const rows = d.questions.filter((x) => x.group === key); return rows.length > 0 && h("section", {}, h("h3", {}, name), h("ul", { class: "asks" }, rows.map(question))); })),
    h("aside", { class: "beside" },
      h("section", {}, h("div", { class: "between" }, h("h3", {}, "What you can ask"), h("button", { class: "btn small", onclick: () => copy(list, "Questions copied") }, icon("copy", 16), "Copy")), h("ul", { class: "tips" }, d.ask.map((x) => h("li", { dir: "auto" }, x)))),
      h("section", {}, h("h3", {}, "Before the call"), h("ul", { class: "tips" }, h("li", {}, "Read ", h("a", { class: "link", href: `#/job/${id}/resume` }, "the resume"), " and ", h("a", { class: "link", href: `#/job/${id}/letter` }, "the letter"), " you sent. They have them open."), h("li", {}, "Check the time zone in the invitation, and test your camera and microphone."), h("li", {}, "Keep the post open: ", job.url ? h("a", { class: "link", href: job.url, target: "_blank", rel: "noopener noreferrer" }, "the job page") : "the job page", " is sometimes taken down.")))));
  };
  swap(body, waiting(6));
  get(`/api/jobs/${id}/prep`).then((d) => {
    if (dead) return;
    if (d.has_profile) return draw(d);
    swap(body, h("div", { class: "empty" }, h("h2", {}, "Fill in your profile first"), h("p", {}, "What you can say in the interview comes from it."), h("a", { class: "btn key", href: "#/profile" }, "Fill in your profile")));
  }).catch((e) => !dead && swap(body, h("div", { class: "empty" }, h("h2", {}, "The questions didn't load"), h("p", {}, e.message))));
  return async () => { const ok = await settle(); if (ok) dead = true; return ok; };
}
