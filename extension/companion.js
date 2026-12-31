"use strict";
/* The LinkedIn companion, in the browser's side panel. While it is open and turned on, it looks at the LinkedIn tab in front, asks Dossier
   what it thinks of the job there, and shows a message to send. It sends one itself only when the person turned that on.
   The contract is docs/companion.md. */
const $ = (id) => document.getElementById(id);
const LINKEDIN = { origins: ["https://www.linkedin.com/*"] };
const LOOK_EVERY = 1500;
const say = (t) => ($("msg").textContent = t || "");
const show = (which) => { ["pair", "off", "app"].forEach((id) => ($(id).hidden = id !== which)); $("settings").hidden = which !== "app"; };

// ---------- one page at a time ----------
const BACK = { job: ["jobs", "All jobs"], people: ["job", "The job"], write: ["people", "Who is hiring"], settings: ["", "Back"] };
let view = "jobs", before = "jobs";
function turn(to, byPerson = true) {
  if (to === "settings" && view !== "settings") before = view;
  if (to === view) return;
  view = to;
  for (const page of document.querySelectorAll(".view")) page.hidden = page.id !== `v-${to}`;
  $("back").hidden = !BACK[to];
  if (BACK[to]) $("backto").textContent = BACK[to][1];
  if (!byPerson) return;
  scrollTo(0, 0);
  document.querySelector(`#v-${to} h2`).focus(); // so that a screen reader starts at the top of it
}

let token = "", liked = 65, timer = 0, last = "", open = null, front = "", offered = ""; // open: the job shown. front: the one on the page
const seen = new Map(); // address -> the job as read and as rated

async function call(path, body) {
  let res;
  try { res = await DossierLink.post(`/api/ext/${path}`, body, token); } catch {
    throw new Error(DossierLink.solo ? "Dossier couldn't start. Try again" : "Dossier isn't running. Open Dossier, then try again");
  }
  const data = await res.json().catch(() => ({}));
  if (res.status === 401) { stopLooking(); show("pair"); }
  if (!res.ok) throw new Error(data.error || `Dossier answered ${res.status}`);
  return data;
}
const ai = (task) => DossierAI.run(task, (path, body) => call(`ai/${path}`, body));
const element = (tag, text, more = {}) => Object.assign(document.createElement(tag), { textContent: text, ...more });
const verdict = (job) => job.fit ?? job.score;
const band = (n) => (n >= 70 ? "strong" : n >= 55 ? "good" : n >= 40 ? "possible" : "weak");
const badge = (e, job) => { e.textContent = verdict(job); e.className = `score ${band(verdict(job))}`; return e; };
const worth = (job) => !job.blocked && job.opening !== false && verdict(job) >= liked;

// ---------- looking ----------
async function look() {
  if (document.visibilityState !== "visible") return;
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!/^https:\/\/www\.linkedin\.com\//.test(tab?.url || "")) { $("watch").textContent = "Open LinkedIn and browse jobs. I'll read along."; return; }
  let got = null;
  try { got = (await chrome.scripting.executeScript({ target: { tabId: tab.id }, func: readLinkedIn }))[0].result; } catch { return; }
  // Read twice the same, so a page that is still changing from one job to the next isn't mixed up.
  const now = JSON.stringify(got);
  if (now !== last) { last = now; return; }
  if (!got) { $("watch").textContent = "Nothing to rate on this page."; return; }
  if (got.kind === "person") return offer(got);
  if (got.kind === "company") return aboutPage(got);
  offered = "";
  $("watch").textContent = "";
  if (got.kind === "posts" && front) { front = ""; if (view === "job") turn("jobs", false); } // back in the feed, so back to the list
  for (const job of got.kind === "posts" ? got.posts : [got]) await consider(job, got.kind === "job");
}

async function consider(job, inFront) {
  let known = seen.get(job.url);
  const moved = inFront && front !== job.url;
  if (moved) front = job.url;
  if (!known) {
    known = { ...job, ...(await call("companion/see", job)) };
    seen.set(job.url, known);
    listSeen();
    if (moved || !open) arrive(known, inFront);
    await judge(job, known);
    if (worth(known) && !known.job_id) await keep(known);
    if (worth(known)) {
      if (job.kind === "post") { spotted(known); await lookUp(known); }
      queue(known);
    }
    listSeen();
    if (open === known) display(known);
    return;
  }
  // The hiring team often appears a moment after the rest.
  const more = job.people.filter((p) => !known.people.some((q) => q.url === p.url));
  if (more.length) {
    known.people = [...known.people, ...more];
    if (known.job_id) { await keep(known); if (worth(known)) queue(known); } else if (open === known) display(known);
  }
  if (moved) arrive(known, true);
}

