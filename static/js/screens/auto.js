/* Auto-apply: the switch, what waits for the person, the queue and the settings. The contract is docs/auto-apply.md. */
import { $, h, icon, later, swap } from "../lib/dom.js";
import { api, get, put } from "../lib/api.js";
import { day, daysAgo, num, since, time, title } from "../lib/format.js";
import { go } from "../lib/router.js";
import { state } from "../lib/store.js";
import { ask, choice, copy, dialog, guard, menuButton, newId, toast, toggle, waiting } from "../lib/ui.js";
import { logo } from "../parts/job-bits.js";
import { aiNote, aiOffered } from "../parts/ai-setup.js";
import { wholeProfile } from "../parts/whole.js";
import { openOurs } from "../parts/connect.js";
import { act, auto, begin, change, formUrl, headline, jobOf, loadAuto, maybeSent, needs, onAuto, placeError, questionBox, reason, saved, showForm, toCheck, waitingItems } from "../parts/dock.js";

const LIMITS = { min_score: [0, 100, 5], daily: [1, 50, 1], wait_days: [0, 90, 1] };
const AGAIN = ["no_resume", "too_slow", "tab_closed", "error"]; // trying again is the likely way out
const plainWhen = (iso) => { const n = daysAgo(iso); return n === 0 ? `today at ${time(iso)}` : n === 1 ? `yesterday at ${time(iso)}` : day(iso); };
const NO_AI = { check: "No AI is set up, so questions like “Why us?” are left blank for you to write.", send: "No AI is set up, so an application with a question like “Why us?” stops and waits for you." };
const problem = (text) => Object.assign(new Error(text), { code: 400 });

