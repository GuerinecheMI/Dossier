"use strict";
/* Auto-apply, the extension side. The contract is docs/auto-apply.md. Dossier chooses the job and the answers; this
   opens the form, fills it through form.js, presses submit once and reports what happened. One application at a time.
   What the AI is asked, and by whom, is Dossier's decision too: docs/ai.md. */
importScripts("link.js", "ai/engine.js", "ai/models.js");

const { solo } = DossierLink; // the program runs inside this extension
const HOSTS = ["boards.greenhouse.io", "job-boards.greenhouse.io", "boards.eu.greenhouse.io", "job-boards.eu.greenhouse.io", "job-boards.anz.greenhouse.io",
  "jobs.lever.co", "jobs.eu.lever.co", "jobs.ashbyhq.com", "apply.workable.com"];
const LIMITS = { load: 30000, upload: 45000, options: 8000, outcome: 45000, fill: 240000, ai: 300000 };
const MOST_GUESSES = 3; // on one form. More than that is quicker to answer than to check
const EVERYWHERE = { origins: ["https://*/*"] }; // asked for in the popup, only for people who want other sites too
// The same list as NEVER in app/apply.py.
const NEVER = ["linkedin.com", "indeed.com", "glassdoor.com", "ziprecruiter.com", "monster.com", "facebook.com", "instagram.com", "google.com", "x.com",
  "twitter.com", "upwork.com", "fiverr.com", "freelancer.com", "github.com", "youtube.com", "t.me", "whatsapp.com"];

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const known = (url) => { try { const u = new URL(url); return u.protocol === "https:" && !u.port && HOSTS.includes(u.hostname); } catch { return false; } };
const elsewhere = (url) => {
  try {
    const u = new URL(url), host = u.hostname;
    return u.protocol === "https:" && !u.port && !u.username && /^([a-z0-9-]+\.)+[a-z][a-z0-9-]+$/.test(host) && !/(^|\.)(indeed|glassdoor|monster|google)\./.test(host)
      && !NEVER.some((n) => host === n || host.endsWith("." + n));
  } catch { return false; }
};
// run.wide: the job is on a site of its own, and the form was looked for from there.
const allowed = (url, run) => known(url) || (!!run?.wide && elsewhere(url));

// Which posting an address is about: the number or uuid in it, wherever the site puts it.
const posting = (url) => {
  const u = new URL(url);
  if (u.hostname === "apply.workable.com") return (u.pathname.match(/\/j\/(\w+)/)?.[1] || "").toLowerCase();
  const parts = u.pathname.split("/").filter((p) => p && !/^(jobs|apply|application|embed|job_app)$/.test(p));
  return (u.searchParams.get("token") || u.searchParams.get("gh_jid") || parts[1] || "").toLowerCase();
};

class Stop extends Error {
  constructor(reason, detail = "") { super(detail || reason); this.reason = reason; this.detail = detail; }
}
class Dropped extends Error {} // the server no longer wants this run: turned off, limit reached, or an old run
class Told extends Error {} // the server ended this run as needs_you, so there is nothing to report
const STALE = "This run is over";