// A job that came on screen. A message being written isn't taken away for it.
function arrive(job, inFront) {
  if (view === "write") return;
  display(job);
  if (inFront && view !== "settings") turn("job", false);
}

async function judge(job, known) {
  try {
    const { task, limit } = await call("companion/fit", job);
    if (limit) say("The AI has rated its share of jobs for today. The plain score is shown.");
    if (task) Object.assign(known, await ai(task));
  } catch (e) { say(e.message); } // the plain score stays
}

async function keep(job) {
  Object.assign(job, await call("companion/keep", job));
  if (open === job) display(job);
}

// ---------- showing ----------
function display(job) {
  const same = open === job;
  open = job;
  if (!same) { say(""); if (view === "people") turn("job", false); }
  badge($("score"), job);
  $("fits").textContent = { strong: "Strong match", good: "Good match", possible: "Possible match", weak: "Weak match" }[band(verdict(job))];
  $("title").textContent = job.title;
  $("where").textContent = [job.company, job.location].filter(Boolean).join(", ");
  $("why").textContent = job.why || "";
  $("reasons").replaceChildren(...job.reasons.slice(0, 4).map((r) => {
    const li = element("li", "", { className: r.points < 0 ? "less" : "" });
    li.append(element("b", `${r.points > 0 ? "+" : ""}${r.points}`), element("span", r.text));
    return li;
  }));
  $("keep").textContent = job.job_id ? "Kept in your Shortlist" : "Keep this job";
  $("keep").disabled = !!job.job_id;
  const people = job.people || [], emails = (job.emails || []).map((e) => (typeof e === "string" ? { address: e } : e));
  const rows = [
    ...people.map((p) => row(p.name, p.role, p.contacted, "Write a message", { url: p.url }, p.name)),
    ...emails.map((e) => row(e.address, e.site ? `Address on ${e.site}` : "Address in the post", e.contacted, "Write an email", { email: e.address }, e.address)),
  ];
  $("people").replaceChildren(...rows);
  $("hiring").hidden = !job.job_id;
  $("hiring").textContent = rows.length ? `Who is hiring (${rows.length})` : "Find who is hiring";
  $("noteam").hidden = rows.length > 0;
  $("search").hidden = !job.company;
  $("goto").hidden = job.kind !== "post";
  $("employer").hidden = emails.length > 0 || job.kind !== "post" || (!job.company && !job.links?.length);
  $("searched").textContent = job.searched === undefined ? "" : emails.length ? "" : job.searched ? `No address for applicants on ${job.searched}.` : "";
}

// ---------- openings spotted in the feed ----------
const target = (job) => job.links?.[0] || job.url;
function spotted(job) {
  const b = $("spotted");
  b.hidden = false;
  $("spottedwhat").textContent = `${job.title}${job.company ? ` at ${job.company}` : ""}`;
  b.dataset.url = job.url;
  chrome.notifications?.create(`opening ${target(job)}`, { type: "basic", iconUrl: "icon.png", title: "Job opening spotted",
    message: `${job.title}${job.company ? ` at ${job.company}` : ""}. Click to go to it.` });
}
chrome.notifications?.onClicked.addListener((id) => {
  if (!id.startsWith("opening ")) return;
  chrome.tabs.create({ url: id.slice(8) });
  chrome.notifications.clear(id);
});

// An address for applicants, from the employer's own website when the post or their About page names it.
async function lookUp(job, website = "") {
  if (!job.job_id || (job.emails || []).length || (!website && !job.links?.length)) return;
  try {
    Object.assign(job, await call("companion/employer", { job_id: job.job_id, website, links: job.links }));
    if (open === job) display(job);
  } catch (e) { say(e.message); }
}

