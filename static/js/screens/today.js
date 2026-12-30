/* The way in: one sentence, and one key that does the next thing. Everything else has its own page. */
import { $, $$, h, icon, memory, swap } from "../lib/dom.js";
import { get, post } from "../lib/api.js";
import { age, company, count, kind, num, place, title } from "../lib/format.js";
import { go } from "../lib/router.js";
import { poll, profile, refresh, state, subscribe } from "../lib/store.js";
import { choice, dialog, guard, toast, toggle } from "../lib/ui.js";
import { drawPost, marker } from "../lib/post.js";
import { connect, connected, onPlug, ours } from "../parts/connect.js";
import { auto, begin, change, headline, loadAuto, needs, onAuto, short, showForm, toCheck, waitingItems } from "../parts/dock.js";
import { aiNote, aiOffered } from "../parts/ai-setup.js";
import { wholeProfile } from "../parts/whole.js";
import { logo, score } from "../parts/job-bits.js";
import { findJobs } from "../main.js";

const plenty = (n, one, many = one + "s") => (n === 1 ? `One ${one}` : `${num(n)} ${many}`);
const calm = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

export default {
  title: "Today",
  async open(root) {
    let dead = false, unread = false, next = null, today = null, me = {}, reviewing = false, shown = "", best = [], timer = 0;
    const left_out = new Set(), stage = h("section", { class: "stage" }), foot = h("nav", { class: "homefoot", "aria-label": "Your applications so far" });

    /* ---------- the one thing to do now ---------- */
    /* Returns {id, say, lead, key, act, under, side}. `quiet` keys aren't yellow, because nothing has to be done. */
    function scene() {
      const f = state.fetching, waits = waitingItems(), run = runners(), out = next.sent_today, more = next.jobs.length;
      if (!state.has_profile) return { id: "new", say: "Let's make your resume.", lead: "Dossier reads your GitHub, your LinkedIn or an old resume. Then it finds jobs that fit and applies for you.", key: "Start", act: () => go("welcome") };
      if (reviewing && more) return review();
      if (next.on && state.gaps?.needed.length && next.jobs.some((j) => j.status === "ready")) return { id: "gaps", say: "Your profile isn't finished.", lead: "Nothing goes out until it is, because forms are filled in from it.", key: "Finish it", act: guard(async () => { if (await wholeProfile()) await load(); }) };
      const ready = waits.filter(toCheck), check = next.mode === "check" && !state.practice;
      if (ready.length && ready.length === waits.length) return { id: "check", say: `${plenty(ready.length, "form")} ${ready.length === 1 ? "is" : "are"} ready for you.`, lead: "They're filled in and open. Check each one, press submit there, then Next form.",
        key: "Show me the first", act: () => showForm(ready[0]), under: run.some((r) => r.state !== "applied" && !needs(r.item)) && "More are being filled in.", side: "run" };
      if (waits.length) return { id: "needs", say: headline(waits[0]) + (/[?.]$/.test(headline(waits[0])) ? "" : "."), lead: waits[0].state === "questions" ? "Answer once, and Dossier uses it again whenever a form asks the same." : short(waits[0]) + ". It takes a minute.",
        key: waits[0].state === "questions" ? "Answer" : "See what to do", act: () => go("auto/" + waits[0].job_id), under: waits.length > 1 && `${plenty(waits.length - 1, "other")} ${waits.length === 2 ? "needs" : "need"} you too.`, side: run.length ? "run" : "pile" };
      if (next.on && run.some((r) => r.state !== "applied")) {
        if (!connected()) return { id: "plug", say: "Your browser isn't connected.", lead: `${plenty(run.filter((r) => r.state !== "applied").length, "application")} ${run.filter((r) => r.state !== "applied").length === 1 ? "is" : "are"} waiting. Dossier sends them as soon as your browser is open with the extension in it.`, key: "Connect my browser", act: guard(async () => { await connect(); draw(true); }), side: "run" };
        const now = run.find((r) => r.state === "filling" || r.state === "submitting");
        return { id: "run", say: check ? "Filling in the forms." : now ? `Applying to ${company(now)}.` : "Applying.", lead: check ? (ours() ? "The first one comes up when it's ready." : "The first one comes up in your browser when it's ready.") : ours() ? "Dossier works in its own window, and tells you when it needs you." : "Leave your browser open. Dossier tells you when it needs you.", key: "Pause", quiet: true, act: guard(pause), meter: true, side: "run" };
      }
      if (more && !next.on) return { id: "go", say: `${plenty(more, "good match", "good matches")} ${more === 1 ? "is" : "are"} ready to go.`, lead: more === 1 ? "Dossier has a letter and a resume for it. You see both before anything is sent." : "Dossier has a letter and a resume for each. You see them all before anything is sent.",
        key: "Start applying", act: toReview, under: next.total > more ? `${num(next.total - more)} more after these, ${next.daily} a day at most.` : "", side: "pile" };
      if (next.on && next.left === 0) return { id: "done", say: `Done for today. ${plenty(out, "application")} ${out === 1 ? "is" : "are"} out.`, lead: next.total ? "The next ones go out tomorrow." : "Dossier looks for new jobs every 12 hours.", key: "See them", quiet: true, act: () => go("applications"), side: "run" };
      if (more) return { id: "go", say: `${plenty(more, "good match", "good matches")} ${more === 1 ? "is" : "are"} ready to go.`, lead: "You see them all before anything is sent.", key: "Send more", act: toReview, side: "pile" };
      if (f.running) return { id: "look", say: "Finding jobs that fit you.", lead: "This takes a minute or two. The best ones show up here.", hunt: true };
      if (!f.finished_at && !state.counts.inbox) return { id: "find", say: "Your resume is ready.", lead: "Now let Dossier look for jobs that fit it.", key: "Find my jobs", act: guard(findJobs) };
      if (today.strong_total) return { id: "browse", say: `${plenty(today.strong_total, "job")} ${today.strong_total === 1 ? "fits" : "fit"} you well.`, lead: "Dossier can't fill in the forms of these by itself. Choose the ones you like, and it writes the letter and the resume.", key: "Look through them", act: () => go("jobs"), side: "pile" };
      return { id: "calm", say: out ? `${plenty(out, "application")} went out today.` : "No good matches right now.", lead: "Dossier looks again every 12 hours. More job titles or regions bring more jobs.", key: "Change what I look for", act: () => go("search") };
    }
    /* First everything a form will ask, then the offer of an AI, then the list. */
    const toReview = guard(async () => { if (!(await wholeProfile()) || !(await aiOffered())) return; reviewing = true; draw(true); });
    const pause = async () => { await change(import("../lib/api.js").then(({ put }) => put("/api/apply/settings", { on: false }))); await load(); toast("Paused. Nothing more goes out", { action: "Go on", onaction: guard(async () => { await change(import("../lib/api.js").then(({ put }) => put("/api/apply/settings", { on: true }))); await load(); }) }); };

    /* ---------- before anything goes out ---------- */
    const mode = () => memory.get("mode", next.mode);
    function review() {
      const chosen = next.jobs.filter((j) => !left_out.has(j.id)), n = chosen.length, daily = h("div", { class: "everyday" }, toggle({ label: "Keep going every day", hint: `Up to ${next.daily} a day, chosen the same way, without asking again`, checked: memory.get("everyday", next.every_day), onchange: (on) => memory.set("everyday", on) }));
      const check = mode() === "check" && !state.practice;
      const ai = aiNote(check ? "No AI is set up, so questions like “Why us?” are left blank for you to write." : "No AI is set up, so an application with a question like “Why us?” stops and waits for you.", () => draw(true));
      const how = !state.practice && h("div", { class: "everyday" }, choice("How to apply", [{ value: "check", label: "I check and submit" }, { value: "send", label: "Send in the background" }], mode(), (v) => { memory.set("mode", v); draw(); }),
        h("p", { class: "quiet" }, check ? "Each form opens in a tab, filled in. You look it over, press submit and go to the next." : "Dossier fills in and submits each form by itself. It asks you only when it has to."));
      return { id: "review", say: check ? (n ? `Dossier fills in ${n === 1 ? "this one" : `these ${num(n)}`}.` : "None chosen.") : n ? `${n === 1 ? "This one goes" : `These ${num(n)} go`} out.` : "None chosen.", lead: "Take out any you don't want. Press one to read what Dossier sends.",
        key: connected() ? (check ? (n === 1 ? "Open the form" : `Open ${num(n)} forms`) : n === 1 ? "Send it" : `Send ${num(n)} applications`) : "Connect my browser", off: !n, act: guard(connected() ? () => send(chosen) : async () => { await connect(); draw(true); }),
        back: () => { reviewing = false; draw(true); }, extra: [state.practice && h("p", { class: "quiet" }, "This is the practice copy, so nothing is really sent."), how, ai, !check && aiSays(), !check && daily], side: "list" };
    }
    /* Answers written by the person's own AI key can go out unread, so it's said before they do. */
    const aiSays = () => ["openai", "anthropic"].includes(state.writes) && unread && h("p", { class: "quiet" }, "When a form asks an open question, your AI writes the answer and it goes out with the rest.");
    async function send(chosen) {
      const drop = next.jobs.filter((j) => left_out.has(j.id) && j.status === "ready").map((j) => j.id);
      const check = mode() === "check" && !state.practice;
      await post("/api/start", { ids: chosen.map((j) => j.id), drop, mode: mode(), every_day: !check && memory.get("everyday", next.every_day) });
      if (check || ours()) begin();
      reviewing = false; left_out.clear();
      await Promise.all([load(), poll()]);
    }

    /* ---------- what is lying next to it ---------- */
    function side(what) {
      if (what === "pile") return h("div", { class: `pile n${Math.min(3, best.length)}` }, best);
      if (what === "list") return h("ul", { class: "golist" }, next.jobs.map((j) => {
        const on = !left_out.has(j.id), flip = () => { if (!left_out.delete(j.id)) left_out.add(j.id); draw(); $(`[data-flip="${j.id}"]`, stage)?.focus({ preventScroll: true }); };
        return h("li", { class: on ? null : "out" }, h("button", { class: "goread", onclick: () => preview(j), "aria-label": `Read the application to ${company(j)}` }, logo(j, 42), h("span", { class: "what" }, h("span", { class: "t cut", dir: "auto" }, title(j)), h("span", { class: "s cut", dir: "auto" }, [j.company, place(j.location, me.country), kind(j.job_type)].filter(Boolean).join(", "))), score(j.score)),
          h("button", { class: "tool", "data-flip": j.id, "aria-pressed": String(!on), "aria-label": on ? `Take out ${title(j)}` : `Put back ${title(j)}`, title: on ? "Take it out" : "Put it back", onclick: flip }, icon(on ? "close" : "undo")));
      }));
      if (what === "run") return h("ul", { class: "golist running" }, runners().map((r) => h("li", { class: r.state }, h("a", { class: "goread", href: needs(r.item) ? "#/auto/" + r.id : `#/job/${r.id}` }, logo(r, 42), h("span", { class: "what" }, h("span", { class: "t cut", dir: "auto" }, title(r)), h("span", { class: "s cut", dir: "auto" }, company(r))), stamp(r)))));
      return null;
    }
    const stamp = (r) => h("span", { class: "stamp" }, r.state === "applied" ? [icon("check", 18), "Sent"] : r.state === "filling" ? [h("i", { class: "pulse" }), "Filling in the form"] : r.state === "submitting" ? [h("i", { class: "pulse" }), "Sending"] : needs(r.item) ? short(r.item) : "Next in line");
    /* Today's run, in the order it goes out. */
    function runners() {
      const items = new Map((auto.data?.items || []).map((i) => [i.job_id, i])), day = new Date().toDateString();
      return auto.jobs.filter((j) => { const i = items.get(j.id); return j.status === "ready" ? !i || i.state !== "applied" : i && (needs(i) || (i.state === "applied" && new Date(i.submitted_at || j.applied_at).toDateString() === day)); })
        .map((j) => ({ ...j, item: items.get(j.id), state: items.get(j.id)?.state || "queued" })).sort((a, b) => (a.approved_at || "").localeCompare(b.approved_at || "") || a.id - b.id).slice(0, 14);
    }
    /* The letter and the resume of one application, before it goes. */
    function preview(j) {
      const body = h("div", { class: "paperview scroll" }), show = (v) => swap(body, v === "letter"
        ? h("div", { class: "a4" }, h("div", { class: "me" }, h("b", {}, me.full_name), h("span", {}, [me.email, me.phone, [me.city, me.country].filter(Boolean).join(", ")].filter(Boolean).join(" | "))), h("div", { class: "lettertext", dir: "auto" }, j.letter))
        : h("iframe", { src: `/print/${j.id}/cv`, title: `Resume for ${company(j)}` }));
      const d = dialog(`${title(j)}, ${company(j)}`, h("div", { class: "previewbox" }, h("div", { class: "between" }, choice("What to read", [{ value: "letter", label: "Letter" }, { value: "resume", label: "Resume" }], "letter", show), h("div", { class: "acts" }, h("a", { class: "btn small", href: j.url, target: "_blank", rel: "noopener noreferrer" }, "Job page", icon("out", 16)), h("button", { class: "btn small", onclick: () => { d.close(); go(`job/${j.id}/letter`); } }, icon("pen", 16), "Edit"))), body), { cls: "wide" });
      show("letter");
    }

    /* ---------- drawing ---------- */
    function draw(moved) {
      if (dead || !next) return;
      const s = scene(), sent = next.sent_today, sig = JSON.stringify([s.id, s.say, s.lead, s.key, s.under, s.off, state.ai, s.id === "review" && mode(), sent, next.jobs.map((j) => j.id), [...left_out], s.side === "run" && runners().map((r) => [r.id, r.state]), s.hunt && [state.fetching.results.length, state.counts.inbox], state.counts, today?.quiet?.length]);
      if (sig === shown) return;
      const had = stage.contains(document.activeElement) && document.activeElement.matches(".launch");
      shown = sig;
      const paint = () => {
        stage.dataset.scene = s.id;
        swap(stage, h("div", { class: "say" }, h("h1", {}, s.say), s.lead && h("p", { class: "lead" }, s.lead), s.hunt && hunt(), s.meter && meter(),
          s.key && h("div", { class: "launchrow" }, h("button", { class: "launch" + (s.quiet ? " quietkey" : ""), disabled: !!s.off, onclick: s.act }, s.key), s.back && h("button", { class: "btn plain", onclick: s.back }, "Not now")), s.under && h("p", { class: "quiet under-key" }, s.under), s.extra, ["go", "browse", "calm"].includes(s.id) && !s.extra && aiNote("No AI is set up. With one, Dossier can answer open questions and fit each letter to the job.")),
        s.side && h("div", { class: "side-" + s.side }, side(s.side)));
        drawFoot();
        if (had || (moved && s.id === "review")) $(".launch", stage)?.focus({ preventScroll: true });
      };
      if (moved && document.startViewTransition && !calm()) { const t = document.startViewTransition(paint); for (const p of [t.ready, t.finished]) p.catch(() => {}); } else paint();
    }
    const meter = () => { const n = next.sent_today, all = Math.max(n + runners().filter((r) => r.state !== "applied").length, 1), top = Math.min(all, 30); return h("div", { class: "tally" }, h("p", {}, h("b", {}, num(n)), ` of ${num(all)} sent`), h("div", { class: "segments", "aria-hidden": "true" }, Array.from({ length: top }, (_, i) => h("i", { class: i < Math.round((n * top) / all) ? "on" : null })))); };
    const hunt = () => { const f = state.fetching, read = f.results.reduce((s, r) => s + r.found, 0); return h("div", { class: "tally" }, h("p", {}, h("b", {}, num(read)), " jobs read"), h("div", { class: "track", vars: { done: f.total ? Math.max(3, (100 * f.results.length) / f.total) : 3 } }, h("i"))); };
    function drawFoot() {
      const c = state.counts, item = (n, what, to) => n > 0 && h("a", { href: "#/" + to }, h("b", {}, num(n)), h("span", {}, what)), mine = Math.max(0, (c.ready || 0) - runners().filter((r) => r.status === "ready").length);
      swap(foot, item(c.offer, c.offer === 1 ? "offer" : "offers", "applications"), item(c.interview, c.interview === 1 ? "interview" : "interviews", "applications"), item(c.applied, "sent, no answer yet", "applications"), item(today.quiet.length, today.quiet.length === 1 ? "company went quiet" : "companies went quiet", "applications"),
        item(mine, "to send yourself", "applications"), item(c.shortlist, "on your shortlist", "applications"), item(c.inbox, "jobs to look through", "jobs"));
      foot.hidden = !foot.childNodes.length;
    }
    /* The pages of the applications that go out next, or the best posts when none can. */
    async function lay() {
      const jobs = next.jobs.slice(0, 3);
      if (jobs.length) best = jobs.map((j) => h("button", { class: "leaf", onclick: () => preview(j), "aria-label": `Letter to ${company(j)} for ${title(j)}` }, h("b", {}, me.full_name), h("small", {}, [me.email, [me.city, me.country].filter(Boolean).join(", ")].filter(Boolean).join(" | ")), h("span", { class: "for" }, logo(j, 26), h("span", { dir: "auto" }, title(j))), h("span", { class: "p", dir: "auto" }, j.letter)));
      else {
        const p = me.preferences || {}, full = await Promise.all(today.strong.slice(0, 3).map((j) => get("/api/jobs/" + j.id).catch(() => null)));
        best = full.filter((j) => j?.description).map((j) => h("a", { class: "leaf post", href: "#/jobs/inbox/" + j.id, "aria-label": `${title(j)} at ${company(j)}` }, h("span", { class: "for" }, logo(j, 26), h("span", { dir: "auto" }, title(j))), h("div", { "aria-hidden": "true" }, drawPost(j.description.slice(0, 1800), marker({ skill: me.skills, title: [...(p.titles || []), ...(p.keywords || [])] })))));
      }
    }
    let turn = 0;
    async function load() {
      const mine = ++turn;
      const [n, t, p] = await Promise.all([get("/api/next"), get("/api/today"), profile(), loadAuto()]);
      if (dead || mine !== turn) return;
      unread = !!state.writes && (await get("/api/settings")).ai.review === false;
      next = n; today = t; me = p;
      await lay();
      if (!dead && mine === turn) draw();
    }
    /* While applications go out, what's on screen follows along. */
    const follow = () => { clearTimeout(timer); if (dead) return; const busy = next?.on && !document.hidden; timer = setTimeout(async () => { try { if (busy) await load(); } catch { /* the notice is up */ } follow(); }, state.practice ? 700 : 3000); };

    root.append(h("div", { class: "home" }, stage, foot));
    if (!state.has_profile && !state.counts.inbox) { next = { jobs: [], total: 0, left: 0, daily: 10, sent_today: 0, on: false }; today = { quiet: [], strong: [] }; draw(); }
    const again = guard(load), redraw = () => draw(), stops = [subscribe(redraw), onAuto(redraw), onPlug(redraw)];
    for (const e of ["moved", "searched", "rescored"]) addEventListener("dossier:" + e, again);
    await load();
    follow();
    return { close() { dead = true; clearTimeout(timer); for (const s of stops) s(); for (const e of ["moved", "searched", "rescored"]) removeEventListener("dossier:" + e, again); } };
  },
};
