/* Messages, dialogs, menus and form fields. */
import { $, $$, h, icon, swap } from "./dom.js";

/* ---------- messages ---------- */
export function toast(text, { action, onaction, bad, ms = 6000 } = {}) {
  const box = $("#toasts");
  const el = h("div", { class: "toast" + (bad ? " bad" : "") }, h("span", {}, text),
    action && h("button", { class: "act", onclick: () => { gone(); onaction(); } }, action),
    h("button", { class: "x", "aria-label": "Close this message", onclick: () => gone() }, icon("close", 16)));
  const gone = () => { clearTimeout(t); el.classList.add("off"); setTimeout(() => el.remove(), 180); };
  let t = setTimeout(gone, bad ? 9000 : ms);
  el.addEventListener("pointerenter", () => clearTimeout(t));
  el.addEventListener("pointerleave", () => (t = setTimeout(gone, 2500)));
  while (box.children.length > 2) box.firstChild.remove();
  box.append(el);
  return gone;
}
/* Wraps an action: a problem becomes a message, and its button can't be pressed twice. */
export const guard = (fn) => async (e, ...rest) => {
  const b = e?.currentTarget?.tagName === "BUTTON" ? e.currentTarget : null;
  if (b?.getAttribute("aria-busy") === "true") return;
  b?.setAttribute("aria-busy", "true");
  try { return await fn(e, ...rest); } catch (x) { if (x.code !== 0) toast(x.message || "That didn't work", { bad: true }); if (!x.code && x.code !== 0) console.error(x); } finally { b?.removeAttribute("aria-busy"); }
};

/* ---------- dialogs ---------- */
export function dialog(name, body, { cls = "", onclose } = {}) {
  const id = newId();
  const d = h("dialog", { class: "box " + cls, "aria-labelledby": id }, h("header", {}, h("h2", { id }, name), h("button", { class: "tool", type: "button", "aria-label": "Close", onclick: () => d.close() }, icon("close"))), body);
  d.addEventListener("close", () => { d.remove(); onclose?.(d.returnValue); });
  d.addEventListener("pointerdown", (e) => { if (e.target === d) d.dataset.out = "1"; });
  d.addEventListener("click", (e) => { if (e.target === d && d.dataset.out) d.close(); delete d.dataset.out; });
  document.body.append(d);
  d.showModal();
  return d;
}
/* ask({title, text, fields, ok, danger}) resolves to the field values, or null when it's cancelled. */
export function ask({ title, text, fields = [], ok = "OK", danger, cancel = "Cancel" }) {
  return new Promise((done) => {
    let answer = null;
    const boxes = fields.map((f) => field(f));
    const form = h("form", { method: "dialog", onsubmit: () => { answer = read(form); } }, text && h("p", {}, text), boxes,
      h("footer", {}, h("button", { class: "btn", type: "button", onclick: () => d.close() }, cancel), h("button", { class: "btn key" + (danger ? " danger" : ""), autofocus: !fields.length }, ok)));
    const d = dialog(title, form, { cls: "ask", onclose: () => done(answer) });
    boxes[0]?.querySelector("input, textarea")?.focus();
  });
}

/* ---------- menus ---------- */
let open;
export function closeMenu(focus) { if (!open) return; const { el, by, off } = open; open = null; off.abort(); el.remove(); by.setAttribute("aria-expanded", "false"); if (focus) by.focus(); }
/* items: {label, icon, hint, checked, danger, onclick} or "-" for a line, or an element to show as it is. */
export function menu(by, items, { cls = "", align = "start" } = {}) {
  if (open?.by === by) return closeMenu(true);
  closeMenu();
  const plain = !items.some((i) => i instanceof Node);
  const el = h("div", { class: "menu " + cls, role: plain ? "menu" : "dialog", tabindex: "-1" }, items.map((i) => i === "-" ? h("hr") : i instanceof Node ? i : h("button", {
    role: i.checked === undefined ? "menuitem" : "menuitemradio", "aria-checked": i.checked === undefined ? null : String(!!i.checked), class: i.danger ? "bad" : null, onclick: () => { closeMenu(true); i.onclick(); } },
  i.icon ? icon(i.icon, 18) : i.checked === undefined ? null : icon("check", 18, i.checked ? "" : "off"), h("span", {}, i.label), i.hint && h("kbd", {}, i.hint))));
  (by.closest("dialog") || document.body).append(el);
  const r = by.getBoundingClientRect(), w = el.offsetWidth, t = el.offsetHeight;
  el.style.left = Math.max(8, Math.min(innerWidth - w - 8, align === "end" ? r.right - w : r.left)) + "px";
  el.style.top = (r.bottom + t + 14 > innerHeight && r.top > t + 14 ? r.top - t - 6 : r.bottom + 6) + "px";
  const off = new AbortController();
  open = { el, by, off };
  by.setAttribute("aria-expanded", "true");
  const all = () => $$("button, a, input", el).filter((x) => !x.disabled);
  if (plain) all()[0]?.focus(); else el.focus();
  document.addEventListener("pointerdown", (e) => { if (!el.contains(e.target) && !by.contains(e.target)) closeMenu(); }, { signal: off.signal, capture: true });
  addEventListener("resize", () => closeMenu(), { signal: off.signal });
  addEventListener("hashchange", () => closeMenu(), { signal: off.signal });
  el.addEventListener("keydown", (e) => {
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); closeMenu(true); }
    const move = { ArrowDown: 1, ArrowUp: -1 }[e.key];
    if (move && plain) { e.preventDefault(); const a = all(); a[(a.indexOf(document.activeElement) + move + a.length) % a.length].focus(); }
  });
  return el;
}
export const menuButton = (props, label, items, opts) => { const b = h("button", { type: "button", "aria-haspopup": "true", "aria-expanded": "false", ...props, onclick: () => menu(b, typeof items === "function" ? items() : items, opts) }, label); return b; };

