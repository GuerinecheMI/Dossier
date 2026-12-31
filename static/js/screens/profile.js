/* Your profile: the form on the left, the resume it makes on the right. The other form screens borrow a few pieces from here. */
import { $, $$, h, icon, later, swap } from "../lib/dom.js";
import { get } from "../lib/api.js";
import { poll, profile, saveProfile, state, subscribe } from "../lib/store.js";
import { ask, field, guard, newId, read, toast } from "../lib/ui.js";
import { aiReady, offerAi } from "../parts/ai-setup.js";
import { describe } from "../parts/ai.js";
import { sheet } from "../parts/resume-tab.js";

/* ---------- pieces that every form screen uses ---------- */

/* Watches a form. The bar shows up when something is different from what was saved, and goes away when it's put back. */
export function saver({ root, name, now, save, reset, onchange }) {
  let was = JSON.stringify(now()), dirty = false;
  const go = guard(async () => {
    if (!dirty) return;
    const sent = JSON.stringify(now());
    key.textContent = "Saving";
    try { await save(); was = sent; } finally { key.textContent = name; check(); }
  });
  const key = h("button", { class: "btn key", onclick: go }, name);
  const bar = h("div", { class: "savebar", role: "region", "aria-label": "Unsaved changes", hidden: true }, h("span", { class: "grow" }, "You have unsaved changes"),
    h("button", { class: "btn", onclick: () => { reset(); was = JSON.stringify(now()); check(); toast("Changes discarded"); } }, "Discard"), key);
  function check() { dirty = JSON.stringify(now()) !== was; bar.hidden = !dirty; onchange?.(dirty); }
  const keys = (e) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") { e.preventDefault(); document.activeElement?.blur?.(); if (dirty) key.click(); } };
  root.addEventListener("input", check);
  root.addEventListener("change", check);
  document.addEventListener("keydown", keys);
  return {
    bar, check, dirty: () => dirty,
    /* A forced redraw, after the server was away, mustn't throw away what was typed. */
    async close(force) {
      if (dirty && (force || !(await ask({ title: "Leave without saving?", text: "The changes you made on this page will be lost.", ok: "Discard changes", cancel: "Keep editing" })))) return false;
      document.removeEventListener("keydown", keys);
      return true;
    },
  };
}
/* Says what's wrong under a field, until it's changed. */
export function wrong(box, text) {
  const input = $("input, textarea, select", box), id = newId();
  $(".wrong", box)?.remove();
  const note = h("small", { class: "wrong", id, role: "alert" }, text);
  box.append(note);
  input.setAttribute("aria-invalid", "true");
  input.focus();
  box.addEventListener("input", () => { note.remove(); input.removeAttribute("aria-invalid"); }, { once: true });
}
/* A few known answers to press. Values that aren't among them are kept and shown too. */
export function picks({ label, key, options, value, multi, hint }) {
  const list = options.map((o) => (typeof o === "string" ? { value: o, label: o, is: (v) => v === o } : { is: (v) => v === o.value, ...o }));
  const have = multi ? value || [] : value ? [value] : [];
  for (const v of have) if (!list.some((o) => o.is(v))) list.push({ value: v, label: v, is: (x) => x === v });
  const name = newId(), id = newId(), note = hint ? newId() : null;
  const inputs = list.map((o) => h("input", { type: multi ? "checkbox" : "radio", role: multi ? "checkbox" : null, name, value: have.find(o.is) ?? o.value, checked: have.some(o.is) }));
  const box = h("div", { class: "picks-row", "data-key": key }, list.map((o, i) => h("label", {}, inputs[i], h("span", { dir: "auto" }, o.label))));
  box.chips = () => { const on = inputs.filter((x) => x.checked).map((x) => x.value); return multi ? on : on[0] || ""; };
  return h("div", { class: "field wide", role: multi ? "group" : "radiogroup", "aria-labelledby": id, "aria-describedby": note }, h("b", { id, class: "label" }, label), box, hint && h("small", { id: note }, hint));
}
/* Kinds of work the way job sites write them, so that "Intern" also finds internships. */
export const KINDS = [["Full-time", "Full-time", /^full/i], ["Part-time", "Part-time", /^part/i], ["Contract", "Contract", /^contract/i], ["Intern", "Internship", /^intern/i], ["Freelance", "Freelance", /^freelance/i], ["Temporary", "Temporary", /^temp/i]]
  .map(([value, label, re]) => ({ value, label, is: (v) => re.test(v) }));