function row(name, role, contacted, label, who, shown) {
  const li = element("li", "");
  li.append(element("i", name[0].toUpperCase(), { ariaHidden: "true" }), element("strong", name), element("span", role));
  if (contacted) li.append(element("span", `You wrote on ${contacted.slice(0, 10)}`, { className: "wrote" }));
  const b = element("button", label);
  b.addEventListener("click", () => compose(who, shown).catch((e) => say(e.message)));
  li.append(b);
  return li;
}

function listSeen() {
  const jobs = [...seen.values()].sort((a, b) => verdict(b) - verdict(a)).slice(0, 15);
  $("none").hidden = !!jobs.length;
  $("seen").replaceChildren(...jobs.map((j) => {
    const li = element("li", ""), b = element("button", ""), what = element("span", j.title);
    if (j.company) what.append(element("small", j.company));
    b.append(badge(element("span", ""), j), what);
    b.addEventListener("click", () => { display(j); turn("job"); });
    li.append(b);
    return li;
  }));
}

// On somebody's profile: offer to add them to the job looked at last.
function offer(person) {
  const job = open;
  const key = `${job?.job_id} ${person.url}`;
  if (!job?.job_id || (job.people || []).some((p) => p.url === person.url)) { offered = ""; $("watch").textContent = ""; return; }
  if (offered === key) return;
  offered = key;
  $("watch").replaceChildren(element("span", `Hiring for ${job.title}? `));
  const b = element("button", `Add ${person.name} to this job`);
  b.addEventListener("click", async () => {
    job.people = [...(job.people || []), { name: person.name, role: person.role, url: person.url }];
    try { await keep(job); $("watch").textContent = ""; offered = ""; turn("people"); } catch (e) { say(e.message); }
  });
  $("watch").append(b);
}

// On a company's About page: if it's the employer of the job shown, look on their website.
const bare = (s) => s.toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");
let asked = "";
async function aboutPage(page) {
  const job = open;
  if (!job?.job_id || !job.company || asked === `${job.job_id} ${page.website}`) return;
  const [a, b] = [bare(job.company), bare(page.name)];
  if (!a || !b || !(a.includes(b) || b.includes(a))) return;
  asked = `${job.job_id} ${page.website}`;
  await lookUp(job, page.website);
  queue(job);
}

// ---------- writing ----------
let writing = null; // {who, draft, kind, edited, job}

async function compose(who, name) {
  const job = open, got = await call("companion/draft", { job_id: job.job_id, ...who });
  const mine = (writing = { who, draft: got.draft, kind: who.email ? "message" : "note", edited: false, job });
  turn("write");
  $("to").textContent = `To ${name}`;
  $("already").hidden = !got.contacted;
  $("already").textContent = got.contacted ? `You already wrote to them on ${got.contacted.slice(0, 10)}.` : "";
  $("kinds").hidden = !!who.email;
  $("subject").hidden = !who.email;
  $("go").textContent = who.email ? "Open in your email" : "Copy and open their profile";
  fill();
  if (!got.task) return;
  say("The AI is writing a better one...");
  try {
    const { draft } = await ai(got.task);
    if (writing !== mine) return;
    say("");
    if (!mine.edited) { mine.draft = draft; fill(); } // never over the person's own words
  } catch (e) { if (writing === mine) say(e.message); }
}

function fill() {
  $("subject").value = writing.draft.subject;
  $("words").value = writing.draft[writing.kind];
  for (const b of $("kinds").children) b.setAttribute("aria-pressed", b.dataset.kind === writing.kind);
  count();
}
const count = () => ($("count").textContent = writing.kind === "note" ? `${$("words").value.length} of 200 characters` : "");
$("words").addEventListener("input", () => { writing.edited = true; writing.draft[writing.kind] = $("words").value; count(); });
$("subject").addEventListener("input", () => { writing.edited = true; writing.draft.subject = $("subject").value; });
$("kinds").addEventListener("click", (e) => { if (e.target.dataset.kind) { writing.kind = e.target.dataset.kind; fill(); } });

