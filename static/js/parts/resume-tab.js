/* The resume made for one job, on the page it will be printed on. Pointing at an item offers to leave it out. */
import { h, icon, swap } from "../lib/dom.js";
import { get, post, put } from "../lib/api.js";
import { profile } from "../lib/store.js";
import { write } from "./ai.js";
import { ask, guard, toast, waiting } from "../lib/ui.js";
import { bars } from "./job-bits.js";

const grade = (n) => (n >= 85 ? "Strong for this job" : n >= 70 ? "Good for this job" : n >= 50 ? "Can be stronger" : "Needs work");

export function sheet(doc, tools = () => null) {
  const link = (c) => (/^(https?:\/\/|mailto:)/.test(c.url || "") ? h("a", { href: c.url, target: "_blank", rel: "noopener noreferrer" }, c.text) : h("span", {}, c.text));
  return h("div", { class: "a4 cv" }, h("h2", { class: "name", dir: "auto" }, doc.name || "Your name"), h("p", { class: "contact" }, (doc.contact || []).flatMap((c, i) => [i > 0 && " | ", link(c)])),
    doc.headline && h("p", { class: "headline", dir: "auto" }, doc.headline),
    (doc.sections || []).map((s) => h("section", {}, h("h3", {}, s.title), (s.paragraphs || []).map((x) => h("p", { dir: "auto" }, x)), (s.lines || []).map((x) => h("p", { dir: "auto" }, x.label && h("b", {}, x.label + ": "), x.text)),
      (s.entries || []).map((x) => h("div", { class: "entry", dir: "auto" }, tools(x), h("div", { class: "top" }, h("b", {}, x.title), h("span", {}, x.side)), x.sub && h("p", { class: "sub" }, x.sub), x.text && h("p", {}, x.text), x.bullets?.length > 0 && h("ul", {}, x.bullets.map((b) => h("li", {}, b))))))));
}