/* A list of places with the usual regions one press away. */
export function regions(value, hint) {
  const box = field({ key: "regions", label: "Regions that include you", list: true, value, hint, placeholder: "Add a region" });
  const input = $("input", box);
  const some = h("div", { class: "suggest" }, "Often used", ["Africa", "Europe", "EMEA", "MENA", "Middle East", "Asia", "APAC", "Americas", "LATAM"].map((r) => h("button", { type: "button", onclick: () => { input.value = r + ","; input.dispatchEvent(new Event("input")); } }, r)));
  const draw = () => { const have = $(".chips", box).chips().map((x) => x.toLowerCase()); for (const b of $$("button", some)) b.hidden = have.includes(b.textContent.toLowerCase()); some.hidden = !$$("button", some).some((b) => !b.hidden); };
  $(".chips", box).after(some);
  box.addEventListener("input", draw);
  draw();
  return box;
}
/* An A4 page at its real size, made to fit the space it gets. */
export function paper(...kids) {
  const inner = h("div", { class: "a4size" }, kids), box = h("div", { class: "a4fit" }, inner);
  new ResizeObserver(() => box.clientWidth && box.style.setProperty("--z", box.clientWidth / 794)).observe(box);
  return Object.assign(box, { show: (...x) => swap(inner, x) });
}
/* The general resume, exactly as the server makes it, read from the page it prints. */
async function general() {
  const res = await fetch("/print/0/cv");
  if (!res.ok) throw new Error("The resume didn't load");
  const main = $("main", new DOMParser().parseFromString(await res.text(), "text/html"));
  const text = (s, r = main) => $(s, r)?.textContent || "";
  return {
    name: text("h1"), headline: text(".headline"),
    contact: [...($(".contact", main)?.childNodes || [])].flatMap((n) => (n.nodeType === 1 ? [{ text: n.textContent, url: n.getAttribute("href") }] : n.textContent.split(" | ").filter(Boolean).map((t) => ({ text: t })))),
    sections: $$("section", main).map((s) => ({
      title: text("h2", s),
      paragraphs: $$(":scope > p", s).filter((p) => !$("b", p)).map((p) => p.textContent),
      lines: $$(":scope > p", s).filter((p) => $("b", p)).map((p) => { const b = text("b", p); return { label: b.replace(/:$/, ""), text: p.textContent.slice(b.length).trim() }; }),
      entries: $$(".entry", s).map((x) => ({ title: text("h3", x), side: text(".top span", x), sub: text(".sub", x), text: $$(":scope > p:not(.sub)", x).map((p) => p.textContent).join(" "), bullets: $$("li", x).map((l) => l.textContent) })),
    })),
  };
}

/* ---------- what the form asks ---------- */
export const CONTACT = [
  { key: "full_name", label: "Full name", wide: true, autocomplete: "name", hint: "The way it should look on your resume" },
  { key: "first_name", label: "First name", autocomplete: "given-name" }, { key: "last_name", label: "Last name", autocomplete: "family-name" },
  { key: "email", label: "Email", type: "email", autocomplete: "email" }, { key: "phone", label: "Phone", type: "tel", autocomplete: "tel" },
  { key: "street", label: "Street and number", autocomplete: "address-line1", hint: "Only for forms that ask. It isn't on your resume" }, { key: "postcode", label: "Postal code", autocomplete: "postal-code" },
  { key: "city", label: "City", autocomplete: "address-level2" }, { key: "region", label: "State or province", autocomplete: "address-level1" }, { key: "country", label: "Country", autocomplete: "country-name" },
  { key: "linkedin", label: "LinkedIn" }, { key: "github", label: "GitHub" }, { key: "website", label: "Website", wide: true }];