// ---------- the server ----------
const api = (path, body) => server(`apply/${path}`, body);
async function server(path, body) {
  const { token = "" } = await chrome.storage.local.get("token");
  let res;
  try {
    res = await DossierLink.post(`/api/ext/${path}`, body, token);
  } catch {
    throw Object.assign(new Error("Dossier isn't running"), { offline: true });
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw Object.assign(new Error(data.error || `Dossier answered ${res.status}`), { status: res.status });
  return data;
}

// A result that couldn't be delivered is kept and sent again later.
async function report(body) {
  try {
    await api("result", body);
  } catch (e) {
    if (e.status && e.status < 500) return;
    const { outbox = [] } = await chrome.storage.local.get("outbox");
    await chrome.storage.local.set({ outbox: [...outbox, body].slice(-20) });
  }
}
// ---------- the AI ----------
// The downloaded model runs in a page of its own that nobody sees, see ai/local.js. It is only opened when there is something to do.
async function model(what, more = {}) {
  if (what === "state" && !(await DossierLink.isOpen())) return DossierModels.here();
  await DossierLink.open();
  const awake = setInterval(() => chrome.runtime.getPlatformInfo(), 20000);
  try {
    const got = await chrome.runtime.sendMessage({ ...more, to: "local", do: what });
    if (!got) throw new Error("The model stopped. Try again");
    if (got.error) throw new Error(got.error);
    return got.value;
  } finally { clearInterval(awake); }
}
DossierAI.model = model;

// Carries out tasks from Dossier. One that fails is left out: its question then goes to the person. Returns the results by kind.
async function work(tasks) {
  const awake = setInterval(() => chrome.runtime.getPlatformInfo(), 20000); // waiting for a slow answer alone would stop this worker
  const out = {}, end = Date.now() + LIMITS.ai;
  try {
    for (const task of tasks) {
      if (Date.now() > end) break;
      try { out[task.kind] = await DossierAI.run(task, (path, body) => server(`ai/${path}`, body)); } catch (e) { if (e.offline) throw e; }
    }
  } finally {
    clearInterval(awake);
  }
  return out;
}

async function flush() {
  const { outbox = [] } = await chrome.storage.local.get("outbox");
  if (!outbox.length) return;
  await chrome.storage.local.set({ outbox: [] });
  for (const body of outbox) await report(body);
}

// ---------- what the person sees ----------
const COLOURS = { busy: "#0a246a", attention: "#a0140a" };
async function badge() {
  const { run } = await chrome.storage.session.get("run");
  const { waiting = 0 } = await chrome.storage.session.get("waiting");
  const textValue = run ? "..." : waiting ? "!" : "";
  await chrome.action.setBadgeBackgroundColor({ color: run ? COLOURS.busy : COLOURS.attention });
  await chrome.action.setBadgeText({ text: textValue });
}
const setStatus = async (status) => { await chrome.storage.session.set({ status }); await badge(); };

async function tell(run, title, message, tabId) {
  const id = `dossier-${run.run}`;
  const { notes = {} } = await chrome.storage.session.get("notes");
  if (tabId != null) await chrome.storage.session.set({ notes: { ...notes, [id]: tabId } });
  await chrome.notifications.create(id, { type: "basic", iconUrl: "icon.png", title,
    message: `${run.title}${run.company ? `, ${run.company}` : ""}\n${message}`.slice(0, 400), priority: 1, requireInteraction: tabId != null });
}

chrome.notifications.onClicked.addListener(async (id) => {
  const { notes = {} } = await chrome.storage.session.get("notes");
  try {
    const tab = await chrome.tabs.update(notes[id], { active: true });
    await chrome.windows.update(tab.windowId, { focused: true });
  } catch { /* the tab is gone */ }
  chrome.notifications.clear(id);
});

const WHY = {
  captcha: "The site wants a CAPTCHA solved. Do that in the open tab and press submit there.",
  login: "The site wants you to sign in. Do that in the open tab and finish the form there.",
  code: "The site emailed a security code. Type it in the open tab.",
  closed: "This job is closed.",
  no_form: "No application form was found.",
  no_resume: "There is no resume to attach. Add one in Dossier.",
  rejected: "The form showed errors.",
  too_slow: "The page took too long.",
  tab_closed: "The tab was closed before the form was sent.",
  error: "It couldn't be filled in.",
};

// ---------- the tab ----------
async function openTab(url) {
  let tab;
  try {
    tab = await chrome.tabs.create({ url, active: false });
  } catch { // no browser window is open
    tab = (await chrome.windows.create({ url, focused: false })).tabs[0];
  }
  await chrome.tabs.update(tab.id, { autoDiscardable: false });
  return tab.id;
}

async function getTab(run) {
  try { return await chrome.tabs.get(run.tabId); } catch { throw new Stop("tab_closed"); }
}

// Every step goes through here: the tab must still be on a supported site before anything is run in it, and on the
// same posting before anything but looking is done.
const LOOKING = ["status", "outcome", "way", "about", "reveal", "place"];
async function page(run, name, ...args) {
  for (let attempt = 0; ; attempt++) {
    if (halted === run.run && !run.asked) throw new Stop("error", HALTED);
    const tab = await getTab(run);
    const url = tab.url || tab.pendingUrl;
    if (!allowed(url, run)) throw new Stop("error", "The page moved to a site that auto-apply doesn't work on");
    if (run.free) { /* the person looks at the page, and asked for this */ } else if (run.form && !LOOKING.includes(name) && new URL(url).origin !== run.form) throw new Stop("error", "The page moved to a different site");
    if (!run.free && !run.looking && known(run.url) && !LOOKING.includes(name) && posting(url) !== posting(run.url)) throw new Stop("error", "The page moved to a different job");
    let ran = false;
    try {
      const target = { tabId: run.tabId };
      await chrome.scripting.executeScript({ target, files: ["form.js"], injectImmediately: true });
      ran = true;
      const [res] = await chrome.scripting.executeScript({ target, injectImmediately: true, args: [url, name, args],
        func: (expected, fn, list) => (location.origin === new URL(expected).origin && globalThis.DossierForm ? { value: globalThis.DossierForm[fn](...list) } : { moved: true }) });
      if (res?.result && !res.result.moved) return res.result.value;
      if (res?.result) ran = false; // it says itself that nothing was done
    } catch (e) {
      if (attempt >= 5) throw e;
    }
    if (ran && ["submit", "next", "press"].includes(name)) throw new Error("The page left"); // never press a button twice
    if (attempt >= 5) throw new Stop("error", "The page kept changing");
    await sleep(500);
  }
}

// The person pressed Stop on the card. Once submit was allowed it's too late for that.
const HALTED = "You stopped it";
let halted = "";

// ---------- working in front of the person ----------
// What the card on the page says (spot.js), for a form that is filled in where the person can see it.
async function card(run, state) {
  if (!run.watch || run.tabId == null) return;
  const target = { tabId: run.tabId };
  try {
    await chrome.scripting.executeScript({ target, files: ["spot.js"] });
    await chrome.scripting.executeScript({ target, args: [state && { title: run.title, company: run.company, ...state }], func: (s) => { globalThis.DossierSpot.draw(s); if (!s?.working) globalThis.DossierPointer?.(); } });
  } catch { /* the page is changing */ }
}
// Moves the pointer to a field or a button and gives the eye a moment. Only for show, so it never stops the work.
async function glide(run, what) {
  if (!run.watch) return;
  if (halted === run.run && !run.asked) throw new Stop("error", HALTED);
  try {
    if (!(await chrome.tabs.get(run.tabId)).active) return;
    const to = await page(run, "place", what), target = { tabId: run.tabId };
    if (!to) return;
    await chrome.scripting.executeScript({ target, files: ["pointer.js"] });
    await chrome.scripting.executeScript({ target, args: [to], func: (at) => globalThis.DossierPointer(at) });
    await sleep(420);
  } catch (e) { if (e instanceof Stop) throw e; }
}

async function until(limit, check, pause = 400) {
  for (const end = Date.now() + limit; ; await sleep(pause)) {
    const got = await check();
    if (got) return got;
    if (Date.now() > end) return null;
  }
}

// Wait for the form to be there and to stop changing, so a page still starting up doesn't wipe what we type.
async function load(run) {
  let last = -1, same = 0, ready = false;
  const s = await until(LIMITS.load, async () => {
    let now;
    try { now = await page(run, "status"); } catch (e) { if (e instanceof Stop && (e.reason === "tab_closed" || e.detail === HALTED)) throw e; return null; }
    if (!now.ready) return null;
    ready = true;
    const complete = (await getTab(run)).status === "complete";
    same = now.controls === last ? same + 1 : 0;
    last = now.controls;
    if (now.closed || (complete && now.login && same >= 2) || ((now.submit || now.next || (run.looking && now.way)) && same >= (complete ? 3 : 12))) return now;
    return complete && same >= 20 ? now : null;
  });
  const tab = await getTab(run);
  if (!allowed(tab.url || tab.pendingUrl, run)) throw new Stop("error", "The page moved to a site that auto-apply doesn't work on");
  if (!s) throw new Stop(ready ? "no_form" : "too_slow");
  await card(run, { working: true, text: "Dossier is filling in this form." });
  return s;
}

function blocked(s) {
  if (s.closed) throw new Stop("closed");
  if (s.already) throw new Stop("error", "The site says you already applied for this job");
  if (s.login) throw new Stop("login");
  if (s.captcha && !s.submit && !s.next) throw new Stop("captcha"); // with a form around it, everything else is filled in first
}

// ---------- finding the form on other sites ----------
async function press(run, name, text) {
  const before = new Set((await chrome.tabs.query({})).map((t) => t.id));
  // A page may open the form with window.open, which the browser blocks when no person clicked. It opens in this tab instead.
  await page(run, "status"); // checks that the tab is still where it should be
  await chrome.scripting.executeScript({ target: { tabId: run.tabId }, world: "MAIN", func: () => {
    window.open = (url) => { if (url) location.href = new URL(url, location.href).href; return window; };
  } }).catch(() => {});
  try { if (!(await page(run, name, text))) return false; } catch (e) { if (e instanceof Stop) throw e; /* the page left, as it should */ }
  await sleep(1500);
  const opened = (await chrome.tabs.query({})).find((t) => !before.has(t.id) && t.openerTabId === run.tabId);
  if (opened) { // the form came up in a tab of its own
    await closeTab(run);
    run.tabId = opened.id;
    await chrome.tabs.update(opened.id, { autoDiscardable: false });
    await save(run);
  }
  return true;
}

// The AI picks a button by its text, when none has a name that form.js knows. Dossier refuses any that sends, signs in or agrees.
async function buttonFor(run, purpose) {
  const { tasks } = await api("button", { ...ids(run), purpose, texts: await page(run, "texts"), builtin: run.builtin });
  return tasks.length ? (await work(tasks)).button?.text || "" : "";
}

// From the page of a job to its application form: follows Apply links, a few at most.
async function reach(run) {
  run.looking = true;
  for (let hop = 0; ; hop++) {
    const s = await load(run), at = (await getTab(run)).url;
    if (s.closed) throw new Stop("closed");
    if ((s.submit || s.next) && (s.resume || (s.contact && !s.login))) {
      if (!(await page(run, "about", run.title))) throw new Stop("error", "The form doesn't name this job, so it may be for another one");
      Object.assign(run, { looking: false, url: at, form: new URL(at).origin });
      await save(run);
      return s;
    }
    blocked(s);
    if (hop >= 4) throw new Stop("no_form");
    const way = await page(run, "way");
    if (way && !way.many) await glide(run, "apply");
    if (way?.url && allowed(way.url, run)) {
      await chrome.tabs.update(run.tabId, { url: way.url });
      await sleep(1000);
    } else if (way?.url || way?.many) {
      throw new Stop("no_form", way.many ? "There are several Apply buttons, for different jobs" : "");
    } else {
      const text = way?.text || (await buttonFor(run, "open"));
      if (!text || !(await press(run, "press", text))) throw new Stop("no_form");
    }
  }
}

// ---------- custom dropdowns ----------
const norm = (s) => s.replace(/\s+/g, " ").trim().toLowerCase();
// Lever writes countries as three letters: "Algiers, Algiers, DZA". Most start with the two-letter code, and these don't.
const CODES = new Map("ABWAW AGOAO ALAAX ANDAD AREAE ARMAM ATAAQ ATFTF ATGAG AUTAT BDIBI BENBJ BESBQ BGDBD BHSBS BIHBA BLRBY BLZBZ BRBBB BRNBN CAFCF CHLCL CHNCN CODCD COGCG COKCK COMKM CPVCV CUWCW CYMKY DNKDK ESHEH ESTEE FLKFK FROFO FSMFM GINGN GLPGP GNBGW GNQGQ GRDGD GRLGL GUFGF GUYGY IRLIE IRQIQ ISRIL JAMJM KAZKZ KORKR LBRLR LBYLY MACMO MAFMF MDGMG MDVMV MEXMX MLTMT MNEME MNPMP MOZMZ MTQMQ MYTYT NIUNU PAKPK PCNPN PLWPW PNGPG POLPL PRKKP PRTPT PRYPY PYFPF SENSN SGSGS SLBSB SLVSV SPMPM SRBRS SURSR SVKSK SVNSI SWESE SWZSZ SYCSC TCDTD TKMTM TUNTN TURTR TUVTV UKRUA URYUY WLFWF".split(" ").map((c) => [c.slice(0, 3), c.slice(3)]));
const REGIONS = new Intl.DisplayNames(["en"], { type: "region", fallback: "none" });
// The browser's name for a country, where people mostly write another one.
const NAMES = { "türkiye": "turkey", "hong kong sar china": "hong kong", "macao sar china": "macao", "côte d’ivoire": "ivory coast", "palestinian territories": "palestine", "congo - kinshasa": "dr congo", "myanmar (burma)": "myanmar" };
const usual = (name) => ({ "czech republic": "czechia", "türkiye": "turkey", "united states of america": "united states" })[name] || name;
function country(part) {
  const code = part.toUpperCase();
  if (!/^[A-Z]{3}$/.test(code)) return part;
  try { const name = norm(REGIONS.of(CODES.get(code) || code.slice(0, 2)) || part); return NAMES[name] || name; } catch { return part; }
}
function choose(options, wanted, typed) {
  const w = norm(wanted);
  const exact = options.find((o) => norm(o) === w);
  if (exact) return exact;
  const the = options.filter((o) => norm(o).replace(/^the /, "") === w.replace(/^the /, "")); // "The University of Manchester"
  if (the.length === 1) return the[0];
  const starts = options.filter((o) => norm(o).startsWith(`${w} +`) || (typed && norm(o).startsWith(`${w},`)));
  if (starts.length === 1) return starts[0];
  if (!typed) return null;
  // Suggested places: "Algiers, Algeria" is "Algiers, Algiers, Algeria". The city comes first, the rest are whole parts.
  const split = (s) => norm(s).split(",").map((p) => p.trim()).filter(Boolean);
  const [city, ...rest] = split(w);
  const hits = [...new Set(options)].filter((o) => { const [first, ...more] = split(o); return first === city && rest.every((p) => more.includes(p) || country(more.at(-1) || "") === usual(p)); });
  const named = hits.filter((o) => split(o)[1] === city); // the region named after the city is the well-known one
  const short = !rest.length ? [] : hits.filter((o) => hits.every((x) => split(o).every((p) => split(x).includes(p)))); // "Manchester, England, GBR" next to the same with its county
  return hits.length === 1 ? hits[0] : named.length === 1 ? named[0] : short.length === 1 ? short[0] : null;
}

async function listOptions(run, id, limit) {
  let previous = "";
  const got = await until(limit, async () => {
    const r = await page(run, "options", id);
    const key = JSON.stringify(r.options);
    const settled = r.options.length && !r.loading && key === previous;
    previous = key;
    return settled ? r.options : null;
  }, 120);
  return got || [];
}

// Opens a list with a key or with the mouse. What worked once on a form is tried first from then on.
async function openList(run, id, limit) {
  for (const mouse of run.mouse ? [true, false] : [false, true]) {
    await page(run, "openCombo", id, mouse);
    const options = await listOptions(run, id, limit);
    if (options.length) { run.mouse = mouse; return options; }
  }
  return [];
}

async function readChoices(run, id) {
  const options = await openList(run, id, 1200);
  await page(run, "closeCombo", id);
  return options;
}

async function chooseInCombo(run, field, value) {
  let pick = null;
  if (field.options.length) {
    pick = choose(await openList(run, field.id, 2000), value, false);
  }
  if (!pick) { // a list that loads while you type, or one too long to show at once
    const queries = [...new Set([value, value.split(",")[0].trim()])];
    for (const query of queries) {
      if (!(await page(run, "typeCombo", field.id, query))) { // a button's search box takes a moment to come up
        await sleep(400);
        if (!(await page(run, "typeCombo", field.id, query))) break;
      }
      pick = choose(await listOptions(run, field.id, query === queries.at(-1) ? LIMITS.options : 3000), value, !field.options.length); // from a known list only the very option
      if (pick) break;
    }
  }
  const ok = pick && (await page(run, "pickOption", field.id, pick));
  await sleep(150);
  await page(run, "closeCombo", field.id);
  return ok ? pick : null;
}

// ---------- filling ----------
const sign = (f) => JSON.stringify([f.type, f.label]);
const brief = (fields) => fields.map(({ id, type, label }) => ({ id, type, label })); // shows which school or job a new field belongs to

// `known` holds what each id stood for when Dossier was asked. If one now means another field, a value would land in
// the wrong place.
async function collect(run, known) {
  const fields = await page(run, "collect");
  if (fields.some((f) => known.has(f.id) && known.get(f.id) !== sign(f))) throw new Stop("error", "The form changed while it was being filled");
  return fields;
}

async function uploadsDone(run) {
  let calm = 0;
  await sleep(600);
  if (!(await until(LIMITS.upload, async () => (calm = (await page(run, "busy")) ? 0 : calm + 1) >= 3))) throw new Stop("too_slow", "A file upload didn't finish");
}

const words = (s) => ` ${s.split(/[\s,;()]+/).join(" ").trim()} `;
const digits = (s) => s.replace(/\D/g, "").replace(/^0+/, "");
const same = (field, got, want) => {
  if (!got?.length) return false;
  const a = got.map(norm), b = [].concat(want).map(String).map(norm);
  if (field.type === "checkbox") return true;
  if (field.type === "checkboxes" || (field.multiple && field.type !== "combobox")) return a.length === b.length && b.every((v) => a.includes(v));
  if (field.type === "combobox") return b.every((v) => a.some((g) => g === "(chosen)" || words(g).includes(words(v)) || words(v).includes(words(g))));
  if (field.type === "tel") { // with or without the country code
    const [x, y] = [digits(a[0]), digits(b[0])];
    return x.endsWith(y) || (x.length >= 7 && y.endsWith(x));
  }
  return a.length === 1 && a[0] === b[0].replace(/\r\n/g, "\n");
};

async function fillOne(run, field, value) {
  await glide(run, field.id);
  if (field.type === "combobox") {
    const picks = [];
    for (const v of [].concat(value).map(String)) {
      const pick = await chooseInCombo(run, field, v);
      if (!pick) return null;
      picks.push(pick);
    }
    return picks;
  }
  return (await page(run, "fill", field.id, value)) ? value : null;
}

// Fill the form, one look at a time, until no new field appears. Returns false when Dossier has questions.
async function fillForm(run) {
  const known = new Map(), expected = new Map(), attached = {}, files = {};
  let deadline = Date.now() + LIMITS.fill;
  for (let round = 0, steps = 0; round < 12; round++) {
    if (Date.now() > deadline) throw new Stop("too_slow");
    blocked(await page(run, "status"));
    let fields = await collect(run, known);
    let fresh = fields.filter((f) => !known.has(f.id));
    if (!fresh.length) {
      const s = await page(run, "status");
      const next = !s.submit && !s.next && run.wide ? await buttonFor(run, "next") : "";
      if (s.submit || !(s.next || next)) break;
      await verify(run, fields, known, expected, attached);
      if (!next) await glide(run, "next");
      if (++steps > 6 || !(next ? await press(run, "press", next) : await page(run, "next"))) throw new Stop("error", "Couldn't get to the next step of the form");
      await sleep(1500);
      known.clear(); expected.clear();
      for (const id in attached) delete attached[id]; // checked just now, and the next step may not show it
      continue;
    }
    for (const f of fresh) if (f.type === "combobox") f.options = await readChoices(run, f.id);
    let answer;
    run.touched = true;
    try {
      answer = await api("match", { ...ids(run), fields: fresh, around: brief(fields), builtin: run.builtin });
      if (answer.tasks?.length) {
        const began = Date.now();
        await setStatus({ text: `Writing answers: ${run.title}${run.company ? `, ${run.company}` : ""}` });
        await work(answer.tasks);
        deadline += Date.now() - began;
        answer = await api("match", { ...ids(run), fields: fresh, around: brief(fields), drafted: true });
      }
    } catch (e) {
      // 409 from match: Dossier stopped the application itself and says why, unless the run is simply old.
      if (e.status !== 409) throw e;
      throw e.message === STALE ? new Dropped(e.message) : new Told(e.message);
    }
    if (answer.questions?.length) return false;
    fresh.forEach((f) => known.set(f.id, sign(f)));

    // Files go first: some sites read the resume and overwrite fields with what they found.
    for (const [id, kind] of Object.entries(answer.files || {})) {
      const field = fresh.find((f) => f.id === id);
      if (!field) continue;
      if (!files[kind]) {
        try {
          files[kind] = await api("file", { job_id: run.job_id, run: run.run, kind });
        } catch (e) {
          if (e.status === 409) throw e.message === STALE ? new Dropped(e.message) : new Stop("error", e.message);
          if (e.status !== 404) throw e;
          if (kind === "resume") throw new Stop("no_resume");
          if (field.required) throw new Stop("error", `There is no ${kind} to attach to “${field.label}”`);
          continue;
        }
      }
      await glide(run, id);
      if (!(await page(run, "attach", id, files[kind]))) throw new Stop("error", `Couldn't attach the ${kind}`);
      attached[id] = files[kind].name;
      if (kind === "resume") run.resume = true;
      await uploadsDone(run);
      fields = await collect(run, known);
    }
    const values = { ...answer.values };
    // An optional box the page ticked by itself isn't the person's word.
    for (const f of fresh) if (f.type === "checkbox" && !f.required && !(f.id in values)) values[f.id] = "No";
    for (const [id, value] of Object.entries(values)) {
      const field = fresh.find((f) => f.id === id);
      if (!field || field.type === "file" || [].concat(value).every((v) => v === "")) continue;
      if (!(await page(run, "status")).submit && !(await page(run, "status")).next) throw new Stop("no_form", "The form disappeared while it was being filled");
      const want = await fillOne(run, field, value);
      if (want != null) expected.set(id, { field, value: want });
      else if (field.required) throw new Stop("error", `Couldn't choose “${[].concat(value).join(", ")}” for “${field.label}”`);
    }
    await sleep(500);
  }
  await verify(run, await collect(run, known), known, expected, attached);
  return true;
}

// Every value we put in must still be there, and every required field must hold something.
async function verify(run, fields, known, expected, attached) {
  for (let attempt = 0; ; attempt++) {
    await uploadsDone(run);
    if (attempt) fields = await collect(run, known);
    const now = await page(run, "values", attached);
    const lost = [...expected].filter(([id, e]) => {
      if (!(id in now)) return false; // the field was taken off the form
      // An optional box we were told to leave unticked is right when empty.
      if (e.field.type === "checkbox" && /^(no|false|0|off)$/i.test(String(e.value))) return !!now[id].length;
      return !same(e.field, now[id], e.value);
    });
    const empty = fields.filter((f) => f.required && !now[f.id]?.length);
    const gone = Object.entries(attached).filter(([id, name]) => !now[id]?.includes(name));
    if (!lost.length && !empty.length && !gone.length) return;
    if (attempt >= 2) {
      const names = [...lost.map(([, e]) => e.field.label), ...empty.map((f) => f.label), ...gone.map(([, name]) => name)];
      throw new Stop("error", `These didn't stay filled in: ${[...new Set(names)].join(", ")}`.slice(0, 600));
    }
    for (const [, e] of lost) await fillOne(run, e.field, e.value);
  }
}

// ---------- one application ----------
async function attention(run, title, why) {
  const { waiting = 0 } = await chrome.storage.session.get("waiting");
  await chrome.storage.session.set({ waiting: waiting + 1 });
  await tell(run, title, why, run.tabId);
  await chrome.storage.session.set({ latest: `${run.title}: ${why}` }); // stays in the popup after later polls
  await badge();
}

const save = (run) => chrome.storage.session.set({ run });
const ids = (run) => ({ job_id: run.job_id, run: run.run });
const where = (run) => (run.wide && run.form ? { url: run.url } : {}); // which form it was, so that the same one is never sent twice

// ---------- tabs left open for the person ----------
// When the person finishes the form there and the site confirms it, the application is marked as sent by itself.
async function leave(run) {
  const { left = [] } = await chrome.storage.session.get("left");
  await chrome.storage.session.set({ left: [...left.filter((x) => x.tabId !== run.tabId && x.run !== run.run), run].slice(-20) });
}
let checking = false;
async function checkLeft() {
  if (checking) return;
  checking = true;
  try {
    const { left = [] } = await chrome.storage.session.get("left"), done = new Set();
    for (const run of left) {
      let seen = null;
      if (run.here && (await strayed(run))) {
        try { if (run.check) await api("closed", ids(run)); } catch (e) { if (!e.status || e.status >= 500) continue; }
        done.add(run.run);
        continue;
      }
      try { seen = await page(run, "outcome", run.before); } catch (e) {
        if (e instanceof Stop && e.reason === "tab_closed") {
          if (run.from != null && !run.got && (await chrome.tabs.get(run.from).catch(() => null))) { await leave(Object.assign(run, { tabId: run.from, from: null })); continue; }
          try { if (run.check) await api("closed", ids(run)); } catch (x) { if (!x.status || x.status >= 500) continue; }
          done.add(run.run);
        }
      }
      if (run.check && !seen) await (run.got ? further(run) : arrived(run)).catch(() => {});
      if (seen?.result !== "applied") continue;
      try {
        await api("finished", ids(run));
        if (run.check) await bar(run, { sent: true }); else await tell(run, "Application sent", "You finished it, and the site confirmed it.");
        const { waiting = 0 } = await chrome.storage.session.get("waiting");
        await chrome.storage.session.set({ waiting: Math.max(0, waiting - 1), latest: `Sent: ${run.title}` });
      } catch (e) { if (!e.status || e.status >= 500) continue; } // Dossier isn't running: look again later
      done.add(run.run);
    }
    if (done.size) {
      const { left: now = [] } = await chrome.storage.session.get("left");
      await chrome.storage.session.set({ left: now.filter((x) => !done.has(x.run)) });
      await badge();
    }
  } finally {
    checking = false;
  }
}
chrome.tabs.onUpdated.addListener(async (tabId, change) => {
  if (change.status !== "complete") return;
  const { left = [] } = await chrome.storage.session.get("left");
  const run = left.find((x) => x.tabId === tabId);
  if (run) { await sleep(1500); if (run.check && !(run.here && (await strayed(run)))) { await arrived(run).catch(() => {}); await bar(run).catch(() => {}); } await checkLeft(); }
});

// Some sites let only a person through: a sign-in, a check for robots, an Apply button that opens a new tab. The person does
// that part in their own browser, and as soon as the form is in front of them it gets filled in.
chrome.tabs.onCreated.addListener(async (tab) => {
  const { left = [] } = await chrome.storage.session.get("left");
  const run = left.find((x) => x.check && !x.got && x.tabId === tab.openerTabId);
  if (run) await leave(Object.assign(run, { from: run.tabId, tabId: tab.id }));
});
const arriving = new Set();
async function arrived(run) {
  if (run.got || arriving.has(run.run)) return;
  arriving.add(run.run);
  try {
    const s = await page(run, "status");
    if (s.login || s.closed || !(s.resume || s.contact) || !(await page(run, "about", run.title))) return;
    await assist(run);
    if (run.got) run.before = await page(run, "baseline");
    await leave(run);
    await bar(run);
  } finally { arriving.delete(run.run); }
}

// The person went on to the next step of the form, and the page drew it without loading anew.
async function further(run) {
  if (arriving.has(run.run)) return;
  arriving.add(run.run);
  try {
    const fields = await page(run, "collect");
    if (!run.seen || !fields.length || fields.some((f) => run.seen.includes(sign(f)))) return;
    const s = await page(run, "status");
    if (s.login || s.closed || !(s.submit || s.next)) return;
    run.again = true; // what is typed there already stays
    await assist(run);
    await leave(run);
    await bar(run);
  } finally { arriving.delete(run.run); }
}

async function closeTab(run) {
  if (run.here) return; // it is the person's own tab
  if (run.tabId != null) await chrome.tabs.remove(run.tabId).catch(() => {});
}

async function end(run, result, reason = "", detail = "") {
  await chrome.storage.session.remove("run");
  await setStatus({ text: "Idle" });
  if (result === "applied") {
    await report({ ...ids(run), result, reason, detail });
    await closeTab(run);
    await card(run, { text: "Sent. The site confirmed it." });
    await tell(run, "Application sent", "The site confirmed it.");
    await chrome.storage.session.set({ latest: `Sent: ${run.title}` });
    return badge();
  }
  await report({ ...ids(run), ...where(run), result, reason, detail, filled: !!run.filled });
  // Another site where nothing was filled in: an open tab would be no help, and there could be many.
  if (run.wide && !run.here && !run.touched && ["closed", "no_form", "error", "too_slow"].includes(reason)) { await closeTab(run); run.tabId = null; }
  if (run.tabId != null && run.before && !run.over) await leave(run);
  const why = result === "unsure" ? "Submit was pressed but the site didn't confirm it. Check the open tab." : detail === HALTED ? "You stopped it. Nothing was sent." : `${WHY[reason] || WHY.error} ${detail}`.trim();
  await card(run, { text: why });
  await attention(run, result === "unsure" ? "Check an application" : "An application needs you", why);
}

async function send(run) {
  const before = await page(run, "baseline");
  run.before = before;
  run.asked = true; // from here on the server may count this as submitted
  await save(run);
  try {
    await api("submitting", { ...ids(run), ...where(run) });
  } catch (e) {
    if (e.status !== 409 || /matched/i.test(e.message)) throw new Stop("error", e.message); // the run is still ours to close
    run.asked = false;
    throw /already (sent|been sent)/i.test(e.message) ? new Told(e.message) : new Dropped(e.message);
  }
  run.granted = true;
  await save(run);
  await glide(run, "submit").catch(() => {});
  try {
    if (!(await page(run, "submit"))) return end(run, "unsure", "error", "The submit button was gone when it was time to press it");
  } catch (e) {
    if (e instanceof Stop) throw e;
    // The page can leave before the click reports back. Look at what it shows.
  }
  let seen = null, times = 0;
  const got = await until(LIMITS.outcome, async () => {
    let o = null;
    try { o = await page(run, "outcome", before); } catch (e) { if (e instanceof Stop) throw e; }
    times = o && seen?.result === o.result ? times + 1 : 1;
    seen = o;
    // A confirmation is taken at once. Anything else must still be there a moment later.
    return o && (o.result === "applied" || times >= (o.result === "rejected" ? 5 : 3)) ? o : null;
  });
  if (!got) return end(run, "unsure", "", "No confirmation was seen");
  if (got.result === "applied") return end(run, "applied");
  if (["rejected", "captcha", "code"].includes(got.result)) return end(run, "needs_you", got.result, got.detail || "");
  return end(run, "unsure", got.result, got.detail || "");
}

// ---------- forms that the person checks and submits ----------
// The bar at the bottom of such a page: what to look at, and the way to the next one. It is drawn by bar.js.
async function bar(run, more = {}) {
  const { left = [] } = await chrome.storage.session.get("left"), others = left.filter((x) => x.check && x.run !== run.run);
  Object.assign(run, more);
  const target = { tabId: run.tabId };
  await chrome.scripting.executeScript({ target, files: ["bar.js"] });
  await chrome.scripting.executeScript({ target, args: [{ title: run.title, company: run.company, guess: run.guess || [], open: run.open || [], note: run.note || "", sent: !!run.sent, more: others.length }], func: (s) => globalThis.DossierBar(s) });
}

// Fills in what it can, and marks what it isn't sure of and what is missing. It never presses anything that moves the form on.
async function assist(run) {
  const known = new Map(), files = {}, deadline = Date.now() + LIMITS.fill;
  run.guess = []; run.open = []; run.note = "";
  for (let round = 0; round < 6 && Date.now() < deadline; round++) {
    const fields = await page(run, "collect"), fresh = fields.filter((f) => !known.has(f.id));
    if (!fresh.length) break;
    fresh.forEach((f) => known.set(f.id, f));
    for (const f of fresh) if (f.type === "combobox") f.options = await readChoices(run, f.id).catch(() => []);
    let answer = await api("assist", { ...ids(run), fields: fresh, around: brief(fields), builtin: run.builtin });
    if (answer.tasks) { await work(answer.tasks); answer = await api("assist", { ...ids(run), fields: fresh, around: brief(fields), drafted: true }); }
    for (const [id, kind] of Object.entries(answer.files)) {
      try {
        files[kind] ||= await api("file", { ...ids(run), kind });
        await glide(run, id);
        if (await page(run, "attach", id, files[kind])) await uploadsDone(run);
      } catch (e) { if (e.offline || (e instanceof Stop && (e.reason === "tab_closed" || e.detail === HALTED))) throw e; }
    }
    const now = await page(run, "values");
    for (const [from, sure] of [[answer.values, true], [answer.guesses, false]]) {
      for (const [id, value] of Object.entries(from)) {
        const f = known.get(id), ai = !sure && !!answer.drafted?.includes(id);
        if (!sure && !ai && run.guess.filter((g) => !g.ai).length >= MOST_GUESSES) continue; // left to the person, like any other question
        if (!f || f.type === "file" || (now[id]?.length && run.again)) continue; // what the person typed stays
        const got = await fillOne(run, f, value).catch(() => null);
        if (got != null && !sure) { run.guess.push({ id, label: f.label, value: [].concat(got).join(", ").slice(0, 6000), ai }); await page(run, "mark", id, "guess"); }
      }
    }
    await sleep(500);
  }
  const now = await page(run, "values");
  for (const [id, f] of known) {
    if (f.required && !now[id]?.length && !(f.type === "file" && files.resume)) { run.open.push({ id, label: f.label }); await page(run, "mark", id, "open"); }
  }
  run.got = known.size > 0;
  run.seen = [...known.values()].map(sign);
  if (!known.size) run.note = "Dossier sees no form here yet. Open it, then press Fill this page.";
  run.guess = run.guess.slice(0, 40); run.open = run.open.slice(0, 40);
}

// One application in check mode: opened, filled in, and left to the person.
async function present(run) {
  run.check = true;
  if ((await chrome.storage.session.get("front")).front && !run.here) { await bringUp(run.tabId); run.watch = true; } // the person asked for it just now, and sees it being filled in
  try {
    const first = run.wide ? await reach(run) : await load(run);
    if (first.closed) throw new Stop("closed");
    run.before = await page(run, "baseline");
    if (first.login && !first.submit) throw new Stop("login");
    run.touched = true;
    await assist(run);
  } catch (e) {
    if (e.offline || e.status || (e instanceof Stop && ["closed", "tab_closed"].includes(e.reason))) throw e;
    const stopped = e.detail === HALTED;
    if (stopped) halted = "";
    run.note = stopped ? "You stopped it. Fill this page goes on where it was." : e instanceof Stop && e.reason === "login" ? "This site wants an account first. Sign in and press its Apply button. Dossier fills in the form when it opens." : "Press this page's own Apply button. Dossier fills in the form when it opens.";
    run.before = await page(run, "baseline").catch(() => null);
    if (!run.before) throw e;
  }
  Object.assign(run, { looking: false, form: "", free: true });
  await api("result", { ...ids(run), ...(run.wide ? { url: (await getTab(run)).url } : {}), result: "needs_you", reason: "check", detail: run.note });
  await chrome.storage.session.remove("run");
  const { left = [], front } = await chrome.storage.session.get(["left", "front"]);
  await leave(run);
  await bar(run).catch(() => {});
  if (run.here || front || !left.some((x) => x.check)) {
    if (run.here) { /* they are looking at it */ } else if (front) { await chrome.storage.session.set({ front: false }); await bringUp(run.tabId); } else await tell(run, "Ready for you to check", "The form is filled in. Check it and press submit.", run.tabId);
  }
  await setStatus({ text: "A form is ready for you to check" });
}
async function bringUp(tabId) {
  const tab = await chrome.tabs.update(tabId, { active: true });
  await chrome.windows.update(tab.windowId, { focused: true });
}

// What the person pressed on the bar.
async function onBar(tabId, what, id) {
  const { left = [] } = await chrome.storage.session.get("left"), run = left.find((x) => x.tabId === tabId && x.check);
  if (what === "next") {
    const at = run ? left.indexOf(run) : -1, rest = [...left.slice(at + 1), ...left.slice(0, Math.max(0, at))].filter((x) => x.check);
    if (rest.length) await bringUp(rest[0].tabId); else { const home = await DossierLink.tab(); if (home != null) await bringUp(home); }
    if (!run) await chrome.tabs.remove(tabId).catch(() => {}); // it was sent, so its tab has done its work
    return tick();
  }
  if (!run) return;
  if (what === "reveal") return page(run, "reveal", id);
  if (what === "keep" || what === "change") { // the person looked at a guess: it's right, or they change it on the page
    run.guess = (run.guess || []).filter((g) => g.id !== id);
    await leave(run);
    await page(run, ...(what === "keep" ? ["mark", id, ""] : ["reveal", id]));
    return bar(run);
  }
  if (what === "fill") {
    run.again = true;
    try { await assist(run); } catch (e) { run.note = e.message; }
    await leave(run);
    await bar(run);
  }
}

// at: the tab the person started it in. Otherwise the form gets a tab of its own.
async function apply(task, at = null) {
  const run = { here: at != null, watch: at != null, job_id: task.job_id, run: task.run, url: task.url, title: task.title || "Job", company: task.company || "", tabId: null, asked: false, granted: false, wide: task.other === true };
  await save(run);
  await setStatus({ text: `Filling: ${run.title}${run.company ? `, ${run.company}` : ""}` });
  try {
    run.builtin = await DossierAI.ready();
    if (!allowed(run.url, run)) throw new Stop("error", "This address isn't a supported application form");
    run.tabId = at ?? (await openTab(run.url));
    await save(run);
    if (run.here) await start(run);
    if (task.check) return await present(run);
    const first = run.wide ? await reach(run) : await load(run);
    blocked(first);
    if (!first.submit && !first.next) throw new Stop("no_form");
    run.before = await page(run, "baseline");
    if (!(await fillForm(run))) {
      await chrome.storage.session.remove("run");
      await closeTab(run);
      run.tabId = null; // closed, so the notification has nowhere to lead
      await setStatus({ text: "Idle" });
      if (at != null) { run.tabId = at; await card(run, { text: "The form asks things Dossier doesn't know yet. Answer them in Dossier, and it sends the application.", open: true }); }
      return await attention(run, "An application needs you", "Questions are waiting in Dossier.");
    }
    let s;
    const awake = await until(LIMITS.options, async () => { s = await page(run, "status"); return s.captcha || !s.disabled; });
    if (s.captcha) {
      run.filled = true;
      throw new Stop("captcha", "Everything else is filled in.");
    }
    if (!awake) throw new Stop("error", "The submit button stays greyed out");
    blocked(s);
    if (run.wide && !run.resume) throw new Stop("error", "The form never asked for a resume, so it may not be an application");
    if (s.submit !== 1) throw new Stop("no_form", "There isn't exactly one submit button");
    // The browser would silently refuse to send such a form, which would look like "no confirmation".
    const wrong = await page(run, "invalid");
    if (wrong.length) throw new Stop("error", `The form won't accept these: ${wrong.join(", ")}`.slice(0, 600));
    await send(run);
  } catch (e) {
    if (e instanceof Told) {
      await chrome.storage.session.remove("run");
      await setStatus({ text: "Idle" });
      await card(run, { text: e.message, open: true });
      return attention(run, "An application needs you", e.message);
    }
    if (e instanceof Dropped) {
      await chrome.storage.session.remove("run");
      await closeTab(run);
      await card(run, { text: `Stopped: ${e.message}` });
      return setStatus({ text: `Stopped: ${e.message}` });
    }
    if (run.granted) return end(run, "unsure", "error", e.message);
    if (e.detail === HALTED) halted = "";
    // The person pressed submit in the tab, or a Next button did more than it said.
    const went = run.before && (await page(run, "outcome", run.before).catch(() => null));
    run.over = went?.result === "applied";
    if (run.over) return end(run, "unsure", "error", "The site shows a confirmation, but auto-apply hadn't pressed submit yet");
    await end(run, "needs_you", e instanceof Stop ? e.reason : "error", e instanceof Stop ? e.detail : e.message);
  }
}

// The worker was stopped part way through. Nothing is pressed again.
async function recover(run) {
  if (run.granted) return end(run, "unsure", "error", "The browser stopped the extension while the form was being sent");
  return end(run, "needs_you", "error", "The browser stopped the extension while the form was being filled");
}

// ---------- the poll ----------
let working = false;
async function next() {
  const others = await chrome.permissions.contains(EVERYWHERE);
  for (let round = 0; ; round++) {
    const got = await api("next", { others });
    if (got.spot) await chrome.storage.local.set({ spot: got.spot });
    if (!got.tasks?.length || round >= 3) return got;
    await setStatus({ text: "Writing a letter and a resume" });
    await work(got.tasks);
  }
}
// The full extension sleeps when there is nothing to do. It's woken for the next search, and now and then for applications in line.
const NAP = 600;
async function asleep() {
  if (!solo || (await DossierLink.isOpen())) return false;
  const { wake = 0, outbox = [] } = await chrome.storage.local.get(["wake", "outbox"]);
  return Date.now() < wake && !outbox.length;
}
async function tick(asked = false) {
  checkLeft().catch(() => {});
  if (working) return;
  working = true;
  try {
    const { run } = await chrome.storage.session.get("run");
    if (run) await recover(run);
    if (!asked && (await asleep())) return;
    const { token } = await chrome.storage.local.get("token");
    if (!token && !solo) return await setStatus({ text: "Pair the extension with Dossier first" });
    await flush();
    const { task, why } = await next();
    if (task) return await apply(task);
    await setStatus({ text: { off: "Auto-apply is off", limit: "Today's limit is reached", profile: "Your profile isn't finished. Open Dossier to fill it in", empty: "Nothing waiting to be sent", check: "Forms are open for you to check", busy: "An application is already being sent" }[why] || "Idle" });
  } catch (e) {
    await setStatus({ text: e.message });
  } finally {
    working = false;
    await badge();
  }
}

// ---------- a job on the page the person is looking at ----------
// When a page shows one job with an Apply button or a form, a card offers to apply, and the work is done in that same tab. The
// decision what to show is Dossier's (_here in applyqueue.py). Only on sites the person allowed, and never in the app's own browser.
const bareUrl = (url) => { const u = new URL(url); return u.origin + u.pathname.replace(/\/$/, ""); };
// The person's own tab may already show the form. Otherwise it goes there, by way of the Apply button that they can see.
async function start(run) {
  await card(run, { working: true, text: "Opening the form." });
  const url = (await getTab(run)).url;
  if (run.wide || bareUrl(url) === bareUrl(run.url)) return;
  await glide(run, "apply");
  await chrome.tabs.update(run.tabId, { url: run.url });
  await until(LIMITS.load, async () => bareUrl((await getTab(run)).url || url) !== bareUrl(url));
}

async function seeJob(tabId, url) {
  const target = { tabId };
  await chrome.scripting.executeScript({ target, files: ["form.js", "page.js", "spot.js"] });
  return (await chrome.scripting.executeScript({ target, args: [known(url)], func: (k) => globalThis.DossierSpot.find(k) }))[0]?.result || null;
}
const showCard = (tabId, state) => chrome.scripting.executeScript({ target: { tabId }, args: [state], func: (s) => globalThis.DossierSpot?.draw(s) });
const spots = async () => (await chrome.storage.session.get("spots")).spots || {};
// Two pages can be done at the same moment, so changes wait for each other.
let writing = Promise.resolve();
const keepSpot = (tabId, spot) => (writing = writing.then(async () => {
  const all = await spots();
  delete all[tabId];
  if (spot) all[tabId] = spot;
  await chrome.storage.session.set({ spots: Object.fromEntries(Object.entries(all).slice(-30)) });
}).catch(() => {}));

// Whether the person has gone on to something else in a tab where a form of theirs was open.
async function strayed(run) {
  try {
    const { url } = await chrome.tabs.get(run.tabId);
    if (!url) return false;
    if (known(run.url)) return !known(url) || posting(url) !== posting(run.url);
    if (!allowed(url, run)) return true;
    const s = await page(run, "status");
    if (!s.ready || (await page(run, "outcome", run.before))?.result === "applied") return false;
    if (run.got && s.way && !s.submit && !s.next) return true; // from the form to the page of a job, this one's or another's
    const post = await seeJob(run.tabId, url);
    if (post) return norm(post.title) !== norm(run.title) && !(await page(run, "about", run.title));
    return !(s.submit || s.next) && !(await page(run, "about", run.title));
  } catch { return false; }
}

const looks = new Map(); // tab id to the number of its latest look, so that an older one gives up
async function spot(tabId) {
  const turn = (looks.get(tabId) || 0) + 1;
  looks.set(tabId, turn);
  const { token, spot: how } = await chrome.storage.local.get(["token", "spot"]);
  if (how === "off" || (!token && !solo) || chrome.runtime.getManifest().version_name === "app") return;
  for (let tries = 0; tries < 4; tries++) { // many sites draw the job a while after the page is there
    await sleep(tries ? 1500 : 800);
    if (looks.get(tabId) !== turn) return;
    const { url } = await chrome.tabs.get(tabId);
    if (!url || !(known(url) ? posting(url) : elsewhere(url)) || !(await chrome.permissions.contains({ origins: [new URL(url).origin + "/*"] }))) return;
    const { run, left = [], hidden = [] } = await chrome.storage.session.get(["run", "left", "hidden"]);
    if (run?.tabId === tabId || hidden.includes(bareUrl(url))) return;
    const mine = left.find((x) => x.tabId === tabId);
    if (mine && !(mine.here && (await strayed(mine)))) return;
    const post = await seeJob(tabId, url);
    if (!post) continue;
    const got = await api("here", post);
    if (got.spot) await chrome.storage.local.set({ spot: got.spot });
    if (looks.get(tabId) !== turn || (await chrome.tabs.get(tabId)).url !== url) return;
    if (!got.show) return keepSpot(tabId, null);
    await keepSpot(tabId, { post, maybe: got.maybe, auto: got.auto });
    return showCard(tabId, { offer: true, title: post.title.slice(0, 160), company: post.company.slice(0, 80), form: post.form, ...got });
  }
}
chrome.tabs.onUpdated.addListener((tabId, change) => {
  if (change.status === "complete" || change.url) spot(tabId).catch(() => {}); // a page that can't be read, or Dossier isn't running
});
chrome.tabs.onRemoved.addListener((tabId) => { looks.delete(tabId); keepSpot(tabId, null); });

// Applies for the job in this tab. by: "person" or "auto", which only counts where Dossier said so. Returns what went wrong, or "".
async function here(tabId, by, found = null) {
  const spotted = found || (await spots())[tabId];
  if (!spotted || (by === "auto" && !spotted.auto)) return "There is no job here anymore";
  if (!(await until(10000, () => !working, 200))) return "Dossier is busy with another form. Try again in a moment";
  working = true;
  try {
    const { url } = await chrome.tabs.get(tabId), body = { ...spotted.post, begin: true, asked: by === "person", sure: by === "person" && !!spotted.maybe };
    if (bareUrl(url) !== bareUrl(spotted.post.at)) return "The page changed. Load it again";
    await showCard(tabId, { working: false, title: body.title.slice(0, 160), company: body.company.slice(0, 80), text: "Getting your letter and resume ready." }).catch(() => {});
    let got = await api("here", body);
    if (got.tasks) { await work(got.tasks); got = await api("here", body); }
    if (!got.task) return "Dossier couldn't start. Try again";
    await keepSpot(tabId, null);
    await apply(got.task, tabId);
    return "";
  } catch (e) {
    return e.message;
  } finally {
    working = false;
    await badge();
  }
}
const begin = async (tabId, by, found) => {
  const wrong = await here(tabId, by, found), post = found?.post || (await spots())[tabId]?.post;
  if (wrong && post) await showCard(tabId, { title: post.title.slice(0, 160), company: post.company.slice(0, 80), text: wrong, open: true }).catch(() => {});
};

// What the person pressed on the card.
async function onSpot(tab, what) {
  if (what === "apply" || what === "auto") return void begin(tab.id, what === "apply" ? "person" : "auto");
  if (what === "stop") {
    const { run } = await chrome.storage.session.get("run");
    if (run?.tabId === tab.id) halted = run.run;
  }
  if (what === "open") { const at = await DossierLink.tab(); if (at != null) await bringUp(at); else await chrome.tabs.create({ url: DossierLink.home }); }
  if (what === "dismiss") {
    const { hidden = [] } = await chrome.storage.session.get("hidden");
    await chrome.storage.session.set({ hidden: [...hidden, bareUrl(tab.url)].slice(-200) });
  }
  if (what === "save") {
    const post = (await spots())[tab.id]?.post;
    return post && ((await server("save", post)).new ? "Saved to your Shortlist." : "You already have this job in Dossier.");
  }
}

// The button in the popup. It looks anew, so it also works where the card was sent away.
async function onAsk(tabId) {
  const { url } = await chrome.tabs.get(tabId);
  if (!url || !(known(url) || elsewhere(url))) return "Dossier doesn't apply on this site";
  const post = await seeJob(tabId, url);
  if (!post) return "Dossier sees no job with an Apply button or a form on this page";
  const got = await api("here", { ...post, asked: true });
  if (got.sent) return "You already applied for this job";
  if (!got.ready) return "Finish your profile in Dossier first";
  if (got.maybe) { // asked again on the page, where it is said why
    await keepSpot(tabId, { post, maybe: true });
    await showCard(tabId, { offer: true, title: post.title.slice(0, 160), company: post.company.slice(0, 80), form: post.form, ...got, auto: false });
    return "";
  }
  begin(tabId, "person", { post });
  return "";
}

async function ensureAlarm() {
  if (!(await chrome.alarms.get("poll"))) await chrome.alarms.create("poll", { periodInMinutes: 0.5 });
}
chrome.alarms.onAlarm.addListener((a) => { if (a.name === "poll") return tick(); });
chrome.runtime.onInstalled.addListener(async ({ reason }) => {
  await ensureAlarm();
  if (reason !== "install" || chrome.runtime.getManifest().version_name === "app") return;
  if (solo) return void chrome.tabs.create({ url: DossierLink.home });
  try { await fetch(DossierLink.home, { signal: AbortSignal.timeout(5000) }); } catch { return; } // nothing to show while Dossier is stopped
  await chrome.tabs.create({ url: `${DossierLink.home}#/connect` });
});
chrome.runtime.onStartup.addListener(ensureAlarm);
// A code is only kept when Dossier takes it, so a wrong one never replaces one that works.
async function pair(token) {
  if (solo) return true;
  const { token: old } = await chrome.storage.local.get("token");
  try {
    const res = await fetch(`${DossierLink.home}api/ext/jobs`, { headers: { "X-Dossier-Token": token }, signal: AbortSignal.timeout(10000) });
    if (!res.ok) return false;
  } catch { return false; }
  if (token !== old) await chrome.storage.local.set({ token });
  tick();
  return true;
}
chrome.runtime.onMessage.addListener((message, sender, reply) => {
  if (message?.type === "pair" && DossierLink.ours(sender)) {
    pair(String(message.token)).then(reply);
    return true;
  }
  if (message?.type === "spot" && sender.id === chrome.runtime.id && sender.tab) {
    onSpot(sender.tab, message.what).then((said) => reply(said || ""), () => reply(""));
    return true;
  }
  if (message?.type === "here" && sender.id === chrome.runtime.id && sender.url?.startsWith(chrome.runtime.getURL("popup.html"))) {
    onAsk(message.tabId).then(reply, (e) => reply(e.message));
    return true;
  }
  if (message?.type === "bar" && sender.id === chrome.runtime.id && sender.tab) {
    onBar(sender.tab.id, message.what, message.id).catch(() => {}).then(() => reply(true));
    return true;
  }
  if (message?.type === "model" && DossierLink.ours(sender)) { // Dossier's own page, through pair.js
    model(message.do, { which: message.which, task: message.task }).then((value) => reply({ value }), (e) => reply({ error: e.message }));
    return true;
  }
  if (message?.type === "begin" && DossierLink.ours(sender)) { // the person pressed the button and wants to see the first form
    chrome.storage.session.set({ front: true }).then(() => { reply(true); tick(true); });
    return true;
  }
  if (message?.type === "show" && DossierLink.ours(sender)) {
    (async () => {
      const { left = [] } = await chrome.storage.session.get("left");
      const tab = await chrome.tabs.update(left.find((x) => x.job_id === message.job_id).tabId, { active: true });
      await chrome.windows.update(tab.windowId, { focused: true });
      return true;
    })().catch(() => false).then(reply);
    return true;
  }
  if (message?.type === "rest" && solo && DossierLink.ours(sender)) { // the program inside has nothing left to do and is about to close
    chrome.storage.local.set({ wake: Date.now() + 1000 * Math.min(message.due, message.on ? NAP : Infinity) }).then(() => reply(true));
    return true;
  }
  if (message?.type !== "look" || sender.id !== chrome.runtime.id) return;
  chrome.storage.session.set({ waiting: 0 }).then(badge).then(() => { reply(true); tick(true); });
  return true;
});
ensureAlarm();
