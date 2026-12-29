"use strict";
/* The LinkedIn companion, in the browser's side panel. While it is open and turned on, it looks at the LinkedIn tab in front, asks Dossier
   what it thinks of the job there, and shows a message to send. It never sends one. The contract is docs/companion.md. */
const $ = (id) => document.getElementById(id);
const LINKEDIN = { origins: ["https://www.linkedin.com/*"] };
const LOOK_EVERY = 1500;
const say = (t) => ($("msg").textContent = t || "");
const show = (which) => ["pair", "off", "app"].forEach((id) => ($(id).hidden = id !== which));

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
const worth = (job) => !job.blocked && verdict(job) >= liked;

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
  offered = "";
  $("watch").textContent = "";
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
    if (moved || !open) display(known);
    await judge(job, known);
    if (worth(known) && !known.job_id) await keep(known);
    listSeen();
    if (open === known) display(known);
    return;
  }
  // The hiring team often appears a moment after the rest.
  const more = job.people.filter((p) => !known.people.some((q) => q.url === p.url));
  if (more.length) {
    known.people = [...known.people, ...more];
    if (known.job_id) await keep(known); else if (open === known) display(known);
  }
  if (moved && open !== known) display(known);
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
  $("job").hidden = false;
  if (!same) { $("draft").hidden = true; say(""); }
  $("score").textContent = verdict(job);
  $("score").classList.toggle("liked", worth(job));
  $("title").textContent = job.title;
  $("where").textContent = [job.company, job.location].filter(Boolean).join(", ");
  $("why").textContent = job.why || "";
  $("reasons").replaceChildren(...job.reasons.slice(0, 5).map((r) => element("li", `${r.points > 0 ? "+" : ""}${r.points}  ${r.text}`)));
  $("keep").textContent = job.job_id ? "Kept in your Shortlist" : "Keep this job";
  $("keep").disabled = !!job.job_id;
  $("team").hidden = !job.job_id;
  const people = job.people || [], emails = (job.emails || []).map((e) => (typeof e === "string" ? { address: e } : e));
  const rows = [
    ...people.map((p) => row(p.name, p.role, p.contacted, "Write a message", { url: p.url }, p.name)),
    ...emails.map((e) => row(e.address, "Address in the post", e.contacted, "Write an email", { email: e.address }, e.address)),
  ];
  $("people").replaceChildren(...rows);
  $("noteam").hidden = rows.length > 0;
  $("search").hidden = !job.company;
}

function row(name, role, contacted, label, who, shown) {
  const li = element("li", "");
  li.append(element("strong", name), element("span", role));
  if (contacted) li.append(element("span", `You wrote on ${contacted.slice(0, 10)}`));
  const b = element("button", label);
  b.addEventListener("click", () => compose(who, shown).catch((e) => say(e.message)));
  li.append(b);
  return li;
}

function listSeen() {
  const jobs = [...seen.values()].sort((a, b) => verdict(b) - verdict(a)).slice(0, 15);
  $("found").hidden = !jobs.length;
  $("seen").replaceChildren(...jobs.map((j) => {
    const li = element("li", ""), b = element("button", `${verdict(j)}  ${j.title}${j.company ? `, ${j.company}` : ""}`);
    b.addEventListener("click", () => display(j));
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
    try { await keep(job); $("watch").textContent = ""; offered = ""; } catch (e) { say(e.message); }
  });
  $("watch").append(b);
}

// ---------- writing ----------
let writing = null; // {who, draft, kind, edited, job}

async function compose(who, name) {
  const job = open, got = await call("companion/draft", { job_id: job.job_id, ...who });
  const mine = (writing = { who, draft: got.draft, kind: who.email ? "message" : "note", edited: false, job });
  $("draft").hidden = false;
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
  $("draft").hidden = true;
  display(job);
});
on("keep", () => keep(open));
on("search", () => chrome.tabs.create({ url: `https://www.linkedin.com/search/results/people/?keywords=${encodeURIComponent(`${open.company} recruiter`)}` }));

// ---------- on and off ----------
function stopLooking() { clearInterval(timer); timer = 0; }
function startLooking() {
  show("app");
  stopLooking();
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
  show("off");
});
on("paired", start);
$("liked").addEventListener("change", async () => {
  liked = Math.min(100, Math.max(30, Number($("liked").value) || 65));
  $("liked").value = liked;
  await chrome.storage.local.set({ companionLiked: liked });
});

async function start() {
  const kept = await chrome.storage.local.get(["token", "companion", "companionLiked"]);
  token = kept.token || "";
  liked = kept.companionLiked || 65;
  $("liked").value = liked;
  if (!token && !DossierLink.solo) return show("pair");
  if (kept.companion && (await chrome.permissions.contains(LINKEDIN))) return startLooking();
  show("off");
}
start();