export default {
  title: "Auto-apply",
  async open(root, [first]) {
    let all = false, dead = false, want = +first || null, note = null, noAi = null;
    const open = new Map(), sigs = {}, cards = new Map(), closers = [];
    const set = () => auto.data.settings;
    const save = (what, said) => change(put("/api/apply/settings", what)).then(() => said && toast(said));

    /* A part is drawn again only when what it shows has changed, and the keyboard stays where it was. */
    const part = (el, sig, build) => {
      const s = JSON.stringify(sig);
      if (sigs[el.dataset.part] === s) return;
      sigs[el.dataset.part] = s;
      const had = el.contains(document.activeElement) ? document.activeElement.dataset.key || "" : null;
      swap(el, build());
      if (had != null) ((had && $(`[data-key="${had}"]`, el)) || $("h2, h3", el) || el).focus({ preventScroll: true });
    };
    const slot = (name, cls) => h("section", { class: cls, "data-part": name, tabindex: "-1" });
    const parts = { main: slot("main", "panel power"), needs: h("section", { class: "folder needs", "aria-label": "Waiting for you" }), queue: slot("queue", "panel queue"), extension: slot("extension", "side-part"), settings: slot("settings", "side-part"), resume: slot("resume", "side-part"), notes: slot("notes", "side-part"), rules: slot("rules", "side-part") };
    const cols = h("div", { class: "autocols" }, h("div", { class: "left" }, parts.needs, parts.queue), h("div", { class: "panel right" }, parts.extension, parts.settings, parts.resume, parts.notes, parts.rules));
    const page = h("div", { class: "page autopage" }, h("h1", {}, "Auto-apply"), h("div", { class: "panel" }, waiting(4)));
    root.append(page);

    /* ---------- the switch ---------- */
    const reach = (s) => (s.pick ? `the jobs in Ready to send, and jobs it picks itself with a match of ${s.min_score} or more` : "the jobs in Ready to send");
    const sentence = (d) => {
      const s = d.settings;
      if (s.mode === "check") return s.on ? "Dossier fills in the forms of the jobs in Ready to send and opens them in tabs. You check and submit each one." : "Nothing is opened. Turn it on and Dossier fills in the forms of the jobs in Ready to send, for you to check and submit.";
      if (!s.on) return `Nothing is sent. Turn it on and Dossier fills in and submits ${reach(s)}, up to ${s.daily} a day.`;
      if (!d.extension.ok) return "Nothing goes out yet, because the browser extension isn't connected.";
      if (d.sent_today >= s.daily) return `Today's limit of ${s.daily} is reached. It carries on tomorrow.`;
      return `Dossier fills in and submits ${reach(s)}, up to ${s.daily} a day.`;
    };
    const confirm = async (d) => {
      if (d.settings.mode === "check") return true; // nothing goes out without the person's own press
      const { ai: { review } } = await get("/api/settings");
      return new Promise((done) => {
      const s = d.settings;
      let yes = false;
      const row = (a, b) => h("div", {}, h("dt", {}, a), h("dd", {}, b));
      const box = dialog("Turn on auto-apply?", h("form", { method: "dialog", onsubmit: () => { yes = true; } },
        h("p", {}, "This sends real applications in your name. You won't be asked before each one."),
        h("dl", { class: "wide terms" },
          row("Which jobs", s.pick ? `Everything in Ready to send, and jobs Dossier picks itself with a match of ${s.min_score} or more. It writes and approves those letters for you.` : "Only jobs in Ready to send, the ones you approved."),
          row("What they get", "Your contact details, your resume, the letter, and your saved answers."),
          s.others && row("Where", "Greenhouse, Lever, Ashby and Workable, and forms Dossier finds on other sites."),
          row("Open questions", { openai: "OpenAI", anthropic: "Anthropic" }[state.writes] ? (review ? "AI drafts the answers, and you see them first." : "AI writes the answers. The ones that pass the checks go out without you reading them. You can change that in Settings.") : "They wait for you. If the built-in AI is on, it drafts them."),
          row("How many", `${s.daily} a day at most. Turning it off stops everything that isn't sent yet.`),
          !d.extension.ok && row("Still missing", "The browser extension isn't connected, so nothing goes out until it is.")),
        h("footer", {}, h("button", { type: "button", class: "btn", autofocus: true, onclick: () => box.close() }, "Keep it off"), h("button", { class: "btn key" }, "Turn on"))), { cls: "ask", onclose: () => done(yes) });
      });
    };
    const flip = guard(async () => {
      const input = $("[data-key=on]", parts.main), d = auto.data;
      input.checked = d.settings.on; // it shows what is true, and changes once the server has it
      if (d.settings.on) return save({ on: false }, d.items.some((i) => i.state === "submitting") ? "Auto-apply is off. The one being sent right now may still go out" : "Auto-apply is off");
      if (!(await wholeProfile()) || !(await aiOffered())) return;
      if (await confirm(d)) { await save({ on: true }, "Auto-apply is on"); if (d.settings.mode === "check" || d.own?.used) begin(); }
    });
    const drawMain = (d) => {
      const s = d.settings, active = d.items.find((i) => i.state === "filling" || i.state === "submitting");
      part(parts.main, [s, d.sent_today, d.extension.ok, active?.job_id, active?.state], () => {
        const id = newId(), hint = newId();
        return [h("div", { class: "say" }, h("input", { type: "checkbox", role: "switch", class: "bigswitch", "data-key": "on", checked: s.on, "aria-labelledby": id, "aria-describedby": hint, onchange: flip }),
          h("div", {}, h("h2", { id, tabindex: "-1" }, s.on ? "Auto-apply is on" : "Auto-apply is off"), h("p", { id: hint }, sentence(d)))),
        h("div", { class: "tally" }, h("p", {}, h("b", {}, num(d.sent_today)), h("span", {}, `of ${num(s.daily)} sent today`)), h("div", { class: "slips", "aria-hidden": "true" }, Array.from({ length: s.daily }, (_, i) => h("i", { class: i < d.sent_today ? "on" : null })))),
        active && h("div", { class: "now", role: "status" }, logo(jobOf(active), 36), h("p", {}, h("b", {}, active.state === "filling" ? "Filling in the form" : "Sending"), h("span", { class: "quiet" }, [title(active), active.company].filter(Boolean).join(", "))), h("span", { class: "run", "aria-hidden": "true" }))];
      });
    };

    /* ---------- what waits for the person ---------- */
    const skip = (item) => guard(async () => { if (await ask({ title: "Skip this job?", text: `Dossier won't apply to ${title(item)}. You find it under Skipped in Jobs.`, ok: "Skip it", cancel: "Keep it" })) await act(item, "skip", {}, "Skipped"); });
    const formLink = (item, key) => formUrl(item) && h("button", { type: "button", class: "btn" + (key ? " key" : ""), onclick: () => showForm(item) }, "Open the form", icon("out", 17));
    const questions = (item, key) => {
      const boxes = item.questions.map((q) => questionBox(item, q)), wrong = h("p", { class: "wrong", role: "alert", hidden: true });
      const button = h("button", { class: "btn" + (key ? " key" : "") }, item.questions.length > 1 ? "Save answers" : "Save answer");
      return h("form", { class: "answers", novalidate: true, onsubmit: async (e) => {
        e.preventDefault();
        if (button.getAttribute("aria-busy") === "true") return;
        wrong.hidden = true;
        const answers = boxes.map((b) => b.answer()), gap = answers.indexOf(null);
        if (gap >= 0) return boxes[gap].focus();
        button.setAttribute("aria-busy", "true");
        try { await act(item, "answers", { answers }, saved()); }
        catch (x) { if (x.code !== 0 && !placeError(boxes, x.message)) { wrong.textContent = x.message; wrong.hidden = false; } }
        finally { button.removeAttribute("aria-busy"); }
      } }, boxes.map((b) => b.el), h("p", { class: "quiet fine" }, "Dossier keeps these in Saved answers and uses them again when a form asks the same."), wrong, h("div", { class: "acts" }, button, formLink(item), h("button", { type: "button", class: "btn plain", onclick: skip(item) }, "Skip this job")));
    };
    const trouble = (item, key) => {
      const job = jobOf(item), risky = maybeSent(item) && !toCheck(item), ready = !job.status || job.status === "ready", retryFirst = !risky && ready && AGAIN.includes(item.reason);
      const detail = item.detail && (item.state === "unsure" ? !/^No confirmation was seen/.test(item.detail) : ["check", "rejected", "error", "closed"].includes(item.reason));
      const id = newId();
      const retry = h("button", { class: "btn" + (key && retryFirst ? " key" : ""), disabled: risky, onclick: guard(() => act(item, "retry", risky ? { not_sent: true } : {}, set().on ? "Queued again" : "Queued. It goes out when auto-apply is on")) }, "Try again");
      const form = formLink(item, key && !retryFirst);
      return h("div", { class: "answers" },
        h("p", {}, item.state === "unsure" ? "Dossier pressed submit, but the site never confirmed it. It won't try again by itself, because the company could get your application twice." : reason(item)[1]),
        detail && h("p", { class: "detail", dir: "auto" }, item.detail),
        risky && h("p", {}, item.state === "unsure" ? "" : "It may have gone through already. ", "Look for a receipt in your email, or open the form."),
        risky && ready && h("label", { class: "opt solo", for: id }, h("input", { type: "checkbox", id, onchange: (e) => { retry.disabled = !e.target.checked; } }), h("span", {}, "I checked, it wasn't sent")),
        job.status === "shortlist" && h("p", {}, "This job is back in your shortlist. To let Dossier try again, ", h("a", { href: `#/job/${item.job_id}/letter` }, "approve the letter"), " first."),
        h("div", { class: "acts" }, retryFirst ? [retry, form] : [form, ready && !toCheck(item) && retry], h("button", { class: "btn", onclick: guard(() => act(item, "sent", {}, "Marked as applied")) }, "It was sent"), h("button", { class: "btn plain", onclick: skip(item) }, "Skip this job")));
    };
    const card = (item, lead) => {
      const on = open.get(item.job_id) ?? lead, job = jobOf(item), sig = JSON.stringify([item, on, lead, job.logo, job.status]), old = cards.get(item.job_id);
      if (old?.sig === sig) return old.el;
      const id = newId();
      const el = h("li", { class: "need" + (on ? " open" : ""), "data-id": item.job_id },
        h("h3", {}, h("button", { "aria-expanded": String(on), "aria-controls": id, onclick: () => { open.set(item.job_id, !on); drawNeeds(); $(`[data-id="${item.job_id}"] h3 button`, parts.needs)?.focus(); } },
          logo(job, 44), h("span", { class: "what" }, h("span", { dir: "auto" }, headline(item)), h("span", { class: "quiet cut", dir: "auto" }, title(item))), icon("down", 20, on ? "up" : ""))),
        h("div", { id, hidden: !on }, on && (item.state === "questions" ? questions(item, lead) : trouble(item, lead))));
      cards.set(item.job_id, { sig, el });
      return el;
    };
    const drawNeeds = () => {
      const list = waitingItems();
      parts.needs.hidden = !list.length;
      if (!list.length) { if (parts.needs.contains(document.activeElement)) $("h2", parts.main).focus(); return swap(parts.needs); }
      const ul = $("ul.needlist", parts.needs), had = parts.needs.contains(document.activeElement) ? document.activeElement : null;
      const next = list.map((i, n) => card(i, n === 0));
      /* Cards that stay the same are left alone, so half a typed answer and the cursor in it survive. */
      if (!ul) swap(parts.needs, h("h2", { class: "ftab" }, h("span", {}, "Needs you"), h("span", { class: "n" }, list.length)), h("div", { class: "fbody" }, h("ul", { class: "needlist" }, next)));
      else { $(".ftab .n", parts.needs).textContent = list.length; for (const x of [...ul.children]) if (!next.includes(x)) x.remove(); next.forEach((x, n) => { if (ul.children[n] !== x) ul.insertBefore(x, ul.children[n] || null); }); }
      if (had && !had.isConnected) $("h3 button", parts.needs)?.focus({ preventScroll: true });
    };

    /* ---------- the queue ---------- */
    const row = (item, text) => h("li", { class: "qrow", "data-id": item.job_id }, logo(jobOf(item), 38), h("div", { class: "what" }, h("a", { href: "#/job/" + item.job_id, dir: "auto" }, title(item)), h("p", { class: "quiet", dir: "auto" }, [item.company, text].filter(Boolean).join(", "))),
      item.state === "queued" ? menuButton({ class: "tool", "data-key": "m" + item.job_id, "aria-label": `More for ${title(item)}` }, icon("more", 18), () => [{ label: "Read the letter", icon: "letter", onclick: () => go(`job/${item.job_id}/letter`) }, { label: "Skip this job", icon: "close", onclick: skip(item) }], { align: "end" }) : icon("check", 20));
    const drawQueue = (d) => {
      const s = d.settings, line = d.items.filter((i) => i.state === "queued").reverse(), at = (i) => i.submitted_at || i.updated_at || "", sent = d.items.filter((i) => i.state === "applied").sort((a, b) => at(b).localeCompare(at(a)));
      const today = sent.filter((i) => daysAgo(at(i)) === 0), before = sent.filter((i) => !today.includes(i)), some = all ? before : before.slice(0, 5);
      part(parts.queue, [line, sent, s.on, s.pick, d.extension.ok, d.sent_today >= s.daily, all, auto.jobs.length, new Date().getDate()], () => {
        const why = !s.on ? "These wait until auto-apply is on." : !d.extension.ok ? "These wait for the browser extension." : d.sent_today >= s.daily ? "Today's limit is reached. These go out tomorrow." : "These go out one at a time.";
        const group = (name, n, note, rows, ...more) => h("section", {}, h("h2", {}, name, h("span", { class: "n" }, num(n))), note && h("p", { class: "quiet" }, note), rows.length > 0 && h("ul", {}, rows), more);
        return [line.length ? group("Queued", line.length, why, line.map((i) => row(i, ""))) : h("section", {}, h("h2", {}, "Queued"), h("p", { class: "quiet" }, s.pick ? "Nothing in line. Approve a letter, or let Dossier find the next strong match." : "Nothing in line. Approve a letter and the job lines up here."), h("a", { class: "btn small", href: "#/applications" }, "Go to Applications")),
          group("Sent today", today.length, today.length ? "" : "Nothing sent by auto-apply today.", today.map((i) => row(i, `sent at ${time(at(i))}`))),
          before.length > 0 && group("Sent before", before.length, "", some.map((i) => row(i, "sent " + plainWhen(at(i)))), some.length < before.length && h("button", { class: "btn small", "data-key": "all", onclick: () => { all = true; drawQueue(auto.data); } }, `Show all ${before.length}`))];
      });
    };

    /* ---------- the extension ---------- */
    const pair = (key) => {
      const place = h("div", { class: "field code", hidden: true });
      return [h("button", { class: "btn" + (key ? " key" : ""), "data-key": "code", onclick: guard(async () => {
        const { token } = await get("/api/settings");
        try { await navigator.clipboard.writeText(token); toast("Pairing code copied"); }
        catch { const id = newId(), input = h("input", { id, readonly: true, value: token, onfocus: (e) => e.target.select() }); swap(place, h("label", { for: id }, "Pairing code"), input); place.hidden = false; input.focus(); }
      }) }, icon("copy", 17), "Copy the pairing code"), place];
    };
    const address = (text) => h("button", { class: "address", title: "Copy", onclick: () => copy(text, "Address copied") }, text);
    const setup = (key) => [h("ol", { class: "setup" },
      h("li", {}, "Open ", address("chrome://extensions"), " or ", address("edge://extensions"), " and turn on Developer mode."),
      h("li", {}, "Choose Load unpacked, then the folder ", h("b", {}, "extension"), " inside the Dossier folder."),
      h("li", {}, "Copy the pairing code here."),
      h("li", {}, "Open the extension from the toolbar, paste the code and choose Pair with Dossier.")), h("div", { class: "acts" }, pair(key))];
    const drawExtension = (d) => {
      const e = d.extension, key = !waitingItems().length, seen = e.seen_at && !e.ok ? since(e.seen_at) : "";
      part(parts.extension, [e.ok, seen, key, d.own], () => (d.own?.used ? [h("h2", { tabindex: "-1" }, "Dossier's browser"), h("p", { class: "status good" }, icon("check", 18), d.own.running ? `${d.own.name}, open` : `${d.own.name}, opens when there's something to do`),
        h("p", { class: "quiet" }, "Dossier works in a window of its own, apart from the browser you use. If a job site wants an account, sign in there once."), h("button", { class: "btn small", "data-key": "ours", onclick: guard(openOurs) }, "Show the window")]
        : e.ok ? [h("h2", { tabindex: "-1" }, "Browser extension"), h("p", { class: "status good" }, icon("check", 18), "Connected"), h("p", { class: "quiet" }, "Keep the browser open. Forms open in a tab of their own.")]
        : [h("h2", { tabindex: "-1" }, "Browser extension"), h("p", { class: "status" }, icon("plug", 18), "Not connected"), d.own && h("p", { class: "quiet" }, d.own.error), d.own && h("button", { class: "btn small", "data-key": "ours", onclick: guard(async () => { await openOurs(); await loadAuto(); }) }, "Use Dossier's own window"),
          h("p", { class: "quiet" }, seen ? `Last heard from ${seen}. Open the browser it's in and it connects by itself.` : "It fills in the forms in Chrome or Edge. Setting it up takes four steps."),
          seen ? h("details", {}, h("summary", {}, "Set it up again"), setup(false)) : setup(key),
          location.port !== "8765" && h("p", { class: "quiet fine" }, `The extension looks for Dossier on port 8765, and this one runs on ${location.port || "another port"}.`)]));
    };

    /* ---------- the settings ---------- */
    const stepper = (key, label, hint) => {
      const [low, high, step] = LIMITS[key], id = newId(), hintId = newId();
      const input = h("input", { id, inputmode: "numeric", autocomplete: "off", "data-key": key, value: String(set()[key]), "aria-describedby": hintId });
      const small = h("small", { id: hintId }, hint);
      const end = (name, n, pic, k) => h("button", { type: "button", class: "tool", "aria-label": `${name}: ${label}`, "data-key": key + k, onclick: () => nudge(n) }, icon(pic, 18));
      const less = end("Lower", -step, "minus", "less"), more = end("Higher", step, "plus", "more");
      const store = later(guard(async () => { try { await save({ [key]: +input.value }); note?.(); note = toast("Saved", { ms: 2000 }); } catch (e) { fill(); throw e; } }), 500);
      const ends = () => { less.setAttribute("aria-disabled", String(+input.value <= low)); more.setAttribute("aria-disabled", String(+input.value >= high)); };
      const fill = () => { input.value = set()[key]; ends(); };
      const nudge = (n) => { const v = Math.max(low, Math.min(high, (+input.value || 0) + n)); if (v === +input.value) return; input.value = v; ends(); store(); };
      input.addEventListener("change", () => {
        const v = Number(input.value), bad = !/^\d+$/.test(input.value.trim()) || v < low || v > high;
        small.textContent = bad ? `Use a whole number from ${low} to ${high}.` : hint;
        small.classList.toggle("wrong", bad);
        if (bad) return fill();
        input.value = v; ends();
        if (v !== set()[key]) store();
      });
      input.addEventListener("keydown", (e) => { const by = { ArrowUp: step, ArrowDown: -step }[e.key]; if (by) { e.preventDefault(); nudge(by); } if (e.key === "Enter") input.blur(); });
      ends();
      closers.push(() => store.now());
      return h("div", { class: "toggle" }, h("div", {}, h("label", { for: id }, label), small), h("div", { class: "stepper" }, less, input, more));
    };
    const drawSettings = (d) => {
      const s = d.settings;
      part(parts.settings, [s, d.extension.ok, d.extension.others], () => {
        for (const f of closers.splice(0)) f(); // a number changed a moment ago is still saved
        const pick = toggle({ label: "Choose jobs by itself", hint: s.pick ? "Takes strong matches from New and Shortlist, writes the letter and approves it for you." : "Off: only jobs you approved go out.", checked: s.pick, onchange: guard(async (on, input) => {
          input.checked = s.pick;
          if (on && set().on && !(await ask({ title: "Let Dossier choose jobs?", text: `Auto-apply is on, so jobs with a match of ${s.min_score} or more can be sent without you reading the letter first.`, ok: "Let it choose" }))) return;
          await save({ pick: on }, on ? "Dossier now chooses jobs too" : "Only jobs you approve are sent");
        }) });
        $("input", pick).dataset.key = "pick";
        const others = toggle({ key: "others", label: "Other sites too", checked: s.others, onchange: guard(async (on, input) => { input.checked = s.others; await save({ others: on }, on ? "Dossier now looks for forms on other sites" : "Only Greenhouse, Lever, Ashby and Workable forms are filled in"); }),
          hint: !s.others ? "Off: only Greenhouse, Lever, Ashby and Workable forms." : d.extension.others || !d.extension.ok ? "It follows the Apply link and fills in the form it finds. These sites need you more often." : "One step left: press the Dossier button in your browser, then Work on other job sites too." });
        const way = choice("How to apply", [{ value: "check", label: "I check and submit" }, { value: "send", label: "In the background" }], s.mode, guard(async (mode) => {
          if (mode === "send" && s.on && !(await ask({ title: "Send in the background?", text: "Auto-apply is on, so the jobs in Ready to send go out without you seeing the forms.", ok: "Send in the background" }))) return drawSettings({ ...d, settings: { ...s, again: Math.random() } });
          await save({ mode }, mode === "check" ? "You check and submit each form" : "Dossier sends in the background");
        }));
        const spot = choice("When you open a job page", [{ value: "show", label: "Offer" }, { value: "auto", label: "Start by itself" }, { value: "off", label: "Off" }], s.spot, guard((spot) => save({ spot }, "Saved")));
        return [h("h2", { tabindex: "-1" }, "Settings"), way, s.mode === "check" ? h("p", { class: "quiet" }, d.extension.others ? "Works on any site with a form." : "Works on Greenhouse, Lever, Ashby and Workable. For sites other than Greenhouse, Lever, Ashby and Workable, press the Dossier button in your browser, then Work on other job sites too.") : others, s.mode === "send" && pick, s.mode === "send" && s.pick && stepper("min_score", "Lowest match", "Out of 100. Jobs under it are left to you."), s.mode === "send" && s.pick && stepper("wait_days", "Days before the same company again", "For jobs it picks itself. 0 means no wait."), stepper("daily", "Most per day", "It stops for the day after this many."), h("p", {}, h("b", {}, "When you open a job page")), spot, h("p", { class: "quiet" }, { show: "When you open a job in your browser, the extension offers to apply for you there.",
          auto: `On Greenhouse, Lever, Ashby and Workable it also starts by itself after 5 seconds, when the match is ${s.min_score} or more. Other sites always ask first.`, off: "The extension stays quiet on job pages." }[s.spot])];
      });
    };

    /* ---------- the resume ---------- */
    const file = h("input", { type: "file", accept: "application/pdf,.pdf", hidden: true, onchange: guard(async () => {
      const f = file.files[0];
      if (!f) return;
      if (f.size > 5e6) { file.value = ""; throw problem("That file is over 5 MB. Choose a smaller PDF"); }
      const data = await new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(r.result.slice(r.result.indexOf(",") + 1)); r.onerror = () => no(problem("That file couldn't be read")); r.readAsDataURL(f); }).finally(() => { file.value = ""; });
      if (!data.startsWith("JVBER")) throw problem("That isn't a PDF. Save it as PDF and try again");
      await change(put("/api/apply/resume", { name: f.name, data }));
      toast("Resume added");
    }) });
    const drawResume = (d) => part(parts.resume, d.resume, () => {
      const choose = (label) => h("button", { class: "btn", "data-key": "upload", onclick: () => file.click() }, icon("upload", 17), label);
      const remove = guard(async () => { if (!(await ask({ title: "Remove this resume?", text: "Forms that want a resume will wait for you.", ok: "Remove it" }))) return; await change(api("DELETE", "/api/apply/resume")); toast("Resume removed"); });
      return [h("h2", { tabindex: "-1" }, "Resume"),
        d.resume.kind === "tailored" ? h("p", {}, "Each application gets its own resume, made from ", h("a", { href: "#/profile" }, "your profile"), " with the parts that fit the job first.")
          : d.resume.kind === "uploaded" ? [h("p", { class: "status" }, icon("doc", 18), h("span", { class: "cut" }, d.resume.name)), h("p", { class: "quiet" }, "This PDF goes with every application."), h("div", { class: "acts" }, choose("Replace"), h("button", { class: "btn plain", onclick: remove }, "Remove"))]
          : [h("p", {}, "There's no resume to send yet. Forms that want one will wait for you."), h("div", { class: "acts" }, choose("Add a PDF")), h("p", { class: "quiet fine" }, "At most 5 MB.")]];
    });
    const drawNotes = () => {
      const may = "Notification" in window ? Notification.permission : "none";
      parts.notes.hidden = may === "none";
      part(parts.notes, may, () => [h("h2", { tabindex: "-1" }, "Notifications"), may === "granted" && h("p", { class: "status good" }, icon("check", 18), "On in this browser"),
        h("p", { class: "quiet" }, may === "granted" ? "You hear about it when a form needs you and Dossier is in the background." : may === "denied" ? "This browser blocks them. You can allow them in its settings for this site." : "Get a message from the browser when a form needs you."),
        may === "default" && h("button", { class: "btn", "data-key": "notify", onclick: guard(async () => { const r = await Notification.requestPermission(); toast(r === "granted" ? "Notifications are on" : "Notifications stay off"); drawNotes(); }) }, "Turn on notifications")]);
    };
    const RULES = ["Other sites are only opened if you turn that on, and never LinkedIn or Indeed.", "Salary, permits, start dates and private matters are always yours to answer. AI never answers those.", "It never agrees to terms, signs in or gets around a check for you.", "When it can't tell if something was sent, it asks you and doesn't send it twice."];
    const drawRules = () => part(parts.rules, 1, () => [h("h2", {}, "What you can count on"), h("ul", { class: "rules" }, RULES.map((x) => h("li", {}, x)))]);

    const draw = () => {
      const d = auto.data;
      if (dead || !d) return;
      if (!parts.main.isConnected) swap(page, h("h1", {}, "Auto-apply"), parts.main, noAi = aiNote(NO_AI[d.settings.mode], () => {}), cols, file);
      if (want && needs(d.items.find((i) => i.job_id === want))) open.set(want, true);
      const line = noAi && $("p", noAi); if (line && !state.ai) line.textContent = NO_AI[d.settings.mode];
      drawMain(d); drawNeeds(); drawQueue(d); drawExtension(d); drawSettings(d); drawResume(d); drawNotes(); drawRules();
    };
    /* #/auto/12 opens that application and brings it into view. */
    const show = () => { const id = want; want = null; const el = id && $(`[data-id="${id}"]`, page); if (!el) return; el.scrollIntoView({ block: "center" }); $("h3 button, a", el)?.focus({ preventScroll: true }); };
    const off = onAuto(draw), moved = () => loadAuto().catch(() => {});
    const stop = () => { dead = true; off(); removeEventListener("dossier:moved", moved); for (const f of closers.splice(0)) f(); };
    addEventListener("dossier:moved", moved);
    try { await loadAuto(); } catch (e) { stop(); throw e; }
    draw();
    if (want) requestAnimationFrame(show);
    return { args([id]) { want = +id || null; if (want) { draw(); show(); } return true; }, close: stop };
  },
};
