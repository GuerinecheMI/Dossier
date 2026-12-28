/* Building the page. Text always goes in as text, never as HTML. */
import { ICONS } from "./icons.js";

export const $ = (s, r = document) => r.querySelector(s);
export const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const PROPS = new Set(["value", "checked", "disabled", "hidden", "indeterminate", "selected"]);
const clean = (kids) => kids.flat(Infinity).filter((x) => x != null && x !== false && x !== true && x !== "");

/* h("a", {class, href, onclick, vars: {n: 3}}, "text", child, [more]). `vars` sets CSS variables. */
export function h(tag, props, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "vars") for (const [n, x] of Object.entries(v)) el.style.setProperty("--" + n, x);
    else if (PROPS.has(k)) continue;
    else el.setAttribute(k, v === true ? "" : v);
  }
  el.append(...clean(kids));
  for (const k of PROPS) if (props && props[k] != null) el[k] = props[k]; // after the children, so a select finds its option
  return el;
}
export const swap = (el, ...kids) => { el.replaceChildren(...clean(kids)); return el; };

const NS = "http://www.w3.org/2000/svg";
export function icon(name, size = 20, cls = "") {
  const svg = document.createElementNS(NS, "svg"), path = document.createElementNS(NS, "path");
  for (const [k, v] of [["class", "ic " + cls], ["viewBox", "0 0 20 20"], ["width", size], ["height", size], ["aria-hidden", "true"]]) svg.setAttribute(k, v);
  path.setAttribute("d", ICONS[name] || ICONS.info);
  svg.append(path);
  return svg;
}
export function mark(size = 30) {
  const svg = document.createElementNS(NS, "svg");
  for (const [k, v] of [["viewBox", "0 0 32 32"], ["width", size], ["height", size], ["aria-hidden", "true"]]) svg.setAttribute(k, v);
  for (const [cls, d] of [["mk-body", "M4 7.500C4 6.120 5.120 5 6.500 5H12.300C13.100 5 13.850 5.380 14.320 6.020L16.500 9H18.500C23.750 9 28 13.250 28 18.500S23.750 28 18.500 28H6.500C5.120 28 4 26.880 4 25.500Z"], ["mk-slot", "M10.500 15H18.500A3.500 3.500 0 0 1 18.500 22H10.500Z"]]) {
    const p = document.createElementNS(NS, "path"); p.setAttribute("class", cls); p.setAttribute("d", d); svg.append(p);
  }
  return svg;
}

/* What a browser window remembers. Nothing private goes in here. */
export const memory = {
  get(key, fallback) { try { return JSON.parse(localStorage.getItem("dossier." + key)) ?? fallback; } catch { return fallback; } },
  set(key, value) { try { localStorage.setItem("dossier." + key, JSON.stringify(value)); } catch { /* private window: forgotten on reload */ } },
};
export const later = (fn, ms) => { let t; const run = (...a) => { clearTimeout(t); t = setTimeout(() => { t = 0; fn(...a); }, ms); }; run.now = (...a) => { if (t) { clearTimeout(t); t = 0; return fn(...a); } }; run.drop = () => { clearTimeout(t); t = 0; }; return run; };
export const typing = (e) => e.target.closest?.("input:not([type=checkbox]):not([type=radio]), textarea, select, [contenteditable=true]");
