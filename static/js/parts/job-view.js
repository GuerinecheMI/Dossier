/* One job with everything that belongs to it: the post, the letter, the resume, the notes. Used next to the list and as a page of its own. */
import { $, h, icon, later, swap, typing } from "../lib/dom.js";
import { api, get, post, put } from "../lib/api.js";
import { age, company, count, day, kind, place, STAGES, time, title } from "../lib/format.js";
import { profile, refresh } from "../lib/store.js";
import { ask, copy, guard, menuButton, toast, waiting } from "../lib/ui.js";
import { drawPost, marker } from "../lib/post.js";
import { go } from "../lib/router.js";
import { aiNote } from "./ai-setup.js";
import { write } from "./ai.js";
import { logo, verdict } from "./job-bits.js";
import { approve, move } from "./moves.js";
import { resumeTab } from "./resume-tab.js";
import { interviewTab } from "./interview-tab.js";
import { payByHour, shortTerms, workingHours } from "./terms.js";

export const READING = ["summary", "post"]; // the tabs that stay chosen from one job to the next
const TABS = [["summary", "Summary"], ["post", "Post"], ["letter", "Letter"], ["resume", "Resume"], ["notes", "Notes"], ["interview", "Interview"]];
const SENT = ["applied", "interview", "offer", "rejected"];

/* opts: tab, back (label and address of the way back), ontab(tab). Returns {job, act(name), close()}. */
export function jobView(root, id, opts = {}) {
  let job, me, tab = opts.tab || READING[0], leave = null, dead = false, opened = false;
  const box = h("article", { class: "jobview" }, waiting(5));
  swap(root, box);

  const load = async () => {
    [job, me] = await Promise.all([get("/api/jobs/" + id), profile()]);
    if (!dead) draw();
  };
  /* Saves what's still being typed. Says false when it couldn't, so nobody walks away from unsaved text. */
  const settle = async () => { if ((await leave?.()) === false) return false; leave = null; return true; };
  const run = (fn) => guard(async (e) => { if (await settle()) await fn(e); });
  const to = (status) => run(() => move(id, status));
  const doApprove = run(async () => {
    const done = await approve(id);
    if (done) { box.querySelector(".head")?.classList.add("closing"); } else setTab("letter");
  });
  const openPage = () => { opened = true; setTimeout(() => !dead && drawHead(), 400); };
  const actions = () => {
    const link = (label, key) => h("a", { class: "btn" + (key ? " key" : ""), href: job.url, target: "_blank", rel: "noopener noreferrer", onclick: openPage }, label, icon("out", 17));
    const key = (label, fn, hint) => h("button", { class: "btn key", onclick: fn }, label, hint && h("kbd", {}, hint));
    const plain = (label, fn, hint) => h("button", { class: "btn", onclick: fn }, label, hint && h("kbd", {}, hint));
    return {
      inbox: [key("Shortlist", to("shortlist"), "A"), plain("Skip", to("skipped"), "S"), link("Open job page")],
      shortlist: [key("Approve", doApprove), plain("Skip", to("skipped")), link("Open job page")],
      ready: opened ? [key("I've applied", to("applied")), link("Open the form again")] : [link("Open the form", true), plain("I've applied", to("applied"))],
      applied: [plain("Got an interview", to("interview")), plain("They said no", to("rejected")), link("Open job page")],
      interview: [key("Get ready for it", run(() => setTab("interview"))), plain("Got an offer", to("offer")), plain("They said no", to("rejected")), link("Open job page")],
      offer: [link("Open job page")], rejected: [link("Open job page")], skipped: [plain("Put it back", to("inbox")), link("Open job page")],
    }[job.status];
  };
  const more = () => menuButton({ class: "tool", "aria-label": "More for this job" }, icon("more"), () => [
    ...["inbox", "shortlist", "applied", "interview", "offer", "rejected", "skipped"].filter((s) => s !== job.status).map((s) => ({ label: `Move to ${STAGES[s]}`, onclick: to(s) })), "-",
    { label: "Copy the link", icon: "copy", onclick: () => copy(job.url, "Link copied") }], { align: "end" });
  const drawHead = () => {
    const facts = [["pin", place(job.location, me.country), job.location], ["clock", kind(job.job_type)], ["calendar", job.posted && "Posted " + age(job.posted).toLowerCase(), day(job.posted)], ...shortTerms(job)];
    const old = $(".head", box);
    const el = h("header", { class: "head" },
      opts.back && h("a", { class: "backlink", href: opts.back[1] }, icon("back", 18), opts.back[0]),
      logo(job, 60),
      h("div", { class: "who" }, h("h1", { dir: "auto" }, title(job)), h("p", { class: "co", dir: "auto" }, company(job)),
        h("div", { class: "facts" }, facts.map(([pic, text, tip]) => text && h("span", { title: tip || null }, icon(pic, 17), text)),
          h("span", {}, icon("globe", 17), /you|your/i.test(job.source) ? job.source : ["Found on ", h("a", { href: job.url, target: "_blank", rel: "noopener noreferrer" }, job.source)]))),
      h("div", { class: "acts" }, job.status !== "inbox" && h("span", { class: "tag stage" }, STAGES[job.status], job.status === "applied" && job.applied_at ? " " + day(job.applied_at) : ""), actions(), more()));
    if (old) old.replaceWith(el); else return el;
  };
  const setTab = async (next) => { if (next === tab && $(".tabbody", box)?.childNodes.length) return; if (!(await settle())) return; tab = next; opts.ontab?.(tab); drawTab(); };
  const drawTab = () => {
    for (const b of box.querySelectorAll("[role=tab]")) { const on = b.dataset.tab === tab; b.setAttribute("aria-selected", String(on)); b.tabIndex = on ? 0 : -1; }
    const body = $(".tabbody", box);
    body.className = "tabbody " + tab;
    body.setAttribute("aria-label", TABS.find(([k]) => k === tab)[1]);
    leave = { post: postTab, summary: summaryTab, letter: letterTab, resume: resumeTab, notes: notesTab, interview: interviewTab }[tab](body, { job, me, id, update: (j) => { job = j; drawHead(); }, reload: load, setTab }) || null;
    if (box.parentElement.scrollTop > 260) box.parentElement.scrollTop = $(".tabs", box).offsetTop;
  };
  const keys = (e) => {
    if (e.key === "ArrowRight" || e.key === "ArrowLeft") { const i = TABS.findIndex(([k]) => k === tab), n = TABS[(i + (e.key === "ArrowRight" ? 1 : TABS.length - 1)) % TABS.length][0]; setTab(n).then(() => $(`[data-tab=${n}]`, box).focus()); }
  };
  const draw = () => {
    swap(box, drawHead(), h("div", { class: "tabs", role: "tablist", "aria-label": "In this application", onkeydown: keys }, TABS.map(([k, name]) => h("button", { role: "tab", "data-tab": k, onclick: guard(() => setTab(k)) }, name))), h("div", { class: "tabbody", role: "tabpanel" }));
    drawTab();
  };
  const press = (e) => {
    if (dead || !job || document.querySelector("dialog[open], .menu")) return;
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && job.status === "shortlist") { e.preventDefault(); return doApprove(); }
    if (typing(e) || e.ctrlKey || e.metaKey || e.altKey) return;
    if (/^[1-9]$/.test(e.key) && TABS[e.key - 1]) setTab(TABS[e.key - 1][0]);
    if (e.key === "o") { open(job.url, "_blank", "noopener"); openPage(); }
  };
  addEventListener("keydown", press);
  const ready = load().catch((e) => { if (!dead) swap(box, h("div", { class: "empty" }, h("h2", {}, e.code === 404 ? "That job is no longer here" : "This job didn't load"), h("p", {}, e.code === 404 ? "Old jobs you never acted on are cleared after 60 days." : e.message))); });
  return { ready, get job() { return job; }, reload: load, async close() { if (!(await settle())) return false; dead = true; removeEventListener("keydown", press); } };
}