const ABOUT = [
  { key: "headline", label: "Headline", wide: true, hint: "One line under your name on the resume" },
  { key: "summary", label: "Summary", rows: 3, hint: "The first paragraph of your resume" },
  { key: "intro", label: "One sentence about you", rows: 2, hint: "Opens every letter" },
  { key: "availability", label: "When and how you can work", rows: 2, hint: "Near the end of every letter" },
  { key: "years_experience", label: "Years of experience", type: "number", max: 60 }];
/* Asked by nearly every form. app/facts.py turns these into answers. */
export const FACTS = [
  { key: "work_in", label: "Countries where you can work without a visa", list: true, placeholder: "Add a country", hint: "Dossier answers questions about permits and sponsorship from this list" },
  { key: "pay", label: "Pay you would accept", placeholder: "20000 USD a year", hint: "With the currency and the period. Only used where the form means the same ones" },
  { key: "start", label: "When you can start", placeholder: "Two weeks after an offer" }];
const USED = { key: "skills", label: "Skills it used", list: true, placeholder: "Add a skill" };
const GROUPS = {
  projects: { name: "Projects", one: "project", add: "Add a project", why: "Things you built, studied or ran yourself. They matter most when you have little paid experience.",
    fields: [{ key: "name", label: "Name" }, { key: "link", label: "Link" }, { key: "summary", label: "What it is and what it does", rows: 2, hint: "One or two sentences" }, USED], top: (v) => [v.name, "", v.summary] },
  experience: { name: "Experience", one: "job", add: "Add a job", why: "Paid work, internships and volunteering.",
    fields: [{ key: "title", label: "Role" }, { key: "place", label: "Company or client" }, { key: "dates", label: "Dates", placeholder: "Jul 2026 to Sep 2026", wide: true }, { key: "bullets", label: "What you did", rows: 3, lines: true, hint: "One thing per line. Numbers help" }, USED], top: (v) => [v.title, v.dates, v.place] },
  education: { name: "Education", one: "school", add: "Add a school", why: "",
    fields: [{ key: "title", label: "Degree or course" }, { key: "place", label: "School" }, { key: "dates", label: "Dates", placeholder: "2023 to 2028" }, { key: "notes", label: "Notes" }], top: (v) => [v.title, v.dates, v.place] },
  languages: { name: "Languages", one: "language", add: "Add a language", why: "Jobs that need a language you don't list score lower.",
    fields: [{ key: "name", label: "Language" }, { key: "level", label: "Level", placeholder: "Native, fluent, good working level" }], top: (v) => [v.name, v.level, ""] },
};
const PARTS = [["contact", "Contact"], ["about", "About your work"], ["skills", "Skills"], ["facts", "What forms keep asking"], ...Object.entries(GROUPS).map(([k, g]) => [k, g.name])];

/* What a reader of the resume would miss, and what it costs. */
function gaps(p) {
  const out = [], add = (text, why, part, key, n) => out.push({ text, why, part, key, n });
  if (!p.full_name) add("Add your name", "Resumes and letters can't be made without it", "contact", "full_name");
  if (!p.email) add("Add an email address", "Employers need a way to reply", "contact", "email");
  else if (!/^\S+@\S+\.\S+$/.test(p.email)) add("Check your email address", "It doesn't look complete", "contact", "email");
  if (!p.country) add("Add your country", "Dossier uses it to tell which jobs are open to you", "contact", "country");
  if (!p.skills.length) add("List your skills", "Jobs are scored on the skills they share with you", "skills", "skills");
  if (!p.projects.length && !p.experience.length) add("Add a project or a job", "Letters are written around the work you've done", "projects");
  const bare = p.experience.findIndex((x) => x.title && !x.dates), empty = p.experience.findIndex((x) => x.title && !x.bullets.length), silent = p.projects.findIndex((x) => x.name && !x.summary);
  if (bare >= 0) add(`Add dates to ${p.experience[bare].title}`, "Many recruiters pass over work without dates", "experience", "dates", bare);
  if (empty >= 0) add(`Say what you did as ${p.experience[empty].title}`, "A title alone gives a reader nothing to ask about", "experience", "bullets", empty);
  if (silent >= 0) add(`Say what ${p.projects[silent].name} does`, "A name alone doesn't tell a reader anything", "projects", "summary", silent);
  if (!p.summary && !p.intro) add("Write a short summary", "It's the first thing people read under your name", "about", "summary");
  if (!p.intro) add("Write one sentence about you", "Every letter opens with it", "about", "intro");
  if (!p.languages.length) add("Add the languages you speak", "Some jobs are only open to people who list one", "languages");
  return out.slice(0, 4);
}