const on = (id, fn) => $(id).addEventListener("click", async () => { try { await fn(); } catch (e) { say(e.message); } });
on("go", async () => {
  const words = $("words").value;
  if (writing.who.email) {
    const address = encodeURIComponent(writing.who.email).replace("%40", "@");
    await chrome.tabs.create({ url: `mailto:${address}?subject=${encodeURIComponent($("subject").value)}&body=${encodeURIComponent(words)}` });
    return;
  }
  await navigator.clipboard.writeText(words);
  await chrome.tabs.create({ url: writing.who.url });
  say("Copied. Press Connect or Message there, paste, read it once more and send.");
});
on("done", async () => {
  const { job, who } = writing;
  Object.assign(job, await call("companion/sent", { job_id: job.job_id, ...who }));
  display(job);
  turn("people");
});
on("hiring", () => turn("people"));
on("settings", () => turn("settings"));
on("backto", () => turn(BACK[view][0] || before));
on("keep", () => keep(open));
on("goto", () => chrome.tabs.create({ url: target(open) }));
on("spottedgo", () => { const job = seen.get($("spotted").dataset.url); $("spotted").hidden = true; display(job); turn("job"); return chrome.tabs.create({ url: target(job) }); });
on("spottedno", () => ($("spotted").hidden = true));
// Their website if the post links it, else their About page on LinkedIn, which the panel reads once the person is there.
on("employer", async () => {
  const job = open;
  if (!job.job_id) await keep(job);
  await lookUp(job);
  if ((job.emails || []).length) return;
  await chrome.tabs.create({ url: job.companyPage || `https://www.linkedin.com/search/results/companies/?keywords=${encodeURIComponent(job.company)}` });
  say("Open their About page. I'll look on the website named there.");
});
on("search", () => chrome.tabs.create({ url: `https://www.linkedin.com/search/results/people/?keywords=${encodeURIComponent(`${open.company} recruiter`)}` }));

// ---------- sending by itself ----------
let auto = {}, pause = 20, cancelled = false, pumping = false;
const waiting = [], queued = new Set();
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function queue(job) {
  if (!job.job_id || queued.has(job.job_id) || (!auto.linkedin && !auto.email)) return;
  const people = job.people || [], emails = (job.emails || []).filter((e) => typeof e !== "string" && !e.manual);
  if ([...people, ...emails].some((x) => x.contacted)) return; // one message for each job
  const who = auto.linkedin && people[0] ? { url: people[0].url } : auto.email && emails[0] ? { email: emails[0].address } : null;
  if (!who) return;
  queued.add(job.job_id);
  waiting.push({ job, who, name: who.email || people[0].name });
  pump().catch((e) => say(e.message));
}

async function pump() {
  if (pumping) return;
  pumping = true;
  try {
    while (waiting.length && timer) {
      const next = waiting.shift();
      try { await sendOne(next); } catch (e) { say(e.message); }
    }
  } finally { pumping = false; $("going").hidden = true; }
}

// The countdown, and any longer wait the limits ask for. False when the person said no, or sending or the companion was turned off.
async function countdown(seconds, name, channel) {
  for (let left = seconds; left > 0; left--) {
    if (cancelled || !timer || !auto[channel]) return false;
    $("goingwhat").textContent = `Writing to ${name} in ${left} seconds.`;
    await sleep(1000);
  }
  return !cancelled && !!timer && auto[channel];
}

async function sendOne({ job, who, name }) {
  const channel = who.email ? "email" : "linkedin", body = { job_id: job.job_id, ...who };
  const got = await call("companion/draft", body);
  let draft = got.draft;
  if (got.task) try { draft = (await ai(got.task)).draft; } catch { /* the plain draft, which is made from the profile alone */ }
  cancelled = false;
  $("going").hidden = false;
  if (!(await countdown(pause, name, channel))) return;
  if (who.email) {
    let out = await call("companion/email", { ...body, subject: draft.subject, body: draft.message });
    while (out.wait) {
      if (!(await countdown(out.wait, name, channel))) return;
      out = await call("companion/email", { ...body, subject: draft.subject, body: draft.message });
    }
    return finished(job, out, name, out.state, out.why);
  }
  let go = await call("companion/claim", body);
  while (go.wait) {
    if (!(await countdown(go.wait, name, channel))) return;
    go = await call("companion/claim", body);
  }
  $("goingwhat").textContent = `Writing to ${name}...`;
  const result = await onProfile(who.url, { name, note: draft.note, message: draft.message });
  const out = await call("companion/report", { ...body, ...result });
  if (result.stop) await readOptions();
  finished(job, out, name, result.state, result.why);
}