/* ---------- the post, and nothing else ---------- */
const ABOUT = [["title", /^title|work, (like|close|not)/i], ["check", /limit|speaker|senior|years|don't list|kept at/i], ["skill", /skills/i], ["place", /open to where|countries/i], ["kind", /asked for|full-time|part-time|junior|beginner/i]];
const about = (r) => (r.points < 0 ? "check" : ABOUT.find(([, re]) => re.test(r.text))?.[0] || "skill");

function postTab(body, { job, me }) {
  const p = me.preferences || {}, m = job.match || {};
  const paint = marker({ skill: [...(m.matched || []).map((x) => x.skill), ...(me.skills || [])], title: [...(p.titles || []), ...(p.keywords || [])], kind: [...(p.job_types || []), "part-time", "part time", "internship"], lack: job.missing || [] });
  swap(body, h("div", { class: "text" }, h("h2", { class: "sr" }, "The post"), job.description ? drawPost(job.description, paint) : h("div", { class: "empty" }, h("h2", {}, "The job site gave no text"), h("p", {}, "Open the job page to read the post."))));
}

/* ---------- the summary: the job at a glance, then one line on how it fits. The rest is one press further ---------- */
const plainly = (r) => r.text.replace(/ \((?=[^)]{40,}\))[^)]*\)/, "");
function summaryTab(body, { job, setTab }) {
  const m = job.match || {}, b = job.brief || {}, names = (list) => (list || []).map((x) => x.skill || x);
  const have = names(m.matched), near = (m.related || []).map((x) => (x.via && x.via !== x.skill ? `${x.skill} (you know ${x.via})` : x.skill)), lack = names(m.missing || job.missing);
  const plus = job.reasons.filter((r) => r.points > 0), sum = Math.min(100, 10 + plus.reduce((n, r) => n + r.points, 0));
  const good = plus.filter((r) => about(r) !== "skill"), check = job.reasons.filter((r) => r.points < 0 || (!r.points && !/^None of your skills/.test(r.text))).filter((r) => !/^(Kept at|Asks for several)/.test(r.text));
  const part = (name, ...kids) => h("section", {}, h("h3", {}, name), kids);
  const list = (name, rows, cls) => rows.length > 0 && part(name, h("ul", { class: cls || "says" }, rows.map((x) => h("li", { dir: "auto" }, x))));
  const skills = (name, rows, cls) => rows.length > 0 && h("div", { class: "skills " + cls }, h("h4", {}, name), h("ul", {}, rows.map((x) => h("li", {}, x))));
  const says = m.percent == null ? "The post names no skills to compare." : lack.length ? `You have ${m.percent}% of the skills it names. Not in your profile: ${lack.slice(0, 3).join(", ")}${lack.length > 3 ? ` and ${lack.length - 3} more` : ""}.` : "You have every skill it names.";
  const does = list("What you'd do", (b.duties || []).slice(0, 3)), asks = list("What they ask for", (b.needs || []).slice(0, 3));
  const byHour = payByHour(job);
  swap(body, h("h2", { class: "sr" }, "Summary"),
    h("dl", { class: "glance" }, h("div", {}, h("dt", {}, "Pay"), h("dd", { class: b.pay || byHour ? "" : "none" }, byHour ? byHour.said : b.pay || "Not in the post", byHour?.more && h("small", {}, byHour.more))), b.years > 0 && h("div", {}, h("dt", {}, "Experience"), h("dd", {}, count(b.years, "year")))),
    does, asks, workingHours(job),
    !does && !asks && h("p", { class: "quiet" }, job.description ? "The post doesn't list the work or what they ask for. " : "The job site gave no text. ", job.description ? h("button", { class: "link", onclick: guard(() => setTab("post")) }, "Read the post") : "Open the job page to read the post."),
    h("section", { class: "fit" }, h("header", { class: "verdict" }, h("b", {}, job.score), h("div", {}, h("h3", {}, verdict(job.score)), h("p", {}, says))),
      check.length > 0 && h("div", {}, h("h4", {}, "Check first"), h("ul", { class: "says check" }, check.map((r) => h("li", { dir: "auto" }, plainly(r))))),
      h("details", { class: "adds" }, h("summary", {}, "Why this score"),
        list("In your favour", good.map(plainly), "says yes"),
        (have.length > 0 || near.length > 0 || lack.length > 0) && part("Skills", skills("You have", have, "have"), skills("Close to what you know", near, "near"), skills("Not in your profile", lack.slice(0, 8), "lack"),
          lack.length > 0 && h("p", { class: "quiet" }, "If you know one of these, ", h("a", { href: "#/profile" }, "add it to your profile"), ".")),
        part("How it adds up", h("div", { class: "stack", vars: { cut: job.score }, "aria-hidden": "true" }, h("i", { class: "base", vars: { n: 10 } }), plus.map((r) => h("i", { class: about(r), vars: { n: r.points } })), sum > job.score && h("u", { vars: { from: job.score, to: sum } })),
          h("ul", { class: "why" }, h("li", { class: "base" }, h("b", {}, "+10"), h("span", {}, "Every job starts with these")), job.reasons.map((r) => h("li", { class: about(r) }, h("b", {}, r.points > 0 ? "+" + r.points : r.points || ""), h("span", {}, plainly(r)))))))));
}

