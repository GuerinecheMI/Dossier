/* The frame around every screen: the bar, the search box, keyboard shortcuts and the notice when the server stops. */
import { $, h, icon, later, mark, memory, swap, typing } from "./lib/dom.js";
import { api, get, post } from "./lib/api.js";
import { count, num, since } from "./lib/format.js";
import { add, again, go, here, start } from "./lib/router.js";
import { poll, refresh, state, stopPolling, subscribe } from "./lib/store.js";
import { closeMenu, dialog, guard, menu, menuButton, toast } from "./lib/ui.js";
import { palette } from "./parts/palette.js";
import { addJob } from "./parts/add-job.js";
import { startDock } from "./parts/dock.js";

add("today", () => import("./screens/today.js"));
add("jobs", () => import("./screens/jobs.js"));
add("job", () => import("./screens/job.js"));
add("applications", () => import("./screens/applications.js"));
add("auto", () => import("./screens/auto.js"));
add("profile", () => import("./screens/profile.js"));
add("import", () => import("./screens/import.js"));
add("answers", () => import("./screens/answers.js"));
add("search", () => import("./screens/search.js"));
add("settings", () => import("./screens/settings.js"));
add("welcome", () => import("./screens/welcome.js"));
add("practice", () => import("./screens/practice.js"));
add("replies", () => import("./screens/replies.js"));
add("connect", () => import("./screens/connect.js"));

const PAGES = [["today", "Today", "today"], ["jobs", "Jobs", "jobs"], ["applications", "Applications", "folder"], ["auto", "Auto-apply", "bolt"], ["profile", "Profile", "person"]];
const INSIDE = { job: "applications", replies: "applications", answers: "profile", import: "profile", search: "jobs" };

/* ---------- the bar ---------- */
const nav = h("nav", { class: "nav", "aria-label": "Pages" });
const sync = h("button", { class: "sync", "aria-haspopup": "true", "aria-expanded": "false", onclick: () => searchPanel() });
const gear = menuButton({ class: "tool", "aria-label": "Settings and help" }, icon("sliders"), () => [
  { label: "Where to look", icon: "globe", onclick: () => go("search") },
  { label: "Settings", icon: "sliders", onclick: () => go("settings") },
  { label: "Keyboard shortcuts", icon: "keyboard", hint: "?", onclick: shortcuts }, "-",
  ...[["", "Same as the computer"], ["light", "Light"], ["dark", "Dark"]].map(([v, label]) => ({ label, checked: memory.get("look", "") === v, onclick: () => setTheme(v) })),
], { align: "end" });
swap($("#bar"),
  h("a", { class: "brand", href: "#/today", "aria-label": "Dossier, today" }, mark(30), h("span", {}, "Dossier")), nav, h("span", { class: "grow" }),
  h("button", { class: "find", "aria-label": "Search or jump to", onclick: () => palette(commands()) }, icon("search"), h("span", {}, "Search or jump to"), h("kbd", {}, "Ctrl K")),
  sync, gear, h("span", { class: "runline" }));

