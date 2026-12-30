/* New jobs on the left, the chosen one on the right. Deciding on one brings up the next. */
import { $, $$, h, icon, later, memory, swap, typing } from "../lib/dom.js";
import { get } from "../lib/api.js";
import { company, count, daysAgo, kind, num, title } from "../lib/format.js";
import { profile, state, subscribe } from "../lib/store.js";
import { go, quietly } from "../lib/router.js";
import { choice, empty, guard, menuButton, toast, waiting } from "../lib/ui.js";
import { addJob } from "../parts/add-job.js";
import { posting, verdict } from "../parts/job-bits.js";
import { jobView, READING } from "../parts/job-view.js";
import { move, moveMany } from "../parts/moves.js";
import { findJobs } from "../main.js";

const FOLDERS = ["inbox", "skipped", "closed"], PART = 60;
const when = (n) => (n == null ? "No date" : n <= 0 ? "Today" : n === 1 ? "Yesterday" : n < 7 ? "This week" : n < 31 ? "This month" : "Older");
/* The heading a job stands under, for each way to sort. */
const HEAD = { best: (j) => verdict(j.score), new: (j) => when(daysAgo(j.posted || j.created_at)), company: () => "" };
const NONE = { min: 0, type: "", source: "", company: "", days: 0, open: false };
const SORTS = { best: ["Best match", (a, b) => b.score - a.score || (b.posted || "").localeCompare(a.posted || "")], new: ["Newest", (a, b) => (b.posted || b.created_at).localeCompare(a.posted || a.created_at) || b.score - a.score], company: ["Company", (a, b) => company(a).localeCompare(company(b)) || b.score - a.score] };

