/* The first run. Questions on one side; on the other a folder with the person's name on it, and the resume inside filling itself in. */
import { $, $$, h, icon, later, memory, swap } from "../lib/dom.js";
import { get, post } from "../lib/api.js";
import { count, num, words } from "../lib/format.js";
import { go, quietly } from "../lib/router.js";
import { poll, profile, refresh, saveProfile, state, subscribe } from "../lib/store.js";
import { choice, field, guard, read, toast, toggle, waiting } from "../lib/ui.js";
import { aiReady, offerAi } from "../parts/ai-setup.js";
import { describe } from "../parts/ai.js";
import { row } from "../parts/job-bits.js";
import { sheet } from "../parts/resume-tab.js";
import { findJobs } from "../main.js";
import { KINDS, paper, picks, regions, wrong } from "./profile.js";
import { apply, offer } from "/cv/merge.js";
import { readGithub } from "/cv/github.js";
import { readFile, readText } from "/cv/sources.js";

const STEPS = { start: "Start", you: "You", work: "Your work", words: "In words", want: "What you want", find: "First jobs" };
const OLD = { 1: "you", 2: "work", 3: "want", 4: "find" }; // addresses from before, still used by the CV page
const EASE = "cubic-bezier(.2,.8,.2,1)";
const calm = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
const bare = (link) => (link || "").replace(/^https?:\/\/(www\.)?/i, "").replace(/\/$/, "");

/* The resume as it stands while someone types. The server makes the real one from the same facts. */
function draft(p) {
  const jobs = p.experience.filter((x) => x.title || x.place), made = p.projects.filter((x) => x.name || x.summary);
  return {
    name: p.full_name, headline: p.headline,
    contact: [p.email, p.phone, [p.city, p.country].filter(Boolean).join(", "), bare(p.linkedin), bare(p.github), bare(p.website)].filter(Boolean).map((text) => ({ text })),
    sections: [
      (p.summary || p.intro) && { title: "Summary", paragraphs: [p.summary || p.intro] },
      p.skills.length > 0 && { title: "Skills", paragraphs: [p.skills.join(", ")] },
      made.length > 0 && { title: "Projects", entries: made.map((x) => ({ title: x.name, side: bare(x.link), text: x.summary, of: ["projects", x] })) },
      jobs.length > 0 && { title: "Experience", entries: jobs.map((x) => ({ title: x.title, side: x.dates, sub: x.place, bullets: x.bullets, of: ["experience", x] })) },
      p.education.length > 0 && { title: "Education", entries: p.education.map((x) => ({ title: x.title, side: x.dates, sub: x.place, text: x.notes, of: ["education", x] })) },
      p.languages.length > 0 && { title: "Languages", paragraphs: [p.languages.map((x) => (x.level ? `${x.name} (${x.level})` : x.name)).join(", ")] },
    ].filter(Boolean),
  };
}
/* Grey lines where something is still missing. */
const lines = (...w) => w.map((n) => h("i", { vars: { w: n + "%" } }));
function drawResume(p, tools) {
  const doc = draft(p), page = sheet(doc, tools), has = new Set(doc.sections.map((s) => s.title));
  page.classList.add("filling");
  if (!p.full_name) $(".name", page).classList.add("blank");
  if (!doc.contact.length) swap($(".contact", page), h("span", { class: "blank" }, lines(46)));
  if (!p.headline) $(".contact", page).after(h("p", { class: "blank headline" }, lines(62)));
  const ghost = (title, ...rows) => h("section", { class: "blank" }, h("h3", {}, title), rows);
  if (!has.has("Skills")) page.append(ghost("Skills", lines(92, 74)));
  if (!has.has("Projects") && !has.has("Experience")) page.append(ghost("Projects and experience", lines(38, 96, 88), h("br"), lines(44, 90, 63)));
  if (!has.has("Education")) page.append(ghost("Education", lines(52, 34)));
  if (!has.has("Languages")) page.append(ghost("Languages", lines(40)));
  return page;
}
/* What to look for, on a slip that lies on the resume. */
function drawSlip(p) {
  const w = p.preferences, kinds = w.job_types.map((v) => (KINDS.find((k) => k.is(v))?.label || v).toLowerCase()), or = (list) => words(list).replace(/ and (?!.* and )/, " or ");
  const places = [p.country, ...w.regions].filter(Boolean), kind = or(kinds);
  return h("div", { class: "slip" }, h("h3", {}, "Looking for"),
    h("ul", { class: "titles" }, w.titles.length ? w.titles.slice(0, 5).map((t) => h("li", { dir: "auto" }, t)) : h("li", { class: "blank" }, lines(72, 48))),
    w.titles.length > 5 && h("p", {}, `and ${w.titles.length - 5} more`),
    h("dl", {}, h("div", {}, h("dt", {}, "Kind of work"), h("dd", {}, kind ? kind[0].toUpperCase() + kind.slice(1) : "Any")), h("div", {}, h("dt", {}, "Open to people in"), h("dd", {}, places.length ? or(places) : "Any country")),
      h("div", {}, h("dt", {}, "Jobs for other countries"), h("dd", {}, w.elsewhere === false ? "Leave them out" : "Show them lower down"))));
}