// In a tab behind the one being read. It is closed only when the message certainly went.
async function onProfile(url, msg) {
  let tab;
  try {
    tab = await chrome.tabs.create({ url, active: false });
    for (const end = Date.now() + 30000; (await chrome.tabs.get(tab.id)).status !== "complete"; await sleep(300)) if (Date.now() > end) return { state: "failed", why: "The profile took too long to load" };
  } catch { return { state: "failed", why: "The profile couldn't be opened" }; }
  try {
    const [{ result }] = await chrome.scripting.executeScript({ target: { tabId: tab.id }, func: sendOnLinkedIn, args: [msg] });
    if (result?.state === "sent") await chrome.tabs.remove(tab.id);
    return result || { state: "unsure", why: "The page didn't answer" };
  } catch { return { state: "unsure", why: "The page changed while it was being sent" }; }
}

function finished(job, out, name, state, why) {
  Object.assign(job, { people: out.people, emails: out.emails });
  say(state === "sent" ? `Sent to ${name}.` : state === "failed" ? `Not sent to ${name}: ${why}.` : `${name} may or may not have got it: ${why}. Check before writing again.`);
  if (open === job) display(job);
}

async function readOptions(change = {}) {
  const got = await call("companion/options", change);
  auto = { linkedin: got.linkedin, email: got.email };
  for (const channel of ["linkedin", "email"]) $(`auto-${channel}`).checked = got[channel];
  $("linkedinwarn").hidden = !got.linkedin;
  $("cap-linkedin").textContent = got.per_day.linkedin;
  $("mail").hidden = !got.email || DossierLink.solo;
  $("mailstate").textContent = got.mail_user ? `Emails go from ${got.mail_user}, with your resume attached.` : "Sign in to the mailbox they should come from. For Gmail, make an app password in your Google account.";
  if (got.mail_user && !$("mail-user").value) { $("mail-user").value = got.mail_user; $("mail-host").value = got.mail_host; $("mail-port").value = got.mail_port; }
}
for (const channel of ["linkedin", "email"]) $(`auto-${channel}`).addEventListener("change", async () => {
  try {
    if (channel === "email" && DossierLink.solo && $("auto-email").checked) { $("auto-email").checked = false; return say("The full extension can't send email. Use the Dossier app for that."); }
    await readOptions({ [channel]: $(`auto-${channel}`).checked });
  } catch (e) { say(e.message); }
});
on("mail-save", async () => {
  await call("companion/mail", { user: $("mail-user").value, password: $("mail-password").value, host: $("mail-host").value, port: Number($("mail-port").value) });
  $("mail-password").value = "";
  await readOptions();
  say("Signed in and saved.");
});
on("cancel", () => { cancelled = true; $("going").hidden = true; });

// ---------- on and off ----------
function stopLooking() { clearInterval(timer); timer = 0; }
function startLooking() {
  show("app");
  stopLooking();
  readOptions().catch((e) => say(e.message));
  let busy = false;
  timer = setInterval(async () => {
    if (busy) return;
    busy = true;
    try { await look(); } catch (e) { say(e.message); last = ""; }
    busy = false;
  }, LOOK_EVERY);
}

$("agree").addEventListener("change", () => ($("on").disabled = !$("agree").checked));
on("on", async () => {
  if (!(await chrome.permissions.request(LINKEDIN))) return say("Without permission for linkedin.com there is nothing to read.");
  await chrome.storage.local.set({ companion: true });
  startLooking();
});
on("stop", async () => {
  stopLooking();
  await chrome.storage.local.set({ companion: false });
  await chrome.permissions.remove(LINKEDIN).catch(() => {}); // stays if the person allowed all sites for auto-apply
  $("agree").checked = false;
  $("on").disabled = true;
  turn("jobs", false);
  show("off");
});
on("paired", start);
$("liked").addEventListener("change", async () => {
  liked = Math.min(100, Math.max(30, Number($("liked").value) || 65));
  $("liked").value = liked;
  await chrome.storage.local.set({ companionLiked: liked });
});

async function start() {
  const kept = await chrome.storage.local.get(["token", "companion", "companionLiked", "companionPause"]);
  token = kept.token || "";
  liked = kept.companionLiked || 65;
  pause = kept.companionPause || 20; // seconds to stop a message that goes by itself. The tests shorten it
  $("liked").value = liked;
  if (!token && !DossierLink.solo) return show("pair");
  if (kept.companion && (await chrome.permissions.contains(LINKEDIN))) return startLooking();
  show("off");
}
start();