export function setTheme(v) {
  memory.set("look", v);
  try { if (v) localStorage.setItem("dossier.theme", v); else localStorage.removeItem("dossier.theme"); } catch { /* private window */ }
  if (v) document.documentElement.dataset.theme = v; else delete document.documentElement.dataset.theme;
}
function drawNav() {
  const c = state.counts, place = INSIDE[here()] || here();
  const n = { jobs: c.inbox, applications: (c.shortlist || 0) + (c.ready || 0) + (c.applied || 0) + (c.interview || 0) + (c.offer || 0) };
  const call = { auto: state.apply?.waiting, profile: state.open_questions, applications: state.replies };
  swap(nav, PAGES.map(([key, name, pic]) => h("a", { href: "#/" + key, "aria-current": place === key ? "page" : null }, icon(pic, 21), h("span", {}, name),
    n[key] > 0 && h("span", { class: "n" }, num(n[key])), call[key] > 0 && h("span", { class: "badge", title: `${count(call[key], "thing")} waiting for you` }, call[key]))));
}
const progress = () => { const f = state.fetching; return f.total ? Math.min(100, (100 * f.results.length) / f.total) : f.running ? 8 : 0; };
function drawSync() {
  const f = state.fetching;
  sync.classList.toggle("busy", f.running || !!state.rescoring);
  $("#bar").style.setProperty("--done", Math.max(4, progress()));
  swap(sync, icon("refresh", 18), h("i", { class: "ring", "aria-hidden": "true" }), h("span", {}, f.running ? "Looking for jobs" : state.rescoring ? "Updating scores" : f.finished_at ? "Checked " + since(f.finished_at) : "Not checked yet"));
  sync.setAttribute("aria-label", sync.textContent);
}
function searchPanel() {
  const body = h("div", { class: "syncpanel" });
  const draw = () => {
    const f = state.fetching, bad = f.results.filter((r) => r.error), added = f.results.reduce((n, r) => n + r.added, 0);
    swap(body, h("h3", {}, f.running ? "Looking for jobs" : "Job search"),
      h("p", { class: "quiet" }, f.running ? f.total ? `${f.results.length} of ${count(f.total, "source")} read, ${added} new so far` : f.step || "Starting" : f.finished_at ? `Checked ${since(f.finished_at)}. Dossier looks by itself every 12 hours.` : "Dossier hasn't looked for jobs yet."),
      f.running && h("div", { class: "track", vars: { done: Math.max(4, progress()) } }, h("i")),
      f.results.length > 0 && h("ul", { class: "scroll" }, [...f.results].sort((a, b) => !!b.error - !!a.error || b.added - a.added).slice(0, 40).map((r) => h("li", {}, h("span", { class: "cut" }, r.name), h("span", { class: r.error ? "bad" : "quiet", title: r.error || r.note || "" }, r.error ? "Didn't answer" : r.added ? `${num(r.added)} new` : "Nothing new")))),
      !f.running && bad.length > 0 && h("p", { class: "quiet" }, "Sources that didn't answer are tried again next time."),
      h("footer", {}, h("button", { class: "btn", onclick: () => { closeMenu(); go("search"); } }, "Where to look"), h("button", { class: "btn key", disabled: f.running, onclick: guard(findJobs) }, f.running ? "Looking" : "Find new jobs")));
  };
  draw();
  const off = subscribe(draw);
  menu(sync, [body], { cls: "wide", align: "end" });
  const wait = new MutationObserver(() => { if (!body.isConnected) { off(); wait.disconnect(); } });
  wait.observe(document.body, { childList: true });
}
export async function findJobs() { await post("/api/fetch"); await poll(); }

/* ---------- commands and keys ---------- */
const commands = () => [
  ...PAGES.map(([key, name, pic]) => ({ label: name, icon: pic, group: "Go to", onclick: () => go(key) })),
  { label: "Saved answers", icon: "chat", group: "Go to", onclick: () => go("answers") },
  { label: "Replies from employers", icon: "letter", group: "Go to", onclick: () => go("replies") },
  { label: "Where to look", icon: "globe", group: "Go to", onclick: () => go("search") },
  { label: "Settings", icon: "sliders", group: "Go to", onclick: () => go("settings") },
  { label: "Find new jobs", icon: "refresh", group: "Do", onclick: guard(findJobs) },
  { label: "Add a job yourself", icon: "plus", group: "Do", onclick: guard(addJob) },
  { label: "Switch to " + (dark() ? "light" : "dark"), icon: dark() ? "sun" : "moon", group: "Do", onclick: () => setTheme(dark() ? "light" : "dark") },
  { label: "Keyboard shortcuts", icon: "keyboard", group: "Do", onclick: shortcuts },
];
const dark = () => (document.documentElement.dataset.theme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light")) === "dark";
function shortcuts() {
  const list = [["Anywhere", [["Ctrl K", "Search or jump to"], ["G then T, J, A or P", "Today, Jobs, Applications, Profile"], ["Z", "Undo the last move"], ["?", "This list"]]],
    ["In Jobs", [["Up, Down", "Previous and next job"], ["A", "Shortlist"], ["S", "Skip"], ["X", "Select several"], ["O", "Open the job page"], ["/", "Filter the list"]]],
    ["In an application", [["1 to 6", "Summary, post, letter, resume, notes, interview"], ["Ctrl Enter", "Approve"]]]];
  dialog("Keyboard shortcuts", h("div", { class: "keys" }, list.map(([name, rows]) => h("section", {}, h("h3", {}, name), h("dl", {}, rows.map(([k, v]) => h("div", {}, h("dt", {}, h("kbd", {}, k)), h("dd", {}, v))))))));
}
let g = 0;
addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); return palette(commands()); }
  if (typing(e) || e.ctrlKey || e.metaKey || e.altKey || document.querySelector("dialog[open], .menu")) return;
  if (e.key === "?") return shortcuts();
  if (e.key === "g") { g = Date.now(); return; }
  const to = Date.now() - g < 1200 && { t: "today", j: "jobs", a: "applications", p: "profile" }[e.key];
  g = 0;
  if (to) { e.stopImmediatePropagation(); go(to); }
}, true);

