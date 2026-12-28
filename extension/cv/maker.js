/* "Make my CV": sources and choices on the left, the finished CV on the right. The extension and the app show this same page.
   mount(root, {load() -> {profile, found?, note?}, save(profile) -> text or nothing, github, go, saveName, print}) */
import { readGithub } from "./github.js";
import { apply, LISTS, offer } from "./merge.js";
import { readFile, readText } from "./sources.js";

function h(tag, props, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (["checked", "disabled", "hidden", "value", "multiple"].includes(k)) el[k] = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  el.append(...kids.flat(Infinity).filter((x) => x != null && x !== false && x !== ""));
  return el;
}
const bare = (u) => (u || "").replace(/^https?:\/\/(www\.)?/i, "").replace(/\/$/, "");
const PARTS = [["facts", "About you"], ["experience", "Experience"], ["projects", "Projects"], ["education", "Education"], ["skills", "Skills"], ["languages", "Languages"]];
const TWIN = { first_name: "full_name", last_name: "full_name" };

/* The CV as plain sections, in the order the app prints them. */
function paper(p) {
  const link = (u) => (/^https?:\/\//i.test(u) ? h("a", { href: u, target: "_blank", rel: "noopener noreferrer" }, bare(u)) : u);
  const about = [p.email, p.phone, [p.city, p.country].filter(Boolean).join(", "), ...["linkedin", "github", "website"].map((k) => p[k] && link(p[k]))].filter(Boolean);
  const part = (name, ...kids) => h("section", {}, h("h3", {}, name), kids);
  const entry = (title, side, sub, text, list = []) => h("div", { class: "mk-entry", dir: "auto" }, h("div", { class: "mk-top" }, h("b", {}, title), side && h("span", {}, side)), sub && h("p", {}, sub), text && h("p", {}, text), list.length > 0 && h("ul", {}, list.map((x) => h("li", {}, x))));
  return h("div", { class: "mk-paper" }, h("h2", { dir: "auto" }, p.full_name || "Your name"), h("p", { class: "mk-contact" }, about.flatMap((x, i) => [i > 0 && " | ", x])), p.headline && h("p", { class: "mk-headline", dir: "auto" }, p.headline),
    (p.summary || p.intro) && part("Summary", h("p", { dir: "auto" }, p.summary || p.intro)),
    p.skills?.length > 0 && part("Skills", h("p", {}, p.skills.join(", "))),
    p.experience?.length > 0 && part("Experience", p.experience.map((x) => entry(x.title, x.dates, x.place, "", x.bullets))),
    p.projects?.length > 0 && part("Projects", p.projects.map((x) => entry(x.name, x.link && link(x.link), "", x.summary))),
    p.education?.length > 0 && part("Education", p.education.map((x) => entry(x.title, x.dates, x.place, x.notes))),
    p.languages?.length > 0 && part("Languages", h("p", {}, p.languages.map((x) => (x.level ? `${x.name} (${x.level})` : x.name)).join(", "))));
}

export async function mount(root, { load, save, github = "", go = false, saveName = "Save to my profile", print = false }) {
  let { profile, found = [], note = "" } = await load(), items = [], busy = 0, saved = false;
  const chosen = new Map(); // what the person ticked or unticked by hand
  const say = h("p", { class: "mk-say", role: "status" }), list = h("div", { class: "mk-found" }), sheet = h("div", { class: "mk-sheet" });
  const tell = (text, bad) => { say.textContent = text; say.classList.toggle("mk-bad", !!bad); };
  const result = () => { const p = apply(profile, items.map((i) => (TWIN[i.field] ? { ...i, on: items.find((x) => x.field === "full_name" && x.from === i.from)?.on ?? i.on } : i))); return p; };

  const name = h("input", { id: "mk-github", value: github || bare(profile.github).replace(/^github\.com\//i, ""), placeholder: "Your GitHub name", autocomplete: "off", spellcheck: "false", autocapitalize: "off" });
  const keep = h("button", { type: "button", class: "mk-btn mk-key", disabled: true }, saveName), pdf = print && h("button", { type: "button", class: "mk-btn", onclick: () => { const t = document.title; document.title = `${result().full_name || "My"} CV`; window.print(); document.title = t; } }, "Print or save as PDF");

  function draw() {
    const now = result();
    sheet.replaceChildren(paper(now));
    keep.disabled = saved || busy > 0 || !items.some((i) => i.on);
    if (pdf) pdf.disabled = !now.full_name;
  }
  const tick = (i, on) => { i.on = on; chosen.set(i.id, on); if (on && i.part === "facts") for (const x of items) if (x !== i && x.field === i.field && x.on) { x.on = false; chosen.set(x.id, false); } saved = false; };
  function row(i) {
    const v = i.value, box = h("input", { type: "checkbox", checked: i.on, onchange: () => { tick(i, box.checked); if (i.part === "facts") drawList(i.id); draw(); } });
    const what = i.part === "facts" ? v : i.adds ? `Adds ${i.adds.map((a) => ({ bullets: "what you did", notes: "notes", place: "where" }[a] || a)).join(", ")} to what you have` : [v.place, v.dates, v.level, v.summary || v.bullets?.[0]].filter(Boolean).join(", ");
    box.dataset.id = i.id;
    return h("label", { class: "mk-row" }, box, h("span", { class: "mk-what" }, h("b", { dir: "auto" }, i.name), what && h("span", { dir: "auto" }, what), i.now && h("small", { dir: "auto" }, `Your profile says: ${i.now}`)), h("small", { class: "mk-from" }, i.from));
  }
  function drawList(focus) {
    const shown = items.filter((i) => !(TWIN[i.field] && items.some((x) => x.field === "full_name" && x.from === i.from)));
    list.replaceChildren(...PARTS.map(([part, title]) => {
      const mine = shown.filter((i) => i.part === part);
      if (!mine.length) return "";
      return h("section", {}, h("h2", {}, title), part === "skills" ? h("div", { class: "mk-chips" }, mine.map((i) => { const box = h("input", { type: "checkbox", checked: i.on, onchange: () => { tick(i, box.checked); draw(); } }); return h("label", {}, box, h("span", { dir: "auto" }, i.name)); })) : mine.map(row));
    }).filter(Boolean));
    if (focus) [...list.querySelectorAll("input")].find((x) => x.dataset.id === focus)?.focus();
  }
  /* A source that is read again replaces what it said before. Choices already made stay. */
  function take(source) {
    if (source) found = [...found.filter((f) => f.from !== source.from), source].sort((a, b) => (a.from === "GitHub") - (b.from === "GitHub"));
    items = offer(profile, found);
    for (const i of items) if (chosen.has(i.id)) i.on = chosen.get(i.id);
    for (const i of items) if (i.part === "facts" && chosen.get(i.id)) for (const x of items) if (x !== i && x.field === i.field) x.on = false;
    saved = false;
    drawList(); draw();
  }
  const work = async (what, act) => {
    busy++; root.classList.add("mk-busy"); tell(what); draw();
    try {
      const source = await act();
      take(source);
      const more = source.from !== "GitHub" && source.facts.github && !found.some((f) => f.from === "GitHub");
      if (more) name.value = bare(source.facts.github).replace(/^github\.com\//i, "");
      tell(!items.length ? "Your profile already has all of that" : `Read ${source.from}. ${items.some((i) => i.on) ? "Untick anything that isn't right" : "Tick what you want to add"}${more ? ", or press Read to add your GitHub work too" : ""}`);
    } catch (e) { tell(e instanceof TypeError || e instanceof RangeError ? "That file couldn't be read. Try the Word file, or paste the text" : e.message, true); if (e instanceof TypeError || e instanceof RangeError) console.error(e); }
    finally { busy--; root.classList.toggle("mk-busy", busy > 0); draw(); }
  };
  const readHub = () => work("Reading GitHub", async () => ({ from: "GitHub", facts: await readGithub(name.value) }));
  const readFiles = async (files) => { for (const f of files) await work(`Reading ${f.name}`, async () => readFile(f.name, new Uint8Array(await f.arrayBuffer()))); };
  keep.addEventListener("click", async () => {
    busy++; draw();
    try { const next = result(), text = await save(next, profile); if (text === undefined) return; profile = next; items = []; found = []; chosen.clear(); drawList(); saved = true; tell(text); }
    catch (e) { tell(e.message || "That didn't work. Try again", true); }
    finally { busy--; draw(); }
  });

  const picker = h("input", { type: "file", multiple: true, accept: ".pdf,.docx,.zip,.txt,.md", class: "mk-hide", tabindex: "-1", "aria-hidden": "true", onchange: () => { const files = [...picker.files]; picker.value = ""; readFiles(files); } });
  const text = h("textarea", { rows: 6, "aria-label": "Text of your CV", placeholder: "Paste your CV here" });
  const pasted = h("form", { class: "mk-paste", hidden: true, onsubmit: (e) => { e.preventDefault(); work("Reading your text", async () => readText(text.value)); } }, text, h("button", { class: "mk-btn" }, "Read this text"));
  root.classList.add("maker");
  root.replaceChildren(h("div", { class: "mk-left" }, h("h1", { tabindex: "-1" }, "Make my CV"), h("p", { class: "mk-lead" }, "Start with any of these. Add another and Dossier puts them together."),
    h("form", { class: "mk-hub", onsubmit: (e) => { e.preventDefault(); readHub(); } }, h("label", { for: "mk-github" }, "GitHub"), h("div", {}, name, h("button", { class: "mk-btn" }, "Read"))),
    h("div", { class: "mk-drop" }, h("b", {}, "LinkedIn PDF or an old CV"), h("p", {}, "Drop it anywhere on this page. PDF, Word or text."), h("div", { class: "mk-acts" }, h("button", { type: "button", class: "mk-btn", onclick: () => picker.click() }, "Choose a file"), h("button", { type: "button", class: "mk-link", onclick: () => { pasted.hidden = !pasted.hidden; if (!pasted.hidden) text.focus(); } }, "Paste text instead")), picker, pasted,
      h("p", { class: "mk-how" }, h("a", { href: "https://www.linkedin.com/in/me/", target: "_blank", rel: "noopener noreferrer" }, "Open my LinkedIn profile"), ", press Resources or More, then Save to PDF.")),
    say, list, h("p", { class: "mk-note" }, "Only GitHub is asked for anything, and only for your public page. Files are read on this computer.")),
  h("div", { class: "mk-right" }, h("div", { class: "mk-bar" }, keep, pdf), sheet));

  let deep = 0;
  const holds = (e) => [...(e.dataTransfer?.types || [])].includes("Files");
  const over = (e) => { if (holds(e)) e.preventDefault(); }, enter = (e) => { if (holds(e)) { deep++; root.classList.add("mk-over"); } }, leave = (e) => { if (holds(e) && --deep <= 0) { deep = 0; root.classList.remove("mk-over"); } };
  const drop = (e) => { if (!holds(e)) return; e.preventDefault(); deep = 0; root.classList.remove("mk-over"); readFiles([...e.dataTransfer.files]); };
  for (const [k, f] of [["dragover", over], ["dragenter", enter], ["dragleave", leave], ["drop", drop]]) addEventListener(k, f);

  take();
  tell(note);
  if (go && github) readHub(); else if (!name.value) name.focus({ preventScroll: true });
  return { dirty: () => !saved && items.some((i) => i.on), stop() { for (const [k, f] of [["dragover", over], ["dragenter", enter], ["dragleave", leave], ["drop", drop]]) removeEventListener(k, f); } };
}