/* Every country in English, for the list under the field. */
const landOf = new Intl.DisplayNames(["en"], { type: "region", fallback: "none" }), AZ = [..."ABCDEFGHIJKLMNOPQRSTUVWXYZ"];
const lands = () => AZ.flatMap((a) => AZ.map((b) => a + b)).filter((c) => !["EU", "UN", "EZ", "ZZ", "XA", "XB", "QO"].includes(c)).map((c) => landOf.of(c)).filter(Boolean).sort();
/* What a source gave, in a few words. */
const gist = (f) => words([[f.experience, "job"], [f.education, "school"], [f.projects, "project"], [f.skills, "skill"], [f.languages, "language"]].filter(([x]) => x?.length).map(([x, one]) => count(x.length, one))) || "your contact details";
/* Suggested job titles to press, and room for one's own. */
function titlePicks(value, ideas) {
  const box = h("div", { class: "field wide" }), row = h("div", { class: "picks-row", "data-key": "titles" }), input = h("input", { type: "text", placeholder: "Another job title", "aria-label": "Another job title", autocomplete: "off", dir: "auto" });
  const add = (name, on) => row.append(h("label", {}, h("input", { type: "checkbox", value: name, checked: on }), h("span", { dir: "auto" }, name)));
  const all = [...value, ...ideas.filter((t) => !value.some((v) => v.toLowerCase() === t.toLowerCase()))];
  for (const t of all) add(t, value.includes(t));
  const mine = () => { for (const name of input.value.split(/[,;\n]/).map((x) => x.trim()).filter(Boolean)) { const old = $$("input", row).find((x) => x.value.toLowerCase() === name.toLowerCase()); if (old) old.checked = true; else add(name, true); } if (input.value.trim()) { input.value = ""; row.dispatchEvent(new Event("input", { bubbles: true })); } };
  input.addEventListener("keydown", (e) => { if ((e.key === "Enter" && input.value.trim()) || e.key === ",") { e.preventDefault(); mine(); } });
  input.addEventListener("input", (e) => e.stopPropagation());
  input.addEventListener("blur", mine);
  row.chips = () => $$("input", row).filter((x) => x.checked).map((x) => x.value);
  box.append(h("b", { class: "label" }, "Job titles to look for"), row, h("div", { class: "ownone" }, input, h("button", { type: "button", class: "btn", onclick: mine }, "Add")));
  return Object.assign(box, { settle: mine });
}

