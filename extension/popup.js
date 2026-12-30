"use strict";
const $ = (id) => document.getElementById(id);
const say = (t) => ($("msg").textContent = t);
let token = "";
const { solo, home } = DossierLink;

async function call(method, path, body) {
  let res;
  try {
    res = await fetch((solo ? "/" : home) + "api/ext/" + path, { method, headers: { "X-Dossier-Token": token, "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : undefined });
  } catch {
    throw new Error(solo ? "Dossier couldn't start. Try again" : "Dossier isn't running. Open Dossier on this computer, then try again");
  }
  const data = await res.json();
  if (res.status === 401) { show("pair"); }
  if (!res.ok) throw new Error(data.error);
  return data;
}
const show = (id) => { $("pair").hidden = id !== "pair"; $("work").hidden = id !== "work"; $("auto").hidden = id !== "work"; };
const tab = async () => (await chrome.tabs.query({ active: true, currentWindow: true }))[0];
const run = async (func, args = []) => {
  try {
    return (await chrome.scripting.executeScript({ target: { tabId: (await tab()).id }, func, args }))[0].result;
  } catch {
    throw new Error("The browser doesn't let extensions work on this page");
  }
};
const on = (id, fn) => $(id).addEventListener("click", async () => { $(id).disabled = true; try { await fn(); } catch (e) { say(e.message); } $(id).disabled = false; });
const bare = (u) => { try { const x = new URL(u); return x.hostname.replace(/^www\./, "") + x.pathname.replace(/\/(apply|application)?\/?$/, ""); } catch { return u; } };

async function load() {
  const { jobs } = await call("GET", "jobs");
  show("work");
  $("job").replaceChildren(new Option("No particular job (leaves the letter out)", ""), ...jobs.map((j) => new Option(j.company ? `${j.title}, ${j.company}` : j.title, j.id)));
  const here = bare((await tab()).url || "");
  const match = jobs.find((j) => bare(j.url) === here);
  if (match) $("job").value = match.id;
}
on("open", async () => {
  const at = await DossierLink.tab();
  if (at == null) await chrome.tabs.create({ url: home });
  else { const t = await chrome.tabs.update(at, { active: true }); await chrome.windows.update(t.windowId, { focused: true }); }
  window.close();
});
on("savecode", async () => { token = $("code").value.trim(); await load(); await chrome.storage.local.set({ token }); say("Paired"); look(); });
on("fill", async () => {
  const fields = await run(collectFields);
  if (!fields.length) return say("No empty form fields here. If the form sits inside a frame, open it in its own tab");
  const { values, unknown } = await call("POST", "match", { fields, job_id: Number($("job").value) || null });
  const n = await run(fillFields, [values]);
  say(`Filled ${n} of ${fields.length}. ` + (unknown.length ? `${unknown.length} new question${unknown.length > 1 ? "s" : ""} waiting in Saved answers. ` : "") + "Attach your CV, check every field, then submit it yourself.");
});
// The whole way, from the job on this page to its filled-in form: background.js does it, in the same tab. A site that isn't
// one of the four needs the browser's permission first.
on("here", async () => {
  const at = await tab(), site = at?.url && /^https:/.test(at.url) ? new URL(at.url).origin + "/*" : "";
  if (!site) return say("Open the page of a job first");
  if (!(await chrome.permissions.contains({ origins: [site] })) && !(await chrome.permissions.request(EVERYWHERE))) return say("Dossier can't work on this site without that permission");
  const wrong = await chrome.runtime.sendMessage({ type: "here", tabId: at.id });
  if (wrong) say(wrong); else window.close();
});
on("applied", async () => { if (!$("job").value) return say("Choose the job first"); await call("POST", "applied", { job_id: Number($("job").value) }); await load(); say("Marked as applied"); });
on("save", async () => { const r = await call("POST", "save", await run(readJob)); say(r.new ? "Saved to your Shortlist" : "You already have this job"); });
// On GitHub the page says who is signed in, so nothing needs typing. Somebody else's page only fills in the name.
on("cv", async () => {
  const at = await tab(), q = new URLSearchParams();
  if (/^https:\/\/github\.com\//.test(at?.url || "")) {
    const me = await run(() => document.querySelector('meta[name="user-login"]')?.content || "").catch(() => ""), seen = new URL(at.url).pathname.split("/")[1];
    if (me) { q.set("github", me); q.set("go", "1"); } else if (seen) q.set("github", seen);
  }
  await chrome.tabs.create({ url: chrome.runtime.getURL("cv.html") + (q.size ? "?" + q : "") });
});
// The side panel has to be asked for straight from the click, so the window is looked up beforehand.
let windowId;
chrome.windows.getCurrent().then((w) => (windowId = w.id));
on("companion", async () => {
  if (!chrome.sidePanel) return say("This browser has no side panel");
  await chrome.sidePanel.open({ windowId });
  window.close();
});
// Other sites need the browser's permission, which only a click here can ask for.
const EVERYWHERE = { origins: ["https://*/*"] };
async function showOthers() {
  const has = await chrome.permissions.contains(EVERYWHERE);
  $("others").textContent = has ? "Stop working on other job sites" : "Work on other job sites too";
  $("othersnote").textContent = has ? "Turn on Other sites in Dossier, on the Auto-apply page, to use it." : "Your browser will ask you to allow it.";
}
on("others", async () => {
  if (await chrome.permissions.contains(EVERYWHERE)) await chrome.permissions.remove(EVERYWHERE); else await chrome.permissions.request(EVERYWHERE);
  await showOthers();
  look();
});
showOthers();
// Auto-apply runs in background.js. The popup shows what it's doing and asks it to look for work now.
const showState = (status) => ($("state").textContent = status?.text || "Looking...");
const showLatest = (latest) => ($("latest").textContent = latest || "");
const look = () => chrome.runtime.sendMessage({ type: "look" }).catch(() => {});
chrome.storage.onChanged.addListener((changes, area) => { if (area !== "session") return; if (changes.status) showState(changes.status.newValue); if (changes.latest) showLatest(changes.latest.newValue); });
chrome.storage.session.get(["status", "latest"]).then(({ status, latest }) => { showState(status); showLatest(latest); });
look();
(async () => { ({ token = "" } = await chrome.storage.local.get("token")); if (!token && !solo) return show("pair"); try { await load(); } catch (e) { say(e.message); } })();
