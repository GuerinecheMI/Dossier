/* Addresses look like #/jobs/inbox/12. A screen is {title, open(root, args)}; open may return {args(next) -> true if it dealt with it, close() -> false to stay}. */
import { $, h, swap } from "./dom.js";
import { empty, guard, waiting } from "./ui.js";

const screens = {};
let now = null, turn = 0, backTo = "";
export const add = (name, load) => { screens[name] = load; };
export const here = () => now?.name;
const parse = () => { const [name, ...args] = location.hash.replace(/^#\/?/, "").split("/").map(decodeURIComponent); return { name: screens[name] ? name : "today", args }; };
export const go = (path) => { const next = "#/" + path; if (location.hash === next) show(); else location.hash = next; };
export const quietly = (path) => { backTo = "#/" + path; history.replaceState(null, "", backTo); };
export const again = () => show(true);

async function show(force) {
  const mine = ++turn, to = parse();
  if (!force && now?.name === to.name && now.live?.args?.(to.args)) { backTo = location.hash; return mark(); }
  if (now?.live?.close && (await now.live.close(force)) === false) { if (backTo && location.hash !== backTo) history.replaceState(null, "", backTo); return; }
  if (now) now.live = null; // closed now, so a quick way back opens it afresh
  const screen = (await screens[to.name]()).default;
  if (mine !== turn) return;
  backTo = location.hash;
  const root = $("#main");
  const draw = () => {
    if (mine !== turn) return; // the browser may run this late, after another page was asked for
    root.className = screen.cls || "";
    swap(root);
    root.scrollTop = 0;
    now = { name: to.name, live: null };
    mark();
    document.title = `${screen.title} | Dossier`;
    const page = h("div", { class: "screen " + to.name });
    root.append(page);
    const wait = h("div", { class: "loading", role: "status" }, h("span", { class: "sr" }, "Loading"), waiting(5));
    const slow = setTimeout(() => { if (mine === turn && !page.childNodes.length) root.prepend(wait); }, 250);
    const seen = new MutationObserver(() => wait.remove());
    seen.observe(page, { childList: true });
    const open = (async () => {
      try { const live = await screen.open(page, to.args); if (mine === turn) now.live = live; else live?.close?.(true); }
      catch (e) { if (mine !== turn) return; console.error(e); swap(page, empty("This page didn't load", e.message, h("button", { class: "btn key", onclick: guard(() => show(true)) }, "Try again"))); }
      finally { clearTimeout(slow); seen.disconnect(); wait.remove(); }
    })();
    return Promise.race([open, new Promise((ok) => setTimeout(ok, 150))]); // the browser holds the old picture until this ends
  };
  if (!document.startViewTransition || document.hidden || force) return draw();
  const t = document.startViewTransition(draw);
  for (const p of [t.ready, t.finished]) p.catch(() => {}); // a quick second click cuts the first one short
  await t.updateCallbackDone.catch(() => {});
}
const mark = () => dispatchEvent(new CustomEvent("dossier:place", { detail: now?.name }));
export const start = () => { addEventListener("hashchange", () => show()); return show(); };
addEventListener("beforeunload", (e) => { if (now?.live?.dirty?.()) e.preventDefault(); });