export default {
  title: "Welcome", cls: "fixed",
  async open(root, args) {
    const p = structuredClone(await profile(true)); // the parts this page doesn't ask about go back as they came
    p.preferences.elsewhere = p.preferences.elsewhere !== false;
    const started = { projects: p.projects.length > 0, experience: p.experience.length > 0 };
    let step = "", dead = false, off = () => {}, hints = null, wished = false, edited = false, found = [], drafted = new Set(), byHand = memory.get("byhand", false), queue = Promise.resolve(), unsaved = 0, act = null;

    const base = structuredClone(p), way = () => Object.keys(STEPS).filter((s) => s !== "work" || byHand), by = (n) => way()[way().indexOf(step) + n];
    const nav = h("ol", { class: "wsteps" }), body = h("div", { class: "wbody" }), foot = h("footer", { class: "wfoot" }), note = h("span", { class: "quiet grow wnote", role: "status" });
    /* Saved as it's typed, one request at a time. */
    const send = () => (queue = queue.catch(() => {}).then(async () => { const n = unsaved; await saveProfile(p); await poll(); if (n === unsaved) { unsaved = 0; note.textContent = "Saved on this computer"; } }));
    const soon = later(() => send().catch((e) => { note.textContent = e.code === 0 ? "" : "Not saved: " + e.message; }), 700);
    const flush = async () => { soon.drop(); await (unsaved ? send() : queue.catch(() => {})); };
    const bye = () => { if (unsaved) fetch("/api/profile", { method: "PUT", keepalive: true, headers: { "X-Dossier": "1", "Content-Type": "application/json" }, body: JSON.stringify(p) }).catch(() => {}); };
    addEventListener("pagehide", bye);

    const form = h("form", { class: "wform", novalidate: true, onsubmit: (e) => { e.preventDefault(); next(); } }, nav, body, foot);
    const label = h("span", { class: "cut", dir: "auto" }), resume = paper(), slip = h("div", { class: "slipbox" }), matches = h("div", { class: "matches" });
    const place = h("aside", { class: "wplace", "aria-label": "Your folder" }, h("div", { class: "binder" }, h("div", { class: "tab" }, label), h("div", { class: "back" }), h("div", { class: "inside" }, resume, slip, matches), h("div", { class: "front" }, icon("lock", 18), h("span", {}, "Your profile stays on this computer until you send an application."))));
    root.append(h("div", { class: "wframe" }, form, place));

    let before = null;
    const drawPlace = () => {
      label.textContent = p.full_name || "Your name";
      label.classList.toggle("blank", !p.full_name);
      const page = drawResume(p, (x) => ["start", "you"].includes(step) && x.of && h("button", { type: "button", class: "btn small leave", "aria-label": `Remove ${x.title}`, onclick: () => { const [kind, item] = x.of; p[kind] = p[kind].filter((y) => y !== item); touched(); } }, icon("close", 15), "Remove")), now = new Set();
      for (const s of $$("section:not(.blank)", page)) { const name = $("h3", s).textContent; now.add(name); if (before && !before.has(name)) s.classList.add("fresh"); }
      before = now;
      resume.show(page);
      swap(slip, drawSlip(p));
    };
    const split = (n) => { const w = n.trim().split(/\s+/); return [w[0] || "", w.slice(1).join(" ")]; };
    const take = () => {
      if (step === "start" || step === "find") return;
      if (step === "you") {
        const [f, l] = split(p.full_name);
        Object.assign(p, read(body));
        drafted.delete("headline"); // it was read and kept here
        const [nf, nl] = split(p.full_name);
        if (p.first_name === f) p.first_name = nf; // forms often ask for the two apart
        if (p.last_name === l) p.last_name = nl;
      }
      if (step === "work") {
        p.skills = $("[data-key=skills]", body).chips();
        for (const key of ["projects", "experience"]) {
          const v = read($(`[data-group=${key}]`, body)), any = Object.values(v).some((x) => x.length), rest = p[key].slice(started[key] ? 1 : 0);
          p[key] = any ? [{ ...(started[key] ? p[key][0] : {}), ...v }, ...rest] : rest;
          started[key] = any;
        }
      }
      if (step === "words") for (const [k, v] of Object.entries(read(body))) if (v !== p[k]) { p[k] = v; drafted.delete(k); }
      if (step === "want") p.preferences = { ...p.preferences, ...read(body) };
      touched();
    };
    const touched = () => { edited = true; unsaved++; note.textContent = ""; drawPlace(); soon(); };
    body.addEventListener("input", take);
    body.addEventListener("change", take);

    /* ---------- the four steps ---------- */
    const heading = (big, text) => [h("h1", { tabindex: "-1" }, big), h("p", { class: "lead" }, text)];
    const draw = {
      start: beginning,
      you: () => {
        const read_ = found.length > 0 || (!byHand && p.experience.length + p.projects.length > 0), gone = [["email", "email"], ["phone", "phone number"], ["country", "country"]].filter(([k]) => !p[k]).map(([, x]) => x), here = hints?.here && landOf.of(hints.here);
        const id = "lands", land = field({ key: "country", label: "Country", value: p.country, autocomplete: "country-name", hint: "Tells Dossier which jobs are open to you" }), box = $("input", land);
        box.setAttribute("list", id);
        if (here && !p.country) land.append(h("div", { class: "suggest" }, "This computer is set to", h("button", { type: "button", onclick: (e) => { box.value = here; e.target.parentElement.remove(); take(); } }, here)));
        return [read_ ? heading("Does this look right?", gone.length ? `Dossier couldn't find your ${words(gone)}. Fix anything else it misread.` : "This goes on your resumes and into every form. Fix anything Dossier misread.") : heading("First, who you are", "Dossier writes your resumes and letters, so it needs a name to put on them. You can change everything later."),
          h("div", { class: "grid" }, field({ key: "full_name", label: "Full name", value: p.full_name, wide: true, autocomplete: "name" }), field({ key: "headline", label: "What you do, in one line", value: p.headline, wide: true, placeholder: "Graphic designer, four years in packaging", hint: "It goes under your name" }),
            field({ key: "email", label: "Email", type: "email", value: p.email, autocomplete: "email" }), field({ key: "phone", label: "Phone", type: "tel", value: p.phone, autocomplete: "tel" }),
            field({ key: "city", label: "City", value: p.city, autocomplete: "address-level2" }), land, h("datalist", { id }, lands().map((x) => h("option", { value: x }))),
            field({ key: "years_experience", label: "Years of paid work", type: "number", max: 60, value: p.years_experience || "", hint: hints?.years && +p.years_experience === hints.years ? "Counted from your dates" : "Sorts out jobs that ask for much more" }),
            !byHand && field({ key: "skills", label: "Your skills", list: true, value: p.skills, placeholder: "Add a skill", hint: "Remove what you wouldn't want to be asked about" }))];
      },
      work: () => {
        const box = (key, ...f) => h("div", { class: "grid", "data-group": key }, f.map((x) => field({ ...x, value: started[key] ? p[key][0][x.key] : undefined })));
        const used = { key: "skills", label: "Skills it used", list: true, placeholder: "Add a skill" };
        const project = box("projects", { key: "name", label: "What it's called", wide: true }, { key: "summary", label: "What it is and what it does", rows: 2, hint: "One or two sentences. Letters quote this" }, used);
        const job = box("experience", { key: "title", label: "Role" }, { key: "place", label: "Company or client" }, { key: "dates", label: "Dates", placeholder: "Jul 2026 to Sep 2026", wide: true }, { key: "bullets", label: "What you did", rows: 3, lines: true, hint: "One thing per line. Numbers help" }, used);
        const show = (v) => { project.hidden = v !== "projects"; job.hidden = v !== "experience"; };
        const first = !started.projects && started.experience ? "experience" : "projects";
        show(first);
        return [heading("What you can do", "Jobs are scored on the skills they share with you. Add what you'd be happy to talk about in an interview."),
          h("div", { class: "grid" }, field({ key: "skills", label: "Your skills", list: true, value: p.skills, placeholder: "Type one and press Enter" })),
          h("div", { class: "between-row" }, h("h2", {}, "One thing you've done"), choice("A project or a job", [{ value: "projects", label: "A project" }, { value: "experience", label: "A job" }], first, show)), project, job];
      },
      words: () => {
        const note = h("p", { class: "said", role: "status" }), acts = h("div", { class: "acts" });
        const box = h("div", { class: "grid" }, field({ key: "headline", label: "Your headline", wide: true, value: p.headline, hint: "One line under your name" }),
          field({ key: "summary", label: "About your work", rows: 4, value: p.summary, hint: "The first paragraph of your resume" }), field({ key: "intro", label: "One sentence about you", rows: 2, value: p.intro, hint: "Opens every letter" }));
        /* The AI only replaces what Dossier wrote itself, never what the person typed or already had. */
        const better = guard(async () => {
          swap(acts); swap(note, h("i", { class: "pulse" }), h("span", {}, "The AI is writing these. You can carry on meanwhile"));
          try {
            await flush();
            const made = await describe();
            for (const [k, text] of Object.entries(made)) if (text && drafted.has(k)) { p[k] = text; const el = $(`[data-key=${k}]`, box); el.value = text; el.fit?.(); }
            if (dead) return;
            touched(); swap(note, icon("check", 18), h("span", {}, "Written by your AI. Check that it's true"));
          } catch (e) { swap(note, h("span", {}, e.message)); offer_(); }
        });
        const offer_ = () => swap(acts, h("button", { type: "button", class: "btn", onclick: guard(async () => { if ((await aiReady()) || ((await offerAi({ without: "" })) === true && (await aiReady()))) await better(); }) }, icon("pen", 17), "Have an AI write them"));
        if (drafted.size) aiReady().then((ready) => (ready ? better() : offer_())).catch(offer_);
        return [heading("You, in a few words", drafted.size ? "Dossier filled these in from your work. Change anything you like, now or later." : "These go on your resumes and letters. Change anything you like, now or later."), box, note, acts];
      },
      want: () => {
        const titles = titlePicks(p.preferences.titles, hints?.titles || []);
        settle = titles.settle;
        return [heading("What you want", p.preferences.titles.length ? "Dossier chose these from your resume. Press any to change it." : "Dossier sorts every job it finds by how well it fits this."),
          h("div", { class: "grid" }, titles, picks({ key: "job_types", label: "Kind of work", options: KINDS, value: p.preferences.job_types, multi: true, hint: "None means any" }),
            regions(p.preferences.regions, `Jobs often name a region instead of ${p.country || "a country"}`),
            h("div", { class: "wide" }, toggle({ key: "elsewhere", label: "Also show remote jobs limited to other countries", hint: "They rank below the ones open to you", checked: p.preferences.elsewhere })))];
      },
      find: searching,
    };

    /* ---------- the start: one thing they already have ---------- */
    let settle = null;
    /* Everything read so far, put together again from the start, unless something was changed by hand since. */
    function absorb(source) {
      found = [...found.filter((f) => f.from !== source.from), source].sort((a, b) => (a.from === "GitHub") - (b.from === "GitHub"));
      const from = edited ? p : base, items = offer(from, edited ? [source] : found).map((i) => ({ ...i, on: i.on || i.at !== undefined }));
      Object.assign(p, apply(from, items));
      memory.set("byhand", (byHand = false));
      unsaved++; hints = null; drawPlace(); soon();
    }
    function beginning() {
      const say = {}, tiles = {}, busy = new Set();
      let waitingFor = 0;
      const tile = (key, name, pic, text, ...kids) => { say[key] = h("p", { class: "said", role: "status" }); return (tiles[key] = h("section", { class: "tile" }, h("h2", {}, icon(pic, 22), name), h("p", { class: "quiet" }, text), kids, say[key])); };
      const tell = (key, text, cls = "") => { say[key].className = "said " + cls; swap(say[key], cls === "good" && icon("check", 18), cls === "busy" && h("i", { class: "pulse" }), h("span", {}, text)); };
      const work = async (key, what, act, quiet) => {
        if (busy.has(key)) return;
        busy.add(key); if (!quiet) tell(key, what, "busy");
        try {
          const source = await act();
          if (dead || step !== "start" || !source) return;
          absorb(source);
          const at = { GitHub: "github", LinkedIn: "linkedin" }[source.from] || "file";
          tiles[at].classList.add("done");
          tell(at, `Found ${gist(source.facts)}`, "good");
          const hub = source.facts.github;
          if (hub && !name.value && !found.some((f) => f.from === "GitHub")) { name.value = bare(hub); tell("github", "This was in what you gave. Press Read to add your projects."); }
          if (at !== key && !quiet) tell(key, "");
          drawFoot();
        } catch (e) { if (!quiet) tell(key, e instanceof TypeError || e instanceof RangeError ? "That file couldn't be read. Try the Word file, or paste the text" : e.message, "bad"); }
        finally { busy.delete(key); }
      };
      /* GitHub */
      const name = h("input", { type: "text", "aria-label": "Your GitHub page", placeholder: "github.com/your-name", autocomplete: "off", autocapitalize: "off", spellcheck: "false", value: bare(p.github) });
      const hub = tile("github", "GitHub", "code", "Paste the link to your page. No sign‑in needed.", h("form", { class: "ownone", onsubmit: (e) => { e.preventDefault(); e.stopPropagation(); work("github", "Reading your projects", async () => ({ from: "GitHub", facts: await readGithub(name.value) })); } }, name, h("button", { class: "btn" }, "Read")));
      /* LinkedIn: the PDF it makes is picked up as soon as it's saved */
      const look = async () => {
        clearTimeout(waitingFor);
        if (dead || step !== "start") return;
        try {
          const { file } = await get("/api/setup/watch");
          if (file) await work("linkedin", "", async () => { const s = await readFile(file.name, Uint8Array.from(atob(file.data), (c) => c.charCodeAt(0))).catch(() => null); return s?.from === "LinkedIn" ? s : null; }, true);
          if (found.some((f) => f.from === "LinkedIn")) { post("/api/setup/watch", { stop: true }).catch(() => {}); toast("Your LinkedIn profile is in"); return; }
        } catch { /* the notice about a stopped server is up */ }
        waitingFor = setTimeout(look, 1200);
      };
      const wake = () => { if (!document.hidden && waitingFor) look(); };
      document.addEventListener("visibilitychange", wake);
      const linkedin = tile("linkedin", "LinkedIn", "person", "On your profile, press Resources or More, then Save to PDF. " + (state.solo ? "Then drop the file on this page." : "Dossier picks the file up by itself."),
        h("button", { type: "button", class: "btn", onclick: guard(async () => { window.open("https://www.linkedin.com/in/me/", "_blank", "noopener"); const { watching } = await post("/api/setup/watch"); tell("linkedin", watching ? "Waiting for your PDF" : "Save the PDF, then drop it here", watching ? "busy" : ""); if (watching) look(); }) }, "Open my profile", icon("out", 17)));
      /* a file, dropped anywhere */
      const files = async (list) => { for (const f of list) await work("file", `Reading ${f.name}`, async () => readFile(f.name, new Uint8Array(await f.arrayBuffer()))); };
      const picker = h("input", { type: "file", multiple: true, accept: ".pdf,.docx,.zip,.txt,.md", hidden: true, "aria-label": "Your resume", onchange: () => { const list = [...picker.files]; picker.value = ""; files(list); } });
      const text = h("textarea", { rows: 6, "aria-label": "Text of your resume", placeholder: "Paste your resume here" });
      const paste = h("form", { class: "pastebox", hidden: true, onsubmit: (e) => { e.preventDefault(); e.stopPropagation(); work("file", "Reading your text", async () => readText(text.value)); } }, text, h("button", { class: "btn" }, "Read this text"));
      const drop = tile("file", "A resume you already have", "doc", "Drop a PDF or Word file anywhere on this page. It stays on this computer.", h("div", { class: "acts" }, h("button", { type: "button", class: "btn", onclick: () => picker.click() }, icon("upload", 18), "Choose a file"), h("button", { type: "button", class: "btn plain", onclick: () => { paste.hidden = !paste.hidden; if (!paste.hidden) text.focus(); } }, "Paste text")), picker, paste);
      let deep = 0;
      const holds = (e) => [...(e.dataTransfer?.types || [])].includes("Files"), light = (on) => root.classList.toggle("dropping", on);
      const on = { dragover: (e) => { if (holds(e)) e.preventDefault(); }, dragenter: (e) => { if (holds(e)) { deep++; light(true); } }, dragleave: (e) => { if (holds(e) && --deep <= 0) { deep = 0; light(false); } }, drop: (e) => { if (!holds(e)) return; e.preventDefault(); deep = 0; light(false); files([...e.dataTransfer.files]); } };
      for (const [k, f] of Object.entries(on)) addEventListener(k, f);
      off = () => { clearTimeout(waitingFor); waitingFor = 0; light(false); document.removeEventListener("visibilitychange", wake); for (const [k, f] of Object.entries(on)) removeEventListener(k, f); post("/api/setup/watch", { stop: true }).catch(() => {}); };
      for (const f of found) { const at = { GitHub: "github", LinkedIn: "linkedin" }[f.from] || "file"; tiles[at].classList.add("done"); tell(at, `Found ${gist(f.facts)}`, "good"); }
      return [heading("Start with what you have", "Dossier reads it and fills in your resume. One is enough, and more is better."), h("div", { class: "tiles" }, hub, linkedin, drop), !state.has_profile && h("p", { class: "quiet restore" }, "Used Dossier before? ", h("a", { class: "link", href: "#/settings" }, "Restore a backup"))];
    }

    /* ---------- the search ---------- */
    function searching() {
      const big = h("b", { class: "huge" }), what = h("span", {}), tally = h("p", { class: "readcount" }, big, what), top = h("h1", { tabindex: "-1" }), lead = h("p", { class: "lead" }), track = h("div", { class: "track" }, h("i")), sources = h("ul", { class: "sources-read" });
      const key = h("button", { class: "btn big" }), head = h("h2", {}), list = h("div", { class: "rowlist" }), rest = h("p", { class: "quiet" });
      const shown = new Map();
      let seenAt = -1, busy = false, stale = true;
      swap(foot, h("button", { type: "button", class: "btn plain", onclick: () => go("welcome/want") }, "Back"), h("span", { class: "grow" }), key);
      const soonRows = waiting(6);
      swap(matches, head, list, soonRows, rest);
      const label = () => {
        const f = state.fetching, n = shown.size, more = (state.counts.inbox || 0) - n;
        matches.classList.toggle("nothing", !n && !f.running && !state.rescoring);
        soonRows.hidden = n > 0 || !(f.running || state.rescoring);
        head.textContent = n ? (f.running ? "The best so far" : "Your best matches") : state.rescoring ? "Scoring jobs against your profile" : f.running ? "The best ones line up here" : f.finished_at ? "No jobs open to you yet" : "";
        rest.textContent = n ? (more > 0 ? `and ${count(more, "other")} in Jobs` : "") : !f.running && !state.rescoring && f.finished_at ? "Try other job titles or regions. Dossier also looks again every 12 hours." : "";
      };
      /* The best jobs so far. New ones rise in, the others move over. */
      const rows = async () => {
        if (busy) { stale = true; return; }
        busy = true; stale = false;
        try {
          const { jobs } = await get("/api/jobs?folder=inbox&limit=7");
          if (dead || step !== "find") return;
          if (state.rescoring) { stale = true; return; }
          const was = new Map([...shown].map(([id, el]) => [id, el.getBoundingClientRect().top])), next = new Map(jobs.map((j) => [j.id, row(j, { country: p.country, href: "#/jobs/inbox/" + j.id })]));
          const held = [...shown].find(([, el]) => el === document.activeElement)?.[0];
          shown.clear();
          for (const [id, el] of next) shown.set(id, el);
          swap(list, [...next.values()]);
          if (shown.size >= 5) key.classList.add("key"); // nobody has to wait for the last job site
          next.get(held)?.focus();
          if (!calm()) for (const [id, el] of shown) {
            const d = was.has(id) ? was.get(id) - el.getBoundingClientRect().top : null;
            if (d === null) el.animate([{ opacity: 0, transform: "translateY(14px)" }, { opacity: 1, transform: "none" }], { duration: 420, easing: EASE });
            else if (d) el.animate([{ transform: `translateY(${d}px)` }, { transform: "none" }], { duration: 420, easing: EASE });
          }
          label();
        } catch { stale = true; /* the notice is up, and the next look tries again */ } finally { busy = false; }
      };
      const update = () => {
        const f = state.fetching, read_ = f.results.reduce((s, r) => s + r.found, 0), failed = f.results.filter((r) => r.error).length, none = !f.running && f.results.length > 0 && failed === f.results.length, never = !f.running && !f.finished_at;
        top.textContent = f.running ? "Looking for your first jobs" : never ? "Ready to look" : none ? "No site answered" : "Your jobs are here";
        lead.textContent = f.running ? `Dossier is reading ${f.total ? f.total + " sources" : "the job sites"} and scoring every job against your profile. It takes a minute or two.` : never ? "Dossier reads the job sites and scores every job against your profile." : none ? "Check your internet connection, then try again." : "The best ones come first. On your dashboard, one button applies to them.";
        const kept = !f.running && !f.results.length ? state.counts.inbox || 0 : null, n = kept ?? read_; // Dossier forgets the numbers of a search when it restarts
        big.textContent = num(n); what.textContent = (n === 1 ? "job" : "jobs") + (kept === null ? " read" : " to look at");
        tally.hidden = never || kept === 0;
        track.hidden = !f.running;
        track.style.setProperty("--done", f.total ? Math.max(3, (100 * f.results.length) / f.total) : 3);
        swap(sources, [...f.results].reverse().map((r) => h("li", {}, h("span", { class: "cut" }, r.name), h("span", { class: "quiet" }, r.error ? "Didn't answer" : num(r.found)))));
        key.textContent = never ? "Find my first jobs" : none ? "Try again" : "Go to my dashboard";
        key.classList.toggle("key", !f.running || shown.size >= 5);
        if (f.results.length !== seenAt) { seenAt = f.results.length; stale = true; }
        if (state.rescoring && shown.size) { shown.clear(); swap(list); stale = true; } // old scores put the wrong jobs on top
        if (stale && !state.rescoring) rows();
        label();
      };
      const again = () => { stale = true; update(); };
      addEventListener("dossier:rescored", again);
      addEventListener("dossier:searched", again);
      const quit = subscribe(update);
      off = () => { quit(); removeEventListener("dossier:rescored", again); removeEventListener("dossier:searched", again); };
      act = guard(async () => { if (key.textContent !== "Go to my dashboard") return findJobs(); memory.set("welcome", "start"); go("today"); });
      update();
      return [top, lead, tally, track, sources];
    }

    /* ---------- moving between steps ---------- */
    const next = () => {
      if (step === "find") return act();
      if (step === "start" && !filled()) memory.set("byhand", (byHand = true));
      if (step === "you") {
        const name = $("[data-key=full_name]", body), mail = $("[data-key=email]", body);
        if (!name.value.trim()) return wrong(name.parentElement, "Type your name, so Dossier can put it on your resume");
        if (mail.value.trim() && !/^\S+@\S+\.\S+$/.test(mail.value.trim())) return wrong(mail.parentElement, "That address doesn't look complete");
      }
      move(by(1), true);
    };
    const filled = () => found.length > 0 || !!p.full_name;
    const move = guard(async (to, look) => {
      if (step === "work" || step === "you") for (const c of $$(".chips", body)) c.chips(); // a word typed but not entered still counts
      settle?.();
      await flush();
      await advise(to);
      if (to === "find" && look && !state.fetching.running) await findJobs();
      go("welcome/" + to);
    });
    /* Fills in what can be known from the resume. Only empty places, and only once, so nothing comes back after it was taken out. */
    async function advise(to) {
      if (to === "words") {
        const made = await get("/api/about");
        for (const [k, text] of Object.entries(made)) if (!p[k] && text) { p[k] = text; drafted.add(k); unsaved++; }
        if (unsaved) await flush();
      }
      if (to !== "you" && to !== "want") return;
      hints = await get("/api/suggest");
      const w = p.preferences;
      if (!+p.years_experience && hints.years) { p.years_experience = hints.years; unsaved++; }
      if (to === "want" && !wished) {
        wished = true;
        if (!w.titles.length) w.titles = hints.titles.slice(0, hints.picked);
        if (!w.regions.length) w.regions = hints.regions;
        if (!w.job_types.length) w.job_types = hints.job_types;
        unsaved++;
      }
      if (unsaved) await flush();
    }
    function drawFoot() {
      const n = way().indexOf(step), start = step === "start";
      swap(foot, n > 0 && h("button", { type: "button", class: "btn plain", onclick: () => move(by(-1)) }, "Back"), note, !start && h("button", { type: "button", class: "btn plain", onclick: () => move(by(1)) }, "Skip"),
        h("button", { class: "btn big" + (start && !filled() ? "" : " key") }, step === "want" ? "Find my first jobs" : start && !filled() ? "I'll type it in" : "Continue"));
    }
    const open = (to, moved) => {
      off(); off = () => {}; act = settle = null;
      step = to;
      memory.set("welcome", to);
      form.dataset.step = place.dataset.step = to;
      const list = way(), n = list.indexOf(to);
      swap(nav, list.map((s, i) => h("li", {}, h("button", { type: "button", "aria-current": i === n ? "step" : null, class: i < n ? "past" : null, onclick: () => s !== step && move(s) }, h("b", {}, String(i + 1)), h("span", {}, STEPS[s])))), h("li", { class: "leavesetup" }, h("a", { href: "#/today" }, "Leave setup")));
      note.textContent = "";
      drawFoot();
      swap(body, draw[to]().flat());
      drawPlace();
      body.scrollTop = 0;
      if (moved && !calm()) body.animate([{ opacity: 0, transform: "translateX(18px)" }, { opacity: 1, transform: "none" }], { duration: 320, easing: EASE });
      const empty = $$(".field > input", body).find((x) => !x.value && ["full_name", "email", "country"].includes(x.dataset.key));
      ((to === "you" && innerWidth > 760 && empty) || $("h1", body)).focus({ preventScroll: true });
    };
    const wish = (a) => { const to = OLD[a[0]] || a[0] || memory.get("welcome", "start"); return STEPS[to] && (to !== "work" || byHand) ? to : "start"; };
    const arrive = async (to, moved) => { if (to === "words" || (["you", "want"].includes(to) && !hints)) await advise(to).catch(() => {}); open(to, moved); };
    drawPlace();
    await arrive(wish(args));
    if (!args[0]) quietly("welcome/" + step);
    return {
      args(a) { const to = wish(a); if (to !== step) { if (unsaved) flush().catch(() => {}); arrive(to, true); } return true; },
      async close() { try { await flush(); } catch (e) { if (e.code !== 0) toast(e.message, { bad: true }); } off(); dead = true; removeEventListener("pagehide", bye); refresh().catch(() => {}); return true; },
    };
  },
};