export default {
  title: "Jobs", cls: "fixed",
  async open(root, args) {
    let folder, all = [], list = [], id = null, view = null, shown = PART, me = {}, q = "", anchor = null, dead = false, tab = READING[0];
    let f = { ...NONE, ...memory.get("filter", {}) }, sort = memory.get("sort", "best");
    if (!SORTS[sort]) sort = "best";
    const picked = new Set();
    const narrow = matchMedia("(max-width: 900px)");
    const heads = h("div", { class: "folders" }), bar = h("div", { class: "filters" }), rows = h("div", { class: "rows scroll", role: "listbox", "aria-label": "Jobs", tabindex: "0", "aria-multiselectable": "true" }), bulk = h("div", { class: "bulk", hidden: true }), pane = h("section", { class: "sheet scroll", "aria-label": "Job" });
    const search = h("input", { type: "search", placeholder: "Filter by word or company", "aria-label": "Filter by word or company", autocomplete: "off" });
    const split = h("div", { class: "split" }, h("section", { class: "side", "aria-label": "List of jobs" }, h("div", { class: "sidehead" }, h("h1", {}, "Jobs"), h("button", { class: "tool", "aria-label": "Add a job yourself", title: "Add a job yourself", onclick: guard(addJob) }, icon("plus"))), heads, h("label", { class: "inline" }, icon("search", 18), search), bar, bulk, rows), pane);
    root.append(split);

    const load = async (keep) => {
      const mine = folder;
      const [{ jobs }, p] = await Promise.all([get(`/api/jobs?folder=${folder}&q=${encodeURIComponent(q)}`), profile()]);
      if (dead || mine !== folder) return;
      all = jobs; me = p;
      if (!keep) { shown = PART; picked.clear(); }
      sift();
    };
    const sift = () => {
      list = all.filter((j) => j.score >= f.min && (!f.type || kind(j.job_type) === f.type) && (!f.source || j.source === f.source) && (!f.company || company(j) === f.company) && (!f.open || !j.blocked) && (!f.days || (daysAgo(j.posted || j.created_at) ?? 999) <= f.days)).sort(SORTS[sort][1]);
      drawFilters(); drawRows();
      if (!list.some((j) => j.id === id)) { if (narrow.matches) select(null); else select(list[0]?.id ?? null, true); } else markRow();
    };
    const set = (change) => { f = { ...f, ...change }; memory.set("filter", { ...f, company: "" }); shown = PART; sift(); rows.scrollTop = 0; };
    const drawHeads = () => { const c = state.counts; swap(heads, choice("Which jobs", [{ value: "inbox", label: "New", n: num(c.inbox) }, { value: "skipped", label: "Skipped", n: num(c.skipped) }, ...(c.closed || folder === "closed" ? [{ value: "closed", label: "Set aside", n: num(c.closed) }] : [])], folder, (v) => go(v === "inbox" ? "jobs" : "jobs/" + v))); };
    const some = (key) => { const n = new Map(); for (const j of all) { const v = key(j); if (v) n.set(v, (n.get(v) || 0) + 1); } return [...n].sort((a, b) => b[1] - a[1]); };
    const drawFilters = () => {
      const pick = (label, on, items) => menuButton({ class: "filter" + (on ? " on" : "") }, [h("span", { class: "cut" }, label), icon("down", 15)], items, { cls: "long" });
      const from = (key, any, list) => () => [{ label: any, checked: !f[key], onclick: () => set({ [key]: NONE[key] }) }, ...list.slice(0, 40).map(([v, n, label]) => ({ label: label || v, hint: n == null ? null : num(n), checked: f[key] === v, onclick: () => set({ [key]: v }) }))];
      const used = Object.keys(NONE).some((k) => f[k] !== NONE[k]);
      swap(bar, pick(f.min ? `Match ${f.min}+` : "Any match", f.min, from("min", "Any match", [[70, null, "70 and up, strong"], [55, null, "55 and up, good"], [40, null, "40 and up, possible"]])),
        pick(f.type || "Kind of work", f.type, from("type", "Any kind of work", some((j) => kind(j.job_type)))),
        pick(f.days ? (f.days === 1 ? "Today" : `Last ${f.days} days`) : "Any date", f.days, from("days", "Any date", [[1, null, "Since yesterday"], [7, null, "Last 7 days"], [30, null, "Last 30 days"]])),
        pick(f.company || "Company", f.company, from("company", "Any company", some(company))), pick(f.source || "Site", f.source, from("source", "Any site", some((j) => j.source))),
        all.some((j) => j.blocked) && folder !== "closed" && h("button", { class: "filter" + (f.open ? " on" : ""), "aria-pressed": String(f.open), onclick: () => set({ open: !f.open }) }, "Open to me"),
        used && h("button", { class: "filter clear", onclick: () => set({ ...NONE }) }, "Clear"));
      const info = h("div", { class: "info" }, h("span", { class: "quiet" }, count(list.length, "job")), menuButton({ class: "sort" }, [icon("sort", 16), SORTS[sort][0]], () => Object.entries(SORTS).map(([k, [label]]) => ({ label, checked: sort === k, onclick: () => { sort = k; memory.set("sort", k); sift(); rows.scrollTop = 0; } })), { align: "end" }));
      bar.append(info);
    };
    const line = (j) => posting(j, { country: me.country, role: "option", id: "job" + j.id, "data-id": j.id, "aria-selected": "false", class: "row posting" + (picked.has(j.id) ? " picked" : "") },
      h("span", { class: "tick", "aria-hidden": "true" }, h("i", {}, icon("check", 16))),
      j.blocked ? h("span", { class: "limited", title: "The post limits this job to other places. You can still apply" }, icon("lock", 14), h("span", { class: "sr" }, "Limited to other places")) : null);
    /* Rows from one place in the list to another, with a heading wherever a new group starts. */
    const lines = (from, to) => list.slice(from, to).flatMap((j, i) => { const name = HEAD[sort](j), last = list[from + i - 1]; return [name && (!last || HEAD[sort](last) !== name) && h("div", { class: "grouphead", "aria-hidden": "true" }, name), line(j)].filter(Boolean); });
    const drawRows = () => {
      if (!list.length) {
        const first = folder === "inbox" && !all.length && !q;
        swap(rows, !state.has_profile && first ? empty("Start with your profile", "Dossier scores jobs and writes letters from it.", h("a", { class: "btn key", href: "#/welcome" }, "Set up Dossier"))
          : first ? empty("You're through the list", state.fetching.running ? "Dossier is looking for more right now." : "Dossier looks for new jobs every 12 hours. You can also look now.", !state.fetching.running && h("button", { class: "btn key", onclick: guard(findJobs) }, "Find new jobs"))
          : all.length || q ? empty("Nothing matches", "Loosen a filter or use fewer words.", h("button", { class: "btn", onclick: () => { search.value = q = ""; f = { ...NONE }; memory.set("filter", f); guard(load)(); } }, "Clear filters"))
          : empty(folder === "skipped" ? "No skipped jobs" : "Nothing set aside", folder === "skipped" ? "Jobs you skip come here, in case you change your mind." : "Jobs with words you never want to see come here."));
        return;
      }
      swap(rows, lines(0, shown));
      drawBulk();
    };
    const more = () => { if (shown >= list.length) return; rows.append(...lines(shown, shown + PART)); shown += PART; };
    rows.addEventListener("scroll", () => { if (rows.scrollTop + rows.clientHeight > rows.scrollHeight - 900) more(); }, { passive: true });
    const markRow = (into) => { for (const r of $$(".row", rows)) { const on = +r.dataset.id === id; r.classList.toggle("on", on); r.setAttribute("aria-selected", String(on || picked.has(+r.dataset.id))); if (on) { rows.setAttribute("aria-activedescendant", r.id); if (into) r.scrollIntoView({ block: "nearest" }); } } };
    const select = async (next, soft) => {
      if (next === id && view) return markRow(!soft);
      if (view && (await view.close()) === false) return;
      view = null;
      id = next;
      while (id && list.findIndex((j) => j.id === id) >= shown) more();
      markRow(!soft);
      split.classList.toggle("open", !!id && !(soft && narrow.matches));
      const base = folder === "inbox" && !id ? "jobs" : "jobs/" + folder;
      quietly(id ? `${base}/${id}` : base);
      pane.scrollTop = 0;
      if (!id) return swap(pane, h("div", { class: "empty" }, h("p", {}, "Choose a job from the list to read it here.")));
      view = jobView(pane, id, { tab, ontab: (t) => { if (READING.includes(t)) tab = t; }, back: narrow.matches ? ["Jobs", "#/jobs" + (folder === "inbox" ? "" : "/" + folder)] : null });
    };
    const step = (n) => { const i = list.findIndex((j) => j.id === id); const next = list[i + n]; if (next) select(next.id); };
    const decide = guard(async (status) => {
      if (picked.size) { const ids = [...picked]; picked.clear(); return moveMany(ids, status); }
      if (!id || (status === "skipped" && folder === "skipped")) return;
      await move(id, status);
    });
    const pickOne = (jobId, range) => {
      if (range && anchor != null) { const a = list.findIndex((j) => j.id === anchor), b = list.findIndex((j) => j.id === jobId); for (const j of list.slice(Math.min(a, b), Math.max(a, b) + 1)) picked.add(j.id); } else if (!picked.delete(jobId)) picked.add(jobId);
      anchor = jobId;
      for (const r of $$(".row", rows)) { const on = picked.has(+r.dataset.id); r.classList.toggle("picked", on); }
      markRow(); drawBulk();
    };
    const drawBulk = () => {
      bulk.hidden = !picked.size; rows.classList.toggle("picking", picked.size > 0);
      if (picked.size) swap(bulk, h("b", {}, count(picked.size, "job")), h("button", { class: "btn small plain", onclick: () => { for (const j of list) picked.add(j.id); drawRows(); markRow(); } }, `Select all ${num(list.length)}`), h("span", { class: "grow" }),
        h("button", { class: "btn small", onclick: () => decide(folder === "skipped" ? "inbox" : "skipped") }, folder === "skipped" ? "Put back" : "Skip"), h("button", { class: "btn small key", onclick: () => decide("shortlist") }, "Shortlist"), h("button", { class: "tool", "aria-label": "Stop selecting", onclick: () => { picked.clear(); drawRows(); markRow(); } }, icon("close", 18)));
    };
    rows.addEventListener("click", (e) => { const r = e.target.closest(".row"); if (!r) return; const jobId = +r.dataset.id; if (e.target.closest(".tick") || e.shiftKey || e.ctrlKey || e.metaKey) { e.preventDefault(); return pickOne(jobId, e.shiftKey); } select(jobId); });
    search.addEventListener("input", later(guard(async () => { q = search.value.trim(); await load(); }), 220));
    search.addEventListener("keydown", (e) => { if (e.key === "Escape" && search.value) { e.preventDefault(); search.value = q = ""; guard(load)(); } if (e.key === "ArrowDown") { e.preventDefault(); rows.focus(); } });

    const keys = (e) => {
      if (typing(e) || e.ctrlKey || e.metaKey || e.altKey || e.defaultPrevented || document.querySelector("dialog[open], .menu")) return;
      const by = { ArrowDown: 1, j: 1, ArrowUp: -1, k: -1 }[e.key];
      if (by && !e.target.closest("[role=tablist], [role=radiogroup], .jobview")) { e.preventDefault(); return step(by); }
      if (e.key === "a" && folder !== "shortlist") { e.preventDefault(); decide("shortlist"); }
      if (e.key === "s") { e.preventDefault(); decide("skipped"); }
      if (e.key === "x" && id) { e.preventDefault(); pickOne(id); }
      if (e.key === "/") { e.preventDefault(); search.focus(); }
      if (e.key === "Escape") { if (picked.size) { picked.clear(); drawRows(); markRow(); } else if (narrow.matches && id) select(null); }
    };
    /* A decided job leaves the list, and its neighbour opens. */
    const moved = guard(async (e) => {
      const { ids, status } = e.detail;
      if (status === "undo") return load(true);
      if (status === folder) return;
      const i = list.findIndex((j) => j.id === id), gone = new Set(ids);
      all = all.filter((j) => !gone.has(j.id));
      const next = gone.has(id) ? (list.slice(i + 1).find((j) => !gone.has(j.id)) || list.slice(0, Math.max(0, i)).reverse().find((j) => !gone.has(j.id)))?.id ?? null : id;
      for (const x of ids) { const r = $("#job" + x, rows); if (r && ids.length === 1) { r.classList.add(status === "skipped" ? "left" : "right"); await new Promise((ok) => setTimeout(ok, 130)); } }
      const top = rows.scrollTop;
      list = list.filter((j) => !gone.has(j.id));
      if (next !== id) { if (narrow.matches) await select(null); else await select(next); }
      drawFilters(); drawRows(); rows.scrollTop = top; markRow(true);
    });
    const place = async ([to, job]) => {
      const next = FOLDERS.includes(to) ? to : "inbox", other = next !== folder;
      folder = next;
      drawHeads();
      if (other) { all = list = []; swap(rows, waiting(8)); id = null; }
      if (job) id = null;
      if (other) await load();
      const want = +job || null;
      if (want && all.some((j) => j.id === want)) { if (!list.some((j) => j.id === want)) { f = { ...NONE }; sift(); } await select(want); }
      else if (want) go("job/" + want);
      else if (narrow.matches) await select(null);
      return true;
    };
    addEventListener("keydown", keys);
    addEventListener("dossier:moved", moved);
    const off = subscribe(drawHeads), fresh = guard(() => load(true));
    addEventListener("dossier:searched", fresh); addEventListener("dossier:rescored", fresh);
    await place(args);
    return { args: (next) => { guard(place)(next); return true; }, async close() { if (view && (await view.close()) === false) return false; dead = true; off(); removeEventListener("keydown", keys); removeEventListener("dossier:moved", moved); removeEventListener("dossier:searched", fresh); removeEventListener("dossier:rescored", fresh); } };
  },
};