/* ---------- one group of items: open, close, move, remove ---------- */
function group(key, start, changed) {
  const g = GROUPS[key], list = h("ul", { class: "items" }), said = h("span", { class: "sr", role: "status" }), none = h("p", { class: "nothing quiet" }, `No ${g.one}s yet`);
  const items = () => [...list.children];
  const item = (v, open) => {
    const id = newId(), body = h("div", { class: "grid", id, hidden: !open }, g.fields.map((f) => field({ ...f, value: v[f.key] })));
    const t = h("b", { class: "cut", dir: "auto" }), side = h("span", { class: "when" }), sub = h("span", { class: "sub cut", dir: "auto" });
    const top = h("button", { type: "button", class: "top", "aria-controls": id, onclick: () => li.open(body.hidden) }, icon("right", 18, "turn"), h("span", { class: "what" }, t, sub), side);
    const tool = (name, label, onclick, cls = "") => h("button", { type: "button", class: "tool " + cls, "data-tool": name, title: label, onclick }, icon(name === "bin" ? "bin" : "down", 18));
    const up = tool("up", "Move up", () => shift(-1), "flip"), down = tool("down", "Move down", () => shift(1));
    const li = h("li", { class: "item" }, h("div", { class: "bar" }, top, h("span", { class: "tools" }, up, down, tool("bin", "Remove", remove))), body);
    function shift(by) {
      const all = items(), to = all.indexOf(li) + by;
      if (!all[to]) return;
      if (by < 0) all[to].before(li); else all[to].after(li);
      draw(); changed();
      const [same, other] = by < 0 ? [up, down] : [down, up];
      (same.disabled ? other : same).focus();
      said.textContent = `Moved to ${to + 1} of ${all.length}`;
    }
    function remove() {
      const at = items().indexOf(li), name = t.textContent;
      li.remove(); draw(); changed();
      ($("[data-tool=bin]", items()[at] || items()[at - 1] || list) || add).focus();
      toast(`${name} removed`, { action: "Undo", onaction: () => { const next = items()[at]; if (next) next.before(li); else list.append(li); draw(); changed(); $(".top", li).focus(); } });
    }
    li.open = (on) => { body.hidden = !on; top.setAttribute("aria-expanded", String(on)); };
    li.read = () => ({ ...v, ...read(body) });
    li.label = (n, all) => {
      const [a, b, c] = g.top(li.read()), name = a || c || `New ${g.one}`;
      t.textContent = name; side.textContent = b || ""; sub.textContent = a && c ? c : "";
      up.disabled = n === 0; down.disabled = n === all - 1;
      for (const [x, does] of [[up, "Move up"], [down, "Move down"], [$("[data-tool=bin]", li), "Remove"]]) x.setAttribute("aria-label", `${does}: ${name}`);
    };
    li.open(!!open);
    return li;
  };
  const draw = () => { const all = items(); all.forEach((li, n) => li.label(n, all.length)); none.hidden = all.length > 0; };
  const add = h("button", { type: "button", class: "btn small", onclick: () => { const li = item({}, true); list.append(li); draw(); changed(); $("input", li).focus(); } }, icon("plus", 16), g.add);
  const fill = (rows) => { swap(list, rows.map((v) => item(v))); draw(); };
  fill(start);
  list.addEventListener("input", draw);
  return { el: [list, none, h("div", { class: "acts" }, add), said], fill, read: () => items().map((li) => li.read()), show: (n) => { const li = items()[n]; li?.open(true); return li; } };
}

