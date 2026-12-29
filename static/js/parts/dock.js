/* What auto-apply is waiting for: the shared data, its words, the question fields, and the panel at the bottom right. */
import { $, h, icon, memory, swap, typing } from "../lib/dom.js";
import { get, post } from "../lib/api.js";
import { company, count, title } from "../lib/format.js";
import { go, here } from "../lib/router.js";
import { refresh, state, subscribe } from "../lib/store.js";
import { grow, guard, newId, toast } from "../lib/ui.js";
import { logo } from "./job-bits.js";

/* ---------- the data, shared with the Auto-apply and Applications screens ---------- */
export const auto = { data: null, jobs: [] };
const listeners = new Set();
let turn = 0;
export const onAuto = (fn) => { listeners.add(fn); return () => listeners.delete(fn); };
const tell = () => { for (const fn of [...listeners]) fn(); };
export async function loadAuto() {
  const mine = ++turn;
  const [data, { jobs }] = await Promise.all([get("/api/apply"), get("/api/applications")]);
  if (mine !== turn) return;
  Object.assign(auto, { data, jobs });
  tell();
}
/* A reply to a change holds the whole state, so an answer that was asked for earlier is ignored. */
export async function change(call) {
  turn++;
  const data = await call;
  turn++;
  auto.data = data;
  tell();
  await refresh().catch(() => {});
}
const PLACE = { sent: "applied", skip: "skipped" };
export async function act(item, what, body, said) {
  await change(post(`/api/apply/${item.job_id}/${what}`, body));
  for (const q of item.questions || []) drafts.delete(draftKey(item, q));
  toast(said);
  if (PLACE[what]) dispatchEvent(new CustomEvent("dossier:moved", { detail: { ids: [item.job_id], status: PLACE[what] } }));
}
const ORDER = { questions: 0, unsure: 1, needs_you: 2 };
export const needs = (item) => !!item && item.state in ORDER;
export const waitingItems = () => (auto.data?.items || []).filter(needs).sort((a, b) => ORDER[a.state] - ORDER[b.state]);
export const itemOf = (id) => auto.data?.items.find((i) => i.job_id === id);
export const jobOf = (item) => ({ id: item.job_id, ...auto.jobs.find((j) => j.id === item.job_id), title: item.title, company: item.company });