export function resumeTab(body, { job, id, reload }) {
  let made, dead = false, all = false;
  const save = async (change) => {
    const next = Object.keys(change).length ? { ...made.choices, ...change } : {};
    take(await put(`/api/jobs/${id}/resume`, next));
  };
  const take = (r) => {
    if (r.status !== job.status) { toast("Back in your shortlist, so you can approve the new resume"); return reload(); }
    made = r; draw();
  };
  const answer = async (body) => {
    const was = made.score.score;
    if (body.accept && made.approved && !(await ask({ title: "Change an approved resume?", text: "The job goes back to your shortlist, so you can approve the new resume.", ok: "Change it" }))) return;
    await take(await post(`/api/jobs/${id}/offers`, body));
    if (body.accept && !dead) toast(made.score.score > was ? `Resume changed. Its score went from ${was} to ${made.score.score}` : "Resume changed");
  };
  const without = (list, x) => (list || []).filter((y) => y !== x);
  const hide = (x) => save({ hide: [...without(made.choices.hide, x.id), x.id], show: without(made.choices.show, x.id) });
  const show = (x) => save({ show: [...without(made.choices.show, x.id), x.id], hide: without(made.choices.hide, x.id) });
  const wording = guard(async () => {
    const summary = (made.doc.sections.find((s) => s.title === "Summary")?.paragraphs || []).join(" ");
    const v = await ask({ title: "Your wording for this job", text: "Only this resume changes. Your profile stays as it is.", ok: "Save", fields: [{ key: "headline", label: "Headline", value: made.doc.headline, wide: true }, { key: "summary", label: "Summary", rows: 5, value: summary }] });
    if (!v) return;
    const change = {};
    if (v.headline !== made.doc.headline) change.headline = v.headline;
    if (v.summary !== summary) change.summary = v.summary;
    if (Object.keys(change).length) { await save(change); toast("Resume saved"); }
  });
  const tailor = guard(async () => {
    const r = await write("cv", id);
    if (!r || dead) return;
    toast(r.changed ? `${r.changed === 1 ? "1 suggestion" : r.changed + " suggestions"} to go through. Nothing changes until you use one` : "The AI found nothing it could improve without adding to your facts");
    made = await get(`/api/jobs/${id}/resume`); draw();
  });
  const mine = (old) => { const { [old]: _, ...rest } = made.choices.rewrite; return save({ rewrite: rest }); };
  const draw = () => {
    if (dead) return;
    const sent = made.approved && made.status !== "ready", n = made.notes, kept = n.kept.filter((x) => x.kind !== "skill"), changed = Object.values(made.choices || {}).some((x) => (x && typeof x === "object" ? Object.keys(x).length : x)), reworded = Object.entries(made.choices?.rewrite || {});
    const tools = (x) => { const k = !sent && kept.find((y) => y.name === x.title); return k && h("button", { class: "btn small leave", onclick: guard(() => hide(k)), "aria-label": `Leave out ${k.name}` }, icon("close", 15), "Leave out"); };
    const list = (name, rows, act) => rows.length > 0 && h("section", {}, h("h3", {}, name), h("ul", { class: "picks" }, rows.map((x) => h("li", {}, h("div", {}, h("b", { dir: "auto" }, x.name), x.why && h("small", {}, x.why)), act?.(x)))));
    const offers = made.offers || [], s = made.score;
    const offer = (x) => h("li", {}, h("p", { class: "about" }, h("b", { dir: "auto" }, x.about), h("small", {}, x.why)),
      h("div", { class: "reword" }, h("div", {}, h("small", {}, "Now"), h("p", { dir: "auto" }, x.before || "Empty")), h("div", { class: "after" }, h("small", {}, x.by === "ai" ? "Suggested by AI" : "Suggested"), h("p", { dir: "auto" }, x.after))),
      h("div", { class: "acts" }, h("button", { class: "btn small", onclick: guard(() => answer({ accept: [x.id] })), "aria-label": `Use this: ${x.after}` }, icon("check", 16), "Use it"), h("button", { class: "btn small plain", onclick: guard(() => answer({ decline: [x.id] })), "aria-label": `Keep mine: ${x.before}` }, "Keep mine")));
    const suggestions = offers.length > 0 && h("section", { class: "offers", "aria-label": "Suggestions" }, h("div", { class: "between" }, h("h2", {}, offers.length === 1 ? "1 suggestion" : `${offers.length} suggestions`), offers.length > 1 && h("button", { class: "btn small", onclick: guard(() => answer({ accept: offers.map((x) => x.id) })) }, "Use all of them")),
      h("p", { class: "quiet" }, "Better wording for the same facts. Use one only if every word is true."), h("ul", {}, (all ? offers : offers.slice(0, 3)).map(offer)), !all && offers.length > 3 && h("button", { class: "btn small", onclick: () => { all = true; draw(); } }, `Show ${offers.length - 3} more`));
    const scored = s && h("section", { class: "strength" }, h("div", { class: "total" + (s.score >= 70 ? " hot" : "") }, h("b", {}, s.score), h("span", {}, grade(s.score), h("small", {}, "out of 100")), bars(s.score, true)),
      h("ul", { class: "graded" }, s.parts.map((p) => h("li", {}, h("div", {}, h("b", {}, p.name), h("span", {}, `${p.got} of ${p.of}`)), h("div", { class: "track", "aria-hidden": "true", vars: { done: (100 * p.got) / p.of } }, h("i")), h("small", {}, p.say)))),
      h("p", { class: "quiet" }, "Dossier's own estimate, to show what to improve. Employers don't see it."));
    swap(body, h("div", { class: "desk" }, h("div", { class: "tools" }, h("a", { class: "btn small", href: `/resume/${id}.pdf` }, icon("download", 16), "PDF"), h("a", { class: "btn small", href: `/resume/${id}.docx` }, icon("download", 16), "Word"), !sent && h("button", { class: "btn small", onclick: tailor }, "Tailor with AI"), !sent && h("button", { class: "btn small", onclick: wording }, icon("pen", 16), "Change wording"), h("span", { class: "grow" }), !sent && changed && h("button", { class: "btn small plain", onclick: guard(async () => { await save({}); toast("Back to the automatic version"); }) }, icon("undo", 16), "Undo my changes")), suggestions, sheet(made.doc, tools)),
      h("aside", { class: "beside" }, scored, h("p", { class: "quiet" }, sent ? "This is the resume that went with your application." : made.approved ? "This is the resume you approved. Changing it moves the job back to your shortlist." : reworded.length ? "Made for this job from your profile. You accepted new wording for some lines." : "Made for this job from your profile. The work that fits best comes first, nothing is added, and skills are named the way the post names them."),
        reworded.length > 0 && h("section", {}, h("h3", {}, "New wording"), h("ul", { class: "picks" }, reworded.map(([old, now]) => h("li", {}, h("div", {}, h("b", { dir: "auto" }, now), h("small", { dir: "auto" }, "You wrote: " + old)), !sent && h("button", { class: "btn small", onclick: guard(() => mine(old)), "aria-label": `Use my wording: ${old}` }, "Use mine"))))),
        !sent && made.declined > 0 && h("p", {}, h("button", { class: "link", onclick: guard(() => answer({ again: true })) }, made.declined === 1 ? "Show the suggestion you turned down" : `Show the ${made.declined} suggestions you turned down`)),
        n.tips.length > 0 && h("section", {}, h("h3", {}, "Worth fixing"), h("ul", { class: "tips" }, n.tips.map((t) => h("li", {}, t)))),
        list("Left out", n.left_out, sent ? null : (x) => h("button", { class: "btn small", onclick: guard(() => show(x)), "aria-label": `Put back ${x.name}` }, "Put back")),
        list("Why these are in", kept), !sent && h("a", { class: "link", href: "#/profile" }, "Edit your profile")));
  };
  swap(body, h("div", { class: "desk" }, waiting(7)));
  Promise.all([get(`/api/jobs/${id}/resume`), profile()]).then(([r, me]) => {
    if (dead) return;
    made = r;
    if (me.full_name) draw(); else swap(body, h("div", { class: "empty" }, h("h2", {}, "Fill in your profile first"), h("p", {}, "Resumes are made from it."), h("a", { class: "btn key", href: "#/profile" }, "Fill in your profile")));
  }).catch((e) => !dead && swap(body, h("div", { class: "empty" }, h("h2", {}, "The resume didn't load"), h("p", {}, e.message))));
  return () => { dead = true; };
}