/* Saves a text box by itself. leave() resolves to false when the text couldn't be saved. */
export function autosave(area, saved, store) {
  let dirty = false;
  const write = async () => {
    keep.drop();
    const text = area.value;
    saved.textContent = "Saving";
    try { await store(text); if (area.value === text) { dirty = false; saved.textContent = "Saved"; } return true; } catch (e) { saved.textContent = "Not saved yet"; if (e.code) toast(e.message, { bad: true }); return false; }
  };
  const keep = later(write, 700), back = () => { if (!area.isConnected) removeEventListener("dossier:here", back); else if (dirty && saved.textContent === "Not saved yet") keep(); };
  area.addEventListener("input", () => { dirty = true; saved.textContent = ""; keep(); });
  addEventListener("dossier:here", back);
  return { drop() { dirty = false; keep.drop(); }, leave: async () => { const ok = !dirty || (await write()); if (ok) removeEventListener("dossier:here", back); return ok; } };
}

/* ---------- the letter, written straight on the page ---------- */
function letterTab(body, ctx) {
  const { me, id, update } = ctx;
  let job = ctx.job, keep;
  const sent = SENT.includes(job.status), locked = sent || job.status === "ready";
  const redo = (ai) => guard(async () => {
    if (job.letter && !(await ask({ title: "Write a new letter?", text: "The new one replaces the letter you have now.", ok: "Replace it" }))) return;
    keep?.drop();
    if (ai) { if (!(await write("letter", id))) return; } else await post(`/api/jobs/${id}/draft`, {});
    refresh(); await ctx.reload();
  });
  if (!job.letter && !sent) {
    return swap(body, h("div", { class: "empty" }, h("h2", {}, "No letter yet"), h("p", {}, "Dossier writes it from your profile and starts with the work that fits this job best. It never adds anything that isn't in there."), h("div", { class: "acts" }, h("button", { class: "btn key", onclick: redo(false) }, "Write the letter"), h("button", { class: "btn", onclick: redo(true) }, "Write with AI")))), null;
  }
  const saved = h("span", { class: "quiet saved", role: "status" }), length = h("span", { class: "quiet" });
  const area = h("textarea", { "aria-label": "Letter", spellcheck: "true", lang: "en", value: job.letter, dir: "auto", readonly: locked });
  const under = h("div", { class: "under", "aria-hidden": "true" });
  const flags = h("div", { class: "flags" });
  const show = () => {
    let text = area.value;
    const bad = (job.claims || []).filter(Boolean), re = bad.length ? new RegExp(bad.map((x) => x.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|"), "gi") : null;
    const out = []; let at = 0;
    if (re) for (const m of text.matchAll(re)) { out.push(text.slice(at, m.index), h("mark", {}, m[0])); at = m.index + m[0].length; }
    swap(under, out, text.slice(at) + "\n");
    length.textContent = count(text.split(/\s+/).filter(Boolean).length, "word");
    swap(flags, bad.length > 0 && !sent && h("div", { class: "notice" }, icon("warn"), h("p", {}, h("b", {}, "Not in your profile: " + bad.join(", ")), " Take it out of the letter, or add it to your profile if it's true.")));
  };
  keep = autosave(area, saved, async (text) => { job = await put(`/api/jobs/${id}/letter`, { letter: text }); update(job); show(); });
  area.addEventListener("input", show);
  const unlock = guard(async () => { if (!(await ask({ title: "Edit an approved letter?", text: "The job goes back to your shortlist, so you can approve the new text.", ok: "Edit it" }))) return; await move(id, "shortlist"); await ctx.reload(); });
  const contact = [me.email, me.phone, [me.city, me.country].filter(Boolean).join(", "), ...[me.linkedin, me.github, me.website].map((x) => (x || "").replace(/^https?:\/\/(www\.)?/, "").replace(/\/$/, ""))].filter(Boolean);
  swap(body, h("div", { class: "desk" },
    h("div", { class: "tools" }, !locked && h("button", { class: "btn small", onclick: redo(false) }, icon("refresh", 16), "Write it again"), !locked && h("button", { class: "btn small", onclick: redo(true) }, "Write with AI"), job.status === "ready" && h("button", { class: "btn small", onclick: unlock }, icon("pen", 16), "Edit"),
      h("button", { class: "btn small", onclick: () => copy(area.value, "Letter copied") }, icon("copy", 16), "Copy"), h("a", { class: "btn small", href: `/print/${id}/letter`, target: "_blank" }, icon("download", 16), "Print or PDF"), h("span", { class: "grow" }), saved, length),
    !locked && aiNote("Dossier put this letter together from your profile. An AI can fit the wording to this job.", ctx.reload), flags, h("div", { class: "a4" }, h("div", { class: "me" }, h("b", {}, me.full_name || "Your name"), h("span", {}, contact.join(" | "))), h("div", { class: "write" }, under, area))));
  show();
  return keep.leave;
}

/* ---------- notes and what happened so far ---------- */
function notesTab(body, { job, id, update }) {
  const saved = h("span", { class: "quiet saved", role: "status" });
  const area = h("textarea", { rows: 7, "aria-label": "Notes", placeholder: "Names, dates, questions to ask, salary", value: job.notes, dir: "auto" });
  const keep = autosave(area, saved, async (text) => update(await put(`/api/jobs/${id}/notes`, { notes: text })));
  swap(body, h("section", {}, h("div", { class: "between" }, h("h2", {}, "Notes"), saved), h("div", { class: "field" }, area)),
    h("section", {}, h("h2", {}, "What happened"), h("ol", { class: "history" }, job.history.map((x) => h("li", {}, h("time", { datetime: x.at }, day(x.at), h("small", {}, time(x.at))), h("span", {}, x.what))))));
  return keep.leave;
}
