/* What you want, and where Dossier looks for it. */
import { $, h, icon, swap } from "../lib/dom.js";
import { get, put } from "../lib/api.js";
import { count, num, since } from "../lib/format.js";
import { poll, profile, saveProfile, state, subscribe } from "../lib/store.js";
import { field, guard, read, toast, toggle } from "../lib/ui.js";
import { findJobs } from "../main.js";
import { KINDS, picks, regions, saver, wrong } from "./profile.js";

const nice = (link) => link.replace(/^https?:\/\/(www\.)?/i, "").replace(/\/$/, "");

export default {
  title: "Where to look",
  async open(root) {
    let [s, p] = await Promise.all([get("/api/settings"), profile(true)]);
    const want = h("div", { class: "grid" }), auto = h("div", {}), feeds = h("div", { class: "sources" }), boards = h("ul", { class: "items links" });
    const fill = () => {
      const w = p.preferences;
      swap(want,
        field({ key: "titles", label: "Job titles you want", list: true, value: w.titles, placeholder: "Add a title", hint: "The strongest sign that a job is for you" }),
        field({ key: "keywords", label: "Words you like in a title", list: true, value: w.keywords, placeholder: "Add a word", hint: "Counts for less than a full title" }),
        picks({ key: "job_types", label: "Kind of work", options: KINDS, value: w.job_types, multi: true }),
        regions(w.regions, "Jobs often say Africa or EMEA instead of naming a country. Your own country always counts"),
        field({ key: "searches", label: "Search for", list: true, value: w.searches, placeholder: "Add a search", hint: "For Himalayas, the one site here that can be searched by word. Left empty, your job titles are used" }),
        field({ key: "exclude", label: "Never show jobs that mention", list: true, value: w.exclude, placeholder: "Add a word", hint: "They're set aside, not deleted. You can still see them in Jobs" }),
        h("div", { class: "wide" }, toggle({ key: "elsewhere", label: "Also show remote jobs limited to other countries", hint: "They rank below the ones open to you", checked: w.elsewhere !== false })));
      swap(auto, toggle({ key: "auto", label: "Look for new jobs by itself", hint: "Every 12 hours, while Dossier is running", checked: s.auto }));
      swap(feeds, Object.entries(s.feed_names).map(([key, name]) => { const t = toggle({ key, label: name, hint: " ", checked: s.feeds[key] !== false }); t.name = name; return t; }));
      drawResults();
    };
    const said = (r) => (r.error ? "Didn't answer: " + r.error : r.found ? `${num(r.found)} read, ${r.added ? num(r.added) + " new" : "nothing new"}` + (r.note ? `. ${r.note}` : "") : r.note || "No jobs right now");
    const drawResults = () => {
      const of = Object.fromEntries(state.fetching.results.map((r) => [r.name, r]));
      for (const t of feeds.children) { const r = of[t.name], small = $("small", t); small.textContent = r ? said(r) : ""; small.hidden = !r; small.className = r?.error ? "bad" : ""; }
    };
    const extra = () => state.fetching.results.filter((r) => !Object.values(s.feed_names).includes(r.name));

    /* Company pages are saved as they come: the server knows which ones it can read. */
    const keep = async (change) => { const fresh = await get("/api/settings"); s = { ...s, boards: (await put("/api/settings", { ...fresh, boards: change(fresh.boards) })).boards }; drawBoards(); };
    const link = field({ key: "link", label: "Link to a career page", placeholder: "https://jobs.lever.co/company" });
    const drawBoards = () => swap(boards, s.boards.map((b) => {
      const r = extra().find((x) => b.toLowerCase().includes(x.name.toLowerCase()));
      return h("li", { class: "known" }, h("div", { class: "grow" }, h("a", { class: "cut", href: /^https?:\/\//i.test(b) ? b : "https://" + b, target: "_blank", rel: "noopener noreferrer" }, nice(b)), r && h("small", { class: r.error ? "bad" : "quiet" }, said(r))),
        h("button", { class: "tool", type: "button", title: "Remove", "aria-label": `Remove ${nice(b)}`, onclick: guard(async () => {
          const at = s.boards.indexOf(b);
          await keep((l) => l.filter((x) => x !== b));
          $("input", link).focus();
          toast("Career page removed", { action: "Undo", onaction: guard(() => keep((l) => [...l.slice(0, at), b, ...l.slice(at)])) });
        }) }, icon("bin", 18)));
    }));
    const addBoard = async (b) => {
      const box = $("input", link), v = box.value.trim();
      if (!v) return wrong(link, "Paste a link first");
      if (s.boards.some((x) => nice(x).toLowerCase() === nice(v).toLowerCase())) return wrong(link, "That page is already on your list");
      if (b?.getAttribute("aria-busy")) return;
      b?.setAttribute("aria-busy", "true");
      try { await keep((l) => [...l, v]); box.value = ""; toast("Career page added. It's read with the next search"); } catch (e) { if (e.code !== 0) wrong(link, e.message); } finally { b?.removeAttribute("aria-busy"); }
    };
    const addPage = h("button", { class: "btn" }, icon("plus", 18), "Add page");
    const add = h("form", { class: "addlink", novalidate: true, onsubmit: (e) => { e.preventDefault(); addBoard(addPage); } }, link, addPage);

    fill();
    drawBoards();
    const now = () => ({ want: read(want), auto: read(auto), feeds: read(feeds) });
    const status = h("p", {}), find = h("button", { class: "btn", onclick: guard(findJobs) }), onoff = h("p", { class: "quiet" });
    let dirty = false, wanted = JSON.stringify(now().want);
    const head = () => {
      const f = state.fetching, on = Object.values(read(feeds)), added = f.results.reduce((n, r) => n + r.added, 0), bad = f.results.filter((r) => r.error).length;
      status.textContent = f.running ? (f.total ? `Reading ${f.results.length} of ${count(f.total, "source")}, ${num(added)} new so far` : "Starting to look") : !f.finished_at ? "Dossier hasn't looked for jobs yet."
        : `Last looked ${since(f.finished_at)}.` + (f.results.length ? ` ${added ? count(added, "new job") : "Nothing new"}.` : "") + (bad ? ` ${count(bad, "source")} didn't answer, and Dossier tries again next time.` : "");
      find.textContent = f.running ? "Looking" : "Find new jobs";
      find.disabled = f.running || dirty;
      find.classList.toggle("key", !dirty && !f.running);
      onoff.textContent = `${on.filter(Boolean).length} of ${on.length} on. Turn off the ones that bring you nothing useful.`;
    };
    const part = (name, text, ...kids) => h("section", { class: "part" }, h("h2", {}, name), typeof text === "string" ? h("p", { class: "quiet" }, text) : text, kids);
    const parts = h("div", { class: "panel parts" }, part("What you want", "Every job is scored against this and your profile.", want), part("Job sites", onoff, auto, feeds));
    /* Outside the watched form, so typing a link there doesn't count as an unsaved change. */
    const others = h("div", { class: "panel parts" },
      part("Company career pages", "Dossier keeps its list of companies up to date by itself, learns new ones from your searches, and reads any career page you add here. These pages are read directly, often before a job reaches the big sites. It works with Greenhouse, Lever, Ashby, Workable, Teamtailor, Personio, BambooHR, Breezy, Pinpoint, Rippling, Recruitee and Homerun.", boards, add),
      part("LinkedIn and Indeed", "They have no open feed, so Dossier can't read them for you. You can still keep jobs from there.",
        h("ol", { class: "howto" }, h("li", {}, "Open a job on LinkedIn, Indeed or any other site."), h("li", {}, "Press the Dossier button in your browser, then Save this job."), h("li", {}, "It lands in your shortlist.")),
        h("p", {}, h("a", { class: "link", href: "#/settings" }, "Set up the browser extension"))));
    const watch = saver({
      root: parts, name: "Save", now,
      /* Saving the profile scores every job again, so everything on the page goes together, and the profile only when it changed. */
      save: async () => {
        const v = now(), fresh = await get("/api/settings"), next = JSON.stringify(v.want);
        s = await put("/api/settings", { ...fresh, auto: v.auto.auto, feeds: { ...fresh.feeds, ...v.feeds } });
        if (next !== wanted) { const me = await profile(true); p = await saveProfile({ ...me, preferences: { ...me.preferences, ...v.want } }); toast("Saved. Scores update in the background"); } else toast("Saved");
        wanted = next;
        poll();
      },
      reset: fill, onchange: (d) => { dirty = d; head(); },
    });
    head();
    root.append(h("div", { class: "page formpage" }, h("header", { class: "pagehead" }, h("div", {}, h("h1", {}, "Where to look"), status), h("div", { class: "acts" }, find)), parts, others, watch.bar));
    const off = subscribe(() => { head(); drawResults(); if (state.fetching.running) drawBoards(); });
    return { dirty: watch.dirty, async close(force) { if (!(await watch.close(force))) return false; off(); return true; } };
  },
};