export default {
  title: "Profile",
  async open(root) {
    let p = await profile(true), first = true, dead = false, watch = null;
    const contact = h("div", { class: "grid" }), about = h("div", { class: "grid" }), facts = h("div", { class: "grid" }), skills = h("div", {});
    const groups = Object.fromEntries(Object.keys(GROUPS).map((k) => [k, group(k, p[k] || [], () => watch?.check())]));
    const fill = () => {
      swap(contact, CONTACT.map((f) => field({ ...f, value: p[f.key] })));
      swap(about, ABOUT.map((f) => field({ ...f, value: p[f.key] })));
      swap(skills, field({ key: "skills", label: "What you can do", list: true, value: p.skills, placeholder: "Add a skill", hint: "Press Enter after each one. Only list what you can talk about in an interview" }));
      swap(facts, FACTS.map((f) => field({ ...f, value: p.facts?.[f.key] })), picks({ label: "Are you 18 or older?", key: "adult", options: ["Yes", "No"], value: p.facts?.adult }));
      if (!first) for (const k in groups) groups[k].fill(p[k] || []);
      first = false;
    };
    fill();
    const now = () => ({ ...read(contact), ...read(about), ...read(skills), facts: read(facts), ...Object.fromEntries(Object.entries(groups).map(([k, g]) => [k, g.read()])) });

    /* the page that comes out of it */
    const page = paper(), said = h("p", { class: "quiet" });
    const drawPage = async () => { try { const doc = await general(); if (!dead) page.show(sheet(doc)); } catch (e) { if (!dead) page.show(h("div", { class: "a4 cv" }, h("p", {}, e.message))); } };

    const todo = h("section", { class: "todo", "aria-label": "Worth adding" });
    const jump = ({ part, key, n }) => {
      const where = $(`[data-part=${part}]`, root), box = n == null ? where : groups[part].show(n);
      const el = key ? $(`[data-key=${key}]`, box) : $(".acts .btn", where);
      const to = el?.chips ? $("input", el) : el;
      to?.focus({ preventScroll: true });
      to?.scrollIntoView({ block: "center" });
    };
    const drawTodo = () => { const list = gaps(now()); todo.hidden = !list.length; swap(todo, h("h2", {}, "Worth adding"), h("ul", {}, list.map((x) => h("li", {}, h("button", { type: "button", class: "link", dir: "auto", onclick: () => jump(x) }, x.text), h("span", { class: "quiet" }, x.why))))); };
    const todoSoon = later(drawTodo, 500);

    /* Written for the person to change. Goes into the boxes, and counts only once they save it. */
    const told = h("span", { class: "quiet", role: "status" });
    const words = guard(async () => {
      if (watch.dirty()) return toast("Save your changes first, so they can be used", { bad: true });
      const ready = (await aiReady()) || (await offerAi({ without: "Put it together without AI" }));
      if (!ready) return;
      const ai = ready === true && (await aiReady());
      told.textContent = ai ? "Writing. This can take a minute" : "";
      try {
        const made = ai ? await describe() : await get("/api/about");
        if (dead) return;
        for (const [key, text] of Object.entries(made)) { const box = $(`[data-key=${key}]`, about); if (box && text) { box.value = text; box.dispatchEvent(new Event("input", { bubbles: true })); } }
        told.textContent = Object.values(made).some(Boolean) ? "Read them, change what you like, then save" : "Nothing usable came back. Try again";
      } catch (e) { told.textContent = ""; throw e; }
    });
    const part = (key, ...kids) => { const id = newId(); return h("section", { class: "part", "data-part": key, "aria-labelledby": id }, h("h2", { id, tabindex: "-1" }, PARTS.find((x) => x[0] === key)[1]), kids); };
    const form = h("div", { class: "panel parts" }, part("contact", contact), part("about", h("div", { class: "acts" }, h("button", { type: "button", class: "btn", onclick: words }, icon("pen", 17), "Write these for me"), told), about), part("skills", skills), part("facts", h("p", { class: "quiet" }, "Say it once. On forms you check yourself, Dossier fills these in and marks them in yellow. Leave out what you would rather answer each time."), facts),
      Object.entries(GROUPS).map(([k, g]) => part(k, g.why && h("p", { class: "quiet" }, g.why), groups[k].el)));

    watch = saver({
      root: form, name: "Save profile", now,
      save: async () => { p = await saveProfile({ ...(await profile(true)), ...now() }); toast("Profile saved. Scores update in the background"); drawPage(); poll(); },
      reset: () => { fill(); drawTodo(); },
      onchange: (dirty) => { said.textContent = dirty ? "Your resume as it was last saved" : "Your general resume. Each job gets its own version of it"; todoSoon(); },
    });
    watch.check();
    drawTodo();

    /* The server refuses to make a file without a name, and a refused download would replace this page. */
    const named = (e) => { if (p.full_name) return; e.preventDefault(); toast("Add your name and save your profile first", { bad: true }); };

    /* the list of sections follows the page */
    const links = PARTS.map(([key, name]) => h("button", { type: "button", onclick: () => { const el = $(`[data-part=${key}]`, root); el.scrollIntoView({ block: "start", behavior: "smooth" }); $("h2", el).focus({ preventScroll: true }); } }, name));
    const main = $("#main");
    const follow = () => {
      const at = main.getBoundingClientRect().top + 140, all = $$("[data-part]", root), end = main.scrollTop > 0 && main.scrollTop + main.clientHeight > main.scrollHeight - 8;
      let on = end ? all.length - 1 : 0;
      if (!end) all.forEach((el, i) => { if (el.getBoundingClientRect().top <= at) on = i; });
      links.forEach((b, i) => (i === on ? b.setAttribute("aria-current", "true") : b.removeAttribute("aria-current")));
    };
    main.addEventListener("scroll", follow, { passive: true });

    const saved = h("a", { class: "btn", href: "#/answers" });
    const drawSaved = () => swap(saved, icon("chat", 18), "Saved answers", state.open_questions > 0 && h("span", { class: "tag" }, `${state.open_questions} waiting`));
    drawSaved();
    const off = subscribe(drawSaved);
    root.append(h("div", { class: "page profilepage" },
      h("header", { class: "pagehead" }, h("div", {}, h("h1", {}, "Profile"), h("p", {}, "Scores, letters, resumes and form answers all come from this page, so keep it true and current.")), h("div", { class: "acts" }, h("a", { class: "btn", href: "#/import" }, icon("upload", 18), "Fill from GitHub, LinkedIn or a CV"), saved)),
      h("nav", { class: "rail", "aria-label": "Sections" }, links),
      h("div", { class: "middle" }, todo, form, watch.bar),
      h("aside", { class: "preview", "aria-label": "Your resume" }, h("div", { class: "previewbar" }, said, h("div", { class: "acts" }, h("a", { class: "btn small seeit", href: "/print/0/cv", target: "_blank", rel: "noopener" }, icon("doc", 16), "See your resume"), h("a", { class: "btn small", href: "/resume/0.pdf", onclick: named }, icon("download", 16), "PDF"), h("a", { class: "btn small", href: "/resume/0.docx", onclick: named }, icon("download", 16), "Word"))), page)));
    follow();
    drawPage();
    return { dirty: watch.dirty, async close(force) { if (!(await watch.close(force))) return false; dead = true; off(); todoSoon.drop(); main.removeEventListener("scroll", follow); return true; } };
  },
};