/* ---------- the words ---------- */
export const REASONS = {
  check: ["Check and submit", "The form is filled in, in a tab of its own. Look it over and press submit there. Dossier marks the job as sent once the site confirms it."],
  captcha: ["Prove you're a person", "The site wants proof that a person is applying, and Dossier never gets around that check. Solve it in the open tab and press submit there. Dossier marks the job as sent once the site confirms it."],
  login: ["Sign in to apply", "The site asks for an account, and Dossier never signs in for you. Sign in and finish the form in the open tab."],
  code: ["Enter the emailed code", "The site sent a code to your email. Enter it in the open tab to finish."],
  closed: ["The job looks closed", "The page says it no longer takes applications. Open it to check, or skip the job."],
  no_form: ["No form on the page", "Dossier found no application form there. Open the page and apply by hand, or skip the job."],
  no_resume: ["A resume is missing", "The form wants a resume and there was none to attach. Add a PDF on this page, then try again."],
  rejected: ["The form showed errors", "The site didn't take the application, so nothing was sent. Open the form to see what it wants."],
  too_slow: ["The form took too long", "Dossier stopped after 10 minutes, before anything was sent."],
  tab_closed: ["The tab was closed", "The form's tab closed before Dossier was done. Nothing was sent."],
  error: ["The form didn't work", "Dossier couldn't finish this form. Try again, or open the form and send it yourself."],
};
/* Once submit was allowed, the application may have gone out. */
/* Filled in and open in the browser, for the person to submit. */
export const toCheck = (item) => item.state === "needs_you" && item.reason === "check";
export const maybeSent = (item) => item.state === "unsure" || !!item.submitted_at;
export const reason = (item) => REASONS[item.reason] || REASONS.error;
export const short = (item) => (item.state === "questions" ? (item.questions.length > 1 ? `Needs ${item.questions.length} answers` : "Needs your answer") : toCheck(item) ? "Ready for you to check" : maybeSent(item) ? "Check if it was sent" : reason(item)[0]);
export const headline = (item) => {
  const who = item.company || "This job";
  return item.state === "questions" ? `${who} asks ${count(item.questions.length, "question")}` : item.state === "unsure" ? `Did ${item.company || "the company"} get your application?` : `${who}: ${reason(item)[0].toLowerCase()}`;
};
export const saved = () => (auto.data?.settings.on ? "Answers saved. It's queued again" : "Answers saved. It's queued until auto-apply is on");
export const formUrl = (item) => (/^https?:\/\//i.test(item.url || "") ? item.url : null);

/* Asks the extension to start now and to show the first form, because the person just pressed the button. */
export const begin = () => (state.apply?.own?.used ? post("/api/browser/begin").catch((e) => toast(e.message, { bad: true })) : postMessage({ dossier: "begin" }, location.origin));
/* Brings up the tab the extension left open for this application, or opens the form again when that tab is gone. */
export async function showForm(item) {
  if (state.apply?.own?.used) { // its tabs are in the app's own window, which this page may not be in
    const got = await post("/api/browser/show", { job_id: item.job_id }).catch(() => null);
    if (!got?.ok) open(formUrl(item), "_blank", "noopener");
    return;
  }
  const again = setTimeout(() => done(false), 700);
  const hear = (e) => { if (e.source === window && e.origin === location.origin && e.data?.dossier === "shown") done(e.data.ok); };
  const done = (ok) => { clearTimeout(again); removeEventListener("message", hear); if (!ok) open(formUrl(item), "_blank", "noopener"); };
  addEventListener("message", hear);
  postMessage({ dossier: "show", job_id: item.job_id }, location.origin);
}

/* ---------- a list too long for a menu: type to search it. Only what is in the list can be chosen ---------- */
const FEW = 7, MANY = 30, SHOWN = 50;
const flat = (s) => s.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().trim();
function finder(options, several, kept, { id, label, about }) {
  const keys = options.map(flat), listId = newId(), note = h("p", { class: "count quiet", role: "status" });
  let chosen = several ? options.filter((o) => kept?.includes(o)) : options.includes(kept) ? [kept] : [], hits = [], at = -1;
  const list = h("ul", { class: "found scroll", id: listId, role: "listbox", "aria-labelledby": label, "aria-multiselectable": several ? "true" : null, hidden: true });
  const input = h("input", { id, type: "text", role: "combobox", autocomplete: "off", spellcheck: "false", "aria-expanded": "false", "aria-controls": listId, "aria-autocomplete": "list", "aria-describedby": about, "aria-required": "true", dir: "auto", placeholder: `Search ${options.length.toLocaleString("en-GB")} choices` });
  const picked = h("ul", { class: "chosen", hidden: true });
  const el = h("div", { class: "finder" }, picked, input, list, note);
  const rest = () => { input.value = several ? "" : chosen[0] || ""; };
  const shut = () => { list.hidden = true; note.textContent = ""; input.setAttribute("aria-expanded", "false"); input.removeAttribute("aria-activedescendant"); };
  const mark = (n) => { at = n; [...list.children].forEach((x, i) => { x.classList.toggle("at", i === n); if (i === n) { input.setAttribute("aria-activedescendant", x.id); x.scrollIntoView({ block: "nearest" }); } }); if (n < 0) input.removeAttribute("aria-activedescendant"); };
  const say = () => el.dispatchEvent(new Event("change", { bubbles: true }));
  const drawPicked = () => { picked.hidden = !several || !chosen.length; swap(picked, chosen.map((o) => h("li", { class: "chip" }, h("span", { dir: "auto" }, o), h("button", { type: "button", "aria-label": `Remove ${o}`, onclick: () => { chosen = chosen.filter((x) => x !== o); drawPicked(); say(); input.focus(); } }, icon("close", 14))))); };
  const search = () => {
    const want = !several && input.value === chosen[0] ? "" : flat(input.value), start = [], inside = [];
    keys.forEach((k, i) => { if (!want || k.startsWith(want)) start.push(i); else if (k.includes(want)) inside.push(i); });
    const all = [...start, ...inside];
    hits = all.slice(0, SHOWN).map((i) => options[i]);
    swap(list, hits.map((o, i) => h("li", { role: "option", id: `${listId}-${i}`, "aria-selected": String(chosen.includes(o)), dir: "auto" }, h("span", {}, o), chosen.includes(o) && icon("check", 16))));
    list.hidden = !hits.length; list.scrollTop = 0;
    input.setAttribute("aria-expanded", String(!!hits.length));
    note.textContent = !hits.length ? "Nothing in the list matches." : all.length > SHOWN ? `Showing ${SHOWN} of ${all.length.toLocaleString("en-GB")}. Type more to narrow it down.` : "";
    mark(want && hits.length ? 0 : -1);
  };
  const choose = (o) => {
    if (several) { chosen = chosen.includes(o) ? chosen.filter((x) => x !== o) : [...chosen, o]; drawPicked(); } else chosen = [o];
    rest(); shut(); say();
  };
  input.addEventListener("input", () => { if (!several && input.value !== chosen[0]) chosen = []; search(); });
  input.addEventListener("click", () => { if (list.hidden) search(); });
  input.addEventListener("keydown", (e) => {
    const by = { ArrowDown: 1, ArrowUp: -1 }[e.key];
    if (by) { e.preventDefault(); if (list.hidden) search(); if (hits.length) mark(at < 0 ? (by > 0 ? 0 : hits.length - 1) : (at + by + hits.length) % hits.length); }
    else if (e.key === "Enter" && !list.hidden) { e.preventDefault(); if (hits[at]) choose(hits[at]); }
    else if (e.key === "Escape" && !list.hidden) { e.preventDefault(); e.stopPropagation(); rest(); if (!several && !chosen.length) say(); shut(); }
  });
  /* Leaving the field: exactly a choice counts, anything else is cleared. */
  input.addEventListener("blur", () => { const i = input.value.trim() ? keys.indexOf(flat(input.value)) : -1; if (i >= 0 && !chosen.includes(options[i])) choose(options[i]); rest(); shut(); });
  list.addEventListener("pointerdown", (e) => { if (e.pointerType === "mouse" && e.target !== list) e.preventDefault(); });
  list.addEventListener("mousedown", (e) => e.preventDefault()); // the field keeps the keyboard
  list.addEventListener("click", (e) => { const li = e.target.closest("[role=option]"); if (li) choose(hits[[...list.children].indexOf(li)]); });
  rest(); drawPicked();
  return { el, focus: () => input.focus(), read: () => (several ? [...chosen] : chosen[0] || "") };
}

/* ---------- one question ---------- */
/* What was typed stays here, so it survives moving between the panel and the page. */
const drafts = new Map();
const draftKey = (item, q) => item.job_id + "|" + q.question;
export function questionBox(item, q) {
  const key = draftKey(item, q), kept = drafts.get(key) ?? (q.draft || undefined), id = newId(), wrong = newId(), hintId = newId();
  const options = (q.options || []).map(String), several = !!q.multiple || q.type === "checkboxes";
  const error = h("p", { class: "wrong", id: wrong, hidden: true });
  let control, read, focus, hint = "";
  const pick = (type, list) => {
    const name = newId();
    const boxes = list.map((o) => h("input", { type, name, value: o, checked: several ? !!kept?.includes(o) : kept === o }));
    control = h("div", { class: "opts", role: type === "radio" ? "radiogroup" : "group", "aria-labelledby": id, "aria-describedby": `${hintId} ${wrong}` }, boxes.map((b, i) => h("label", { class: "opt" }, b, h("span", { dir: "auto" }, list[i]))));
    read = () => { const on = boxes.filter((b) => b.checked).map((b) => b.value); return several ? on : on[0] || ""; };
    focus = () => (boxes.find((b) => b.checked) || boxes[0]).focus();
  };
  const single = (el, show = el) => {
    for (const [k, v] of [["id", id + "c"], ["aria-describedby", `${hintId} ${wrong}`], ["aria-required", "true"], ["dir", "auto"]]) el.setAttribute(k, v);
    if (kept != null) el.value = kept;
    control = show; read = () => el.value.trim(); focus = () => el.focus();
  };
  const long = options.length > MANY;
  if (long) { const f = finder(options, several, kept, { id: id + "c", label: id, about: `${hintId} ${wrong}` }); control = f.el; read = f.read; focus = f.focus; hint = several ? "Type to search. Choose all that fit." : "Type to search, then choose from the list."; }
  else if (q.consent) { pick("radio", options.length ? options : ["Yes", "No"]); hint = "With No, Dossier won't send this application."; }
  else if (several && options.length) { pick("checkbox", options); hint = "Choose all that fit."; }
  else if (q.type === "checkbox" && !options.length) pick("radio", ["Yes", "No"]);
  else if (options.length && options.length <= FEW) pick("radio", options);
  else if (options.length) { const el = h("select", {}, h("option", { value: "" }, "Choose one"), options.map((o) => h("option", { value: o }, o))); single(el, h("div", { class: "pick" }, el, icon("down", 18))); }
  else if (q.type === "textarea") single(grow(h("textarea", { rows: 3 })));
  else single(h("input", { type: ["email", "tel", "url", "number", "date"].includes(q.type) ? q.type : "text", step: q.type === "number" ? "any" : null, autocomplete: "off" }));
  if (q.draft) hint = q.doubts?.length ? `Written by AI. Your profile doesn't back this up: ${q.doubts.join(", ")}. Change it before you save.` : "Written by AI from your profile. Check that it's true, then save it.";
  const oneBox = control.getAttribute("role") === null; // one field with a label, and not a group of choices
  const el = h("div", { class: "field question" + (q.consent ? " consent" : "") }, h(oneBox ? "label" : "p", { class: "q", id, for: oneBox ? id + "c" : null, dir: "auto" }, q.question), control, h("small", { id: hintId, hidden: !hint }, hint), error);
  const box = oneBox ? (control.matches(".pick, .finder") ? $("input, select", control) : control) : null;
  const say = (text) => { error.textContent = text; error.hidden = !text; el.classList.toggle("invalid", !!text); if (box) { if (text) box.setAttribute("aria-invalid", "true"); else box.removeAttribute("aria-invalid"); } };
  const keep = () => { drafts.set(key, read()); say(""); };
  el.addEventListener("input", keep); el.addEventListener("change", keep);
  return {
    q, el, say, focus,
    /* The answer as the server wants it, or null with the reason shown. */
    answer() {
      const v = read();
      if (box?.validity?.badInput) { say("That doesn't look right. Check it."); return null; }
      if (!v.length) { say(options.length || !oneBox ? "Choose an answer first." : "Write an answer first."); return null; }
      return { question: q.question, answer: several ? v.join("\n") : v };
    },
  };
}
/* Shows a refusal next to the question it is about. True when it found one. */
export const placeError = (boxes, message) => { const b = boxes.find((x) => message.includes(x.q.question.slice(0, 200))); if (b) { b.say(b.q.options?.length ? "Pick one of the choices." : "That answer doesn't fit this question."); b.focus(); } return !!b; };

/* ---------- the panel ---------- */
const keyOf = (i) => [i.job_id, i.state, i.updated_at].join("|");
const NARROW = "(max-width: 760px)";
export function startDock() {
  const root = $("#dock"), live = h("p", { class: "sr", role: "status" }), hold = h("div", { class: "hold" });
  root.append(live, hold);
  let mode = "", current = null, step = 0, opened = false, shown = "", seen = "", box = null;
  const later = new Set(memory.get("dock.later", []));
  let told = memory.get("dock.told", []);

  const put = (what) => { for (const i of waitingItems()) later.add(keyOf(i)); memory.set("dock.later", [...later].slice(-100)); mode = "tab"; shown = ""; what?.(); };
  const hide = () => { if (!hold.childNodes.length) return; const had = hold.contains(document.activeElement); swap(hold); shown = ""; if (had) $("#main").focus(); };
  /* A field someone is typing in, right where the panel would come up. */
  const inTheWay = () => { const el = document.activeElement; if (!el || root.contains(el) || !typing({ target: el })) return false; const r = el.getBoundingClientRect(); return matchMedia(NARROW).matches || (r.right > innerWidth - 440 && r.bottom > innerHeight - 480); };

  function sync() {
    const list = waitingItems().filter((i) => !toCheck(i)); // those are open in the browser already
    if (here() === "auto" || !list.length) { if (!list.length) { mode = ""; current = null; } return hide(); }
    let item = list.find((i) => i.job_id === current);
    if (mode !== "panel" || !item) {
      const fresh = list.find((i) => !later.has(keyOf(i)));
      if (fresh) {
        if (mode !== "panel" && inTheWay()) mode = "tab";
        else { mode = "panel"; current = fresh.job_id; step = 0; opened = false; item = fresh; live.textContent = `${headline(fresh)}. You can answer at the end of the page.`; }
      } else mode = "tab";
    }
    if (mode === "tab") drawTab(list); else drawPanel(item, list);
  }
  const drawTab = (list) => {
    const sig = "tab" + list.length;
    if (sig === shown) return;
    const had = hold.contains(document.activeElement);
    shown = sig;
    const b = h("button", { class: "ftab", "aria-expanded": "false", onclick: () => { mode = "panel"; current = waitingItems()[0]?.job_id; step = 0; opened = true; shown = ""; sync(); hold.querySelector("h2")?.focus(); } }, icon("chat", 18), `${list.length} waiting for you`);
    swap(hold, h("div", { class: "dock small" }, b));
    if (had) b.focus({ preventScroll: true });
  };
  const drawPanel = (item, list) => {
    const sig = JSON.stringify([keyOf(item), item.questions, step, opened, list.length]);
    if (sig === shown) return;
    const enter = !hold.querySelector(".panelbox"), had = hold.contains(document.activeElement);
    shown = sig;
    const asks = item.state === "questions", id = newId(), body = !matchMedia(NARROW).matches || opened;
    step = Math.min(step, Math.max(0, item.questions.length - 1));
    const laterButton = h("button", { type: "button", class: "btn plain", onclick: () => put(sync) }, "Later");
    const wrong = h("p", { class: "wrong", role: "alert", hidden: true });
    const page = h("a", { class: "all", href: "#/auto/" + item.job_id }, list.length > 1 ? `See all ${list.length} on the Auto-apply page` : "Open on the Auto-apply page");
    let form;
    box = null;
    if (asks && body) {
      const last = step === item.questions.length - 1;
      box = questionBox(item, item.questions[step]);
      const turnTo = (n) => { step = n; sync(); };
      const next = h("button", { class: "btn ink" }, last ? (item.questions.length > 1 ? "Save answers" : "Save answer") : "Next");
      form = h("form", { novalidate: true, onsubmit: async (e) => {
        e.preventDefault();
        const mine = box;
        if (!mine.answer()) return mine.focus();
        if (!last) return turnTo(step + 1);
        if (next.getAttribute("aria-busy") === "true") return;
        next.setAttribute("aria-busy", "true"); wrong.hidden = true;
        /* The earlier answers sit in the drafts. */
        const all = item.questions.map((q) => questionBox(item, q)), answers = all.map((b) => b.answer()), gap = answers.indexOf(null);
        if (gap >= 0) return turnTo(gap);
        try { await act(item, "answers", { answers }, saved()); }
        catch (x) {
          next.removeAttribute("aria-busy");
          const at = item.questions.findIndex((q) => x.message.includes(q.question.slice(0, 200)));
          if (at >= 0) { if (at !== step) turnTo(at); placeError([box], x.message); } else if (x.code !== 0) { wrong.textContent = x.message; wrong.hidden = false; }
        }
      } }, h("div", { class: "scroll qbody" }, box.el, wrong), h("footer", {}, laterButton, h("span", { class: "grow" }), step > 0 && h("button", { type: "button", class: "btn", onclick: () => turnTo(step - 1) }, "Back"), next));
    } else {
      form = h("div", {}, body && !asks && h("p", { class: "qbody" }, item.state === "unsure" ? "Submit was pressed, but the site never confirmed it. Check before anything is sent again." : reason(item)[1]),
        h("footer", {}, laterButton, h("span", { class: "grow" }), asks ? h("button", { class: "btn ink", onclick: () => { opened = true; sync(); } }, "Answer now") : h("a", { class: "btn ink", href: "#/auto/" + item.job_id }, "See what to do")));
    }
    swap(hold, h("section", { class: "dock panelbox" + (enter ? " enter" : ""), "aria-labelledby": id, onkeydown: (e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); put(sync); } } },
      h("p", { class: "ftab" }, asks && body && item.questions.length > 1 ? `Question ${step + 1} of ${item.questions.length}` : "Auto-apply"),
      h("div", { class: "dbody" }, h("header", {}, logo(jobOf(item), 40), h("div", {}, h("h2", { id, tabindex: "-1" }, headline(item)), h("p", { class: "quiet cut", dir: "auto" }, title(item)))), form, page)));
    if (had) { if (box) box.focus(); else hold.querySelector("h2").focus(); }
    lift();
  };

  /* Messages come up at the bottom centre. When the window is too narrow for both, the panel moves up. */
  const lift = () => {
    const t = $("#toasts").getBoundingClientRect(), d = hold.querySelector(".panelbox")?.getBoundingClientRect();
    root.style.setProperty("--lift", (d && t.height && t.right + 12 > d.left ? Math.round(t.height) + (matchMedia(NARROW).matches ? 16 : 14) : 0) + "px");
  };
  new ResizeObserver(lift).observe($("#toasts"));
  addEventListener("resize", lift);

  const notify = () => {
    const now = waitingItems().filter((i) => !toCheck(i)), fresh = now.filter((i) => !told.includes(keyOf(i)));
    memory.set("dock.told", (told = now.map(keyOf)));
    if (!("Notification" in window) || Notification.permission !== "granted" || document.hasFocus()) return;
    for (const item of fresh.slice(0, 3)) {
      try { const n = new Notification(headline(item), { body: title(item), tag: "dossier-" + item.job_id, icon: "/icon.svg" }); n.onclick = () => { window.focus(); n.close(); go("auto/" + item.job_id); }; } catch { return; /* some browsers only allow this elsewhere */ }
    }
  };
  /* The shared state is read often. The details only when something in it changed, or on a screen that shows them. */
  const look = () => {
    const a = state.apply, key = a ? [a.on, a.waiting, a.active?.job_id, a.extension_ok].join("|") : "";
    if (!a || (key === seen && here() !== "auto")) return;
    seen = key;
    loadAuto().catch(() => { seen = ""; });
  };
  onAuto(() => { sync(); notify(); });
  subscribe(look);
  addEventListener("dossier:place", sync);
  document.addEventListener("focusout", () => setTimeout(() => { if (mode === "tab") sync(); }, 150));
  look();
  sync();
}