/* ---------- fields ---------- */
let uid = 0;
export const newId = () => "x" + ++uid;
/* f: {key, label, hint, value, type, rows, list (shown as chips), lines (one per line), options, required, placeholder, wide} */
export function field(f) {
  const id = newId(), hint = f.hint ? newId() : null;
  const attrs = { id, name: f.key, "data-key": f.key, required: f.required, placeholder: f.placeholder, "aria-describedby": hint, autocomplete: f.autocomplete || "off", dir: "auto" };
  let box;
  if (f.list) box = chips(f.value || [], { ...attrs, suggest: f.suggest });
  else if (f.options) box = h("div", { class: "pick" }, h("select", { ...attrs, dir: null, value: f.value ?? "" }, f.options.map((o) => h("option", { value: o.value ?? o }, o.label ?? o))), icon("down", 18));
  else if (f.rows) { box = h("textarea", { ...attrs, rows: f.rows, "data-lines": f.lines, value: f.lines ? (f.value || []).join("\n") : f.value ?? "" }); grow(box); }
  else box = h("input", { ...attrs, type: f.type || "text", step: f.type === "number" ? f.step || "0.5" : null, min: f.type === "number" ? "0" : null, max: f.max, value: f.value ?? "" });
  return h("div", { class: "field" + (f.wide || f.rows || f.list ? " wide" : "") }, h("label", { for: id }, f.label), box, hint && h("small", { id: hint }, f.hint));
}
export function read(root) {
  const out = {};
  for (const el of $$("[data-key]", root)) out[el.dataset.key] = el.chips ? el.chips() : el.type === "checkbox" ? el.checked : "lines" in el.dataset ? el.value.split("\n").map((x) => x.trim()).filter(Boolean) : el.value;
  return out;
}
/* A text box as tall as its text. */
export function grow(el) {
  const fit = () => { if (!el.isConnected) return; el.style.height = "auto"; el.style.height = el.scrollHeight + 2 + "px"; };
  el.addEventListener("input", fit);
  el.fit = fit;
  new ResizeObserver(() => { if (el.offsetWidth !== el.wasWidth) { el.wasWidth = el.offsetWidth; fit(); } }).observe(el);
  return el;
}
/* A list of short words. Enter or a comma adds one, Backspace takes the last one back. */
export function chips(values, attrs = {}) {
  let list = [...values];
  const input = h("input", { ...attrs, "data-key": null, name: null, type: "text", placeholder: attrs.placeholder || "Add" });
  const box = h("div", { class: "chips", "data-key": attrs["data-key"] });
  const say = () => box.dispatchEvent(new Event("input", { bubbles: true }));
  const put = (text) => { const more = text.split(/[,\n;]/).map((x) => x.trim()).filter((x) => x && !list.some((y) => y.toLowerCase() === x.toLowerCase())); if (more.length) { list.push(...more); draw(); say(); } input.value = ""; };
  const drop = (x) => { list = list.filter((y) => y !== x); draw(); say(); input.focus(); };
  const draw = () => { const had = document.activeElement === input; swap(box, list.map((x) => h("span", { class: "chip" }, h("span", { dir: "auto" }, x), h("button", { type: "button", "aria-label": `Remove ${x}`, onclick: () => drop(x) }, icon("close", 14)))), input); if (had) input.focus(); };
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === ",") { if (input.value.trim() || e.key === ",") { e.preventDefault(); put(input.value); } }
    if (e.key === "Backspace" && !input.value && list.length) { const last = list.at(-1); drop(last); input.value = last; e.preventDefault(); }
  });
  input.addEventListener("input", (e) => { e.stopPropagation(); if (/[,\n;]/.test(input.value)) put(input.value); });
  input.addEventListener("blur", () => input.value.trim() && put(input.value));
  box.addEventListener("click", (e) => e.target === box && input.focus());
  box.chips = () => { if (input.value.trim()) put(input.value); return [...list]; };
  draw();
  return box;
}
export function toggle({ label, hint, checked, onchange, key, disabled }) {
  const id = newId(), note = hint ? newId() : null;
  const input = h("input", { type: "checkbox", role: "switch", id, checked: !!checked, disabled: !!disabled, "data-key": key, "aria-describedby": note, onchange: () => onchange?.(input.checked, input) });
  return h("div", { class: "toggle" }, h("div", {}, h("label", { for: id }, label), note && h("small", { id: note }, hint)), input);
}
/* One choice out of a few, shown side by side. */
export function choice(label, options, value, onpick) {
  const name = newId();
  return h("div", { class: "choice", role: "radiogroup", "aria-label": label }, options.map((o) => h("label", {}, h("input", { type: "radio", name, value: o.value, checked: o.value === value, onchange: () => onpick(o.value) }), h("span", {}, o.icon && icon(o.icon, 18), o.label, o.n != null && h("i", {}, o.n)))));
}

/* ---------- empty and waiting ---------- */
export const empty = (name, text, ...acts) => h("div", { class: "empty" }, h("h2", {}, name), text && h("p", {}, text), acts.length > 0 && h("div", { class: "acts" }, acts));
export const waiting = (rows = 6, cls = "") => h("div", { class: "waiting " + cls, "aria-hidden": "true" }, Array.from({ length: rows }, () => h("i")));
export async function copy(text, done = "Copied") { try { await navigator.clipboard.writeText(text); toast(done); } catch { toast("The browser didn't allow copying. Select the text and press Ctrl+C", { bad: true }); } }
export function save(name, text, type) { const a = h("a", { href: URL.createObjectURL(new Blob([text], { type })), download: name }); a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 4000); }
