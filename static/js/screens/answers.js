/* Questions that application forms ask, and what you answer. Answer once, and the forms fill themselves in. */
import { $, h, icon, later, swap } from "../lib/dom.js";
import { api, get, post } from "../lib/api.js";
import { count } from "../lib/format.js";
import { refresh } from "../lib/store.js";
import { ask, field, guard, toast } from "../lib/ui.js";
import { picks } from "./profile.js";

/* A deleted answer goes for good once its message is gone. Until then Undo only has to show it again, choices included. */
const leaving = new Set();
addEventListener("pagehide", () => { for (const id of leaving) fetch("/api/answers/" + id, { method: "DELETE", keepalive: true, headers: { "X-Dossier": "1", "Content-Type": "application/json" } }).catch(() => {}); });

export default {
  title: "Saved answers",
  async open(root) {
    let { answers } = await get("/api/answers"), q = "", editing = null;
    const drafts = new Map(); // typed and not saved yet, by question
    const waiting = h("section", { class: "asked", "aria-label": "Waiting for you" }), known = h("section", { "aria-label": "Answered" });
    const here = () => answers.filter((a) => !leaving.has(a.id));

    const save = async (a, text) => {
      ({ answers } = await post("/api/answers", { question: a.question, answer: text }));
      drafts.delete(a.question);
      if (editing === a.id) editing = null;
      toast(text.trim() ? "Answer saved" : "Answer cleared. The question is waiting again");
      refresh().catch(() => {});
    };
    const remove = (a) => {
      const t = setTimeout(() => { close(); leaving.delete(a.id); answers = answers.filter((x) => x.id !== a.id); api("DELETE", "/api/answers/" + a.id).then(refresh).catch(() => {}); }, 9000);
      leaving.add(a.id);
      drafts.delete(a.question);
      const close = toast("Answer deleted", { ms: 8800, action: "Undo", onaction: () => { if (!leaving.delete(a.id)) return; clearTimeout(t); draw(); } });
      draw();
      ($(".known .tool", root) || $(".pagehead .btn:last-child", root)).focus();
    };

    /* One question with a place to answer it. */
    const form = (a, key) => {
      const value = drafts.get(a.question) ?? a.answer, few = a.options.length > 0 && a.options.length <= 8;
      const box = few ? picks({ label: a.question, key: "answer", options: a.options, value })
        : field({ key: "answer", label: a.question, value, wide: true, ...(a.options.length && a.options.length <= 40 ? { options: [{ value: "", label: "Choose an answer" }, ...new Set([...a.options, ...(value ? [value] : [])])] } : { rows: 2 }) });
      const now = () => { const el = $("[data-key]", box); return el.chips ? el.chips() : el.value; };
      const ok = h("button", { class: "btn" + (key ? " key" : ""), disabled: !value }, "Save answer");
      const submit = guard(async () => {
        ok.setAttribute("aria-busy", "true");
        try { await save(a, now()); } finally { ok.removeAttribute("aria-busy"); }
        draw();
        ($(".qa textarea, .qa select, .qa input", root) || $(".pagehead .btn:last-child", root)).focus();
      });
      const el = h("form", { class: "qa", onsubmit: (e) => { e.preventDefault(); submit(); } }, box,
        h("div", { class: "acts" }, ok, a.answer ? h("button", { class: "btn", type: "button", onclick: () => { editing = null; drafts.delete(a.question); draw(); } }, "Cancel") : h("button", { class: "btn plain", type: "button", onclick: () => remove(a) }, "Delete question")));
      const typed = () => { const v = now(); if (v === a.answer) drafts.delete(a.question); else drafts.set(a.question, v); ok.disabled = !v.trim() && !a.answer; };
      el.addEventListener("input", typed);
      el.addEventListener("change", typed);
      el.addEventListener("focusin", () => { for (const b of root.querySelectorAll(".qa .btn.key")) b.classList.remove("key"); ok.classList.add("key"); });
      return el;
    };
    const drawWaiting = () => { const list = here().filter((a) => !a.answer); waiting.hidden = !list.length; swap(waiting, h("h2", {}, list.length === 1 ? "One question is waiting for you" : `${count(list.length, "question")} are waiting for you`), h("div", { class: "panel" }, list.map((a, i) => form(a, i === 0)))); };
    const drawKnown = () => {
      const all = here().filter((a) => a.answer), terms = q.toLowerCase().split(/\s+/).filter(Boolean), list = all.filter((a) => a.id === editing || terms.every((w) => (a.question + " " + a.answer).toLowerCase().includes(w)));
      swap(rows, all.length === 0 ? h("p", { class: "nothing quiet" }, "No answers yet. They collect here as you answer questions, or press Add an answer.") : list.length === 0 ? h("p", { class: "nothing quiet" }, "No answer has those words. Try fewer or shorter ones.")
        : list.map((a) => a.id === editing ? form(a) : h("div", { class: "known" }, h("div", { class: "grow" }, h("h3", { dir: "auto" }, a.question), h("p", { dir: "auto" }, a.answer)),
          h("button", { class: "tool", title: "Edit", "aria-label": `Edit: ${a.question}`, onclick: () => { editing = a.id; drawKnown(); $("textarea, select, input", $(".qa", rows)).focus(); } }, icon("pen", 18)),
          h("button", { class: "tool", title: "Delete", "aria-label": `Delete: ${a.question}`, onclick: () => remove(a) }, icon("bin", 18)))));
      find.hidden = all.length < 6 && !q;
      total.textContent = q ? `${list.length} of ${all.length}` : String(all.length);
    };
    const draw = () => { drawWaiting(); drawKnown(); };

    const search = h("input", { type: "search", placeholder: "Search your answers", "aria-label": "Search your answers", autocomplete: "off", oninput: later(() => { q = search.value.trim(); drawKnown(); }, 120) });
    const find = h("label", { class: "inline" }, icon("search", 18), search), total = h("span", { class: "quiet" }), rows = h("div", { class: "panel" });
    swap(known, h("div", { class: "listhead" }, h("h2", {}, "Answered ", total), find), rows);
    const add = guard(async () => {
      const v = await ask({ title: "Add an answer", ok: "Save answer", fields: [{ key: "question", label: "Question", required: true, wide: true, hint: "The way a form would ask it" }, { key: "answer", label: "Answer", rows: 4 }] });
      if (v) { await save({ question: v.question.trim() }, v.answer); draw(); }
    });
    root.append(h("div", { class: "page answerspage" }, h("header", { class: "pagehead" }, h("div", {}, h("h1", {}, "Saved answers"), h("p", {}, "Application forms ask the same things again and again. Answer a question once and Dossier fills it in every time a form asks something close to it.")),
      h("div", { class: "acts" }, h("a", { class: "btn plain", href: "#/profile" }, "Back to profile"), h("button", { class: "btn", onclick: add }, icon("plus", 18), "Add an answer"))), waiting, known));
    draw();
    return {
      dirty: () => drafts.size > 0,
      close: async (force) => !drafts.size || (!force && !!(await ask({ title: "Leave without saving?", text: "An answer you typed isn't saved yet.", ok: "Discard changes", cancel: "Keep editing" }))),
    };
  },
};