/* ---------- the server is gone, or back ---------- */
let gone = null;
addEventListener("dossier:gone", () => {
  if (gone || document.body.dataset.stopped) return;
  gone = h("div", { class: "gone", role: "alert" }, icon("power"), h("div", {}, h("b", {}, "Dossier isn't running"), h("span", {}, state.solo || location.protocol === "chrome-extension:" ? "Your data is safe. If this doesn't go away by itself, close this page and open Dossier from the browser's toolbar." : "Start it with the Dossier icon on your desktop. This page carries on by itself.")));
  document.body.append(gone);
  const retry = async () => { if (!gone) return; try { await api("GET", "/api/state"); } catch { setTimeout(retry, 2000); } };
  setTimeout(retry, 2000);
});
addEventListener("dossier:here", () => { if (!gone) return; gone.remove(); gone = null; toast("Dossier is running again"); poll(); if (!document.querySelector("dialog[open]") && !document.activeElement?.closest?.("textarea, input")) again(); });
export const stopped = () => { document.body.dataset.stopped = "1"; stopPolling(); };

subscribe(drawNav); subscribe(drawSync);
addEventListener("dossier:place", drawNav);
addEventListener("dossier:searched", () => { if (["welcome", "today"].includes(here())) return; const n = state.fetching.results.reduce((s, r) => s + r.added, 0); toast(n ? `${count(n, "new job")} found` : "No new jobs this time", n && here() !== "jobs" ? { action: "See them", onaction: () => go("jobs") } : {}); });
document.addEventListener("click", (e) => { if (e.target.closest(".skip")) { e.preventDefault(); $("#main").focus(); } });

(async () => {
  drawNav(); drawSync();
  try { await refresh(); } catch { /* the notice is up and the page comes back by itself */ }
  if (state.practice) practice();
  if (!state.has_profile && !location.hash) history.replaceState(null, "", "#/welcome");
  await start();
  startDock();
  poll();
})();
setInterval(drawSync, 60000);
/* A practice copy says what it is, and starts without anything an earlier one left in this browser. */
function practice() {
  if (memory.get("practice") !== state.practice) { try { for (const k of Object.keys(localStorage)) if (k.startsWith("dossier.")) localStorage.removeItem(k); } catch { /* private window */ } memory.set("practice", state.practice); delete document.documentElement.dataset.theme; }
  document.body.dataset.practice = "1";
  $("#bar").before(h("div", { class: "practice" }, h("span", {}, "Practice copy. It starts empty, can't see your own Dossier, and never sends anything."), h("button", { onclick: guard(async () => { await post("/api/quit"); stopped(); swap(document.body, h("main", { class: "page" }, h("div", { class: "empty" }, h("h2", {}, "The practice copy is closed"), h("p", {}, "What was in it is deleted. You can close this tab.")))); window.close(); }) }, "Close it")));
}
