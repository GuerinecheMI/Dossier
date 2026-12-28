/* Connecting the browser extension. When it's installed, one press does it. Until then this shows the three steps. */
import { h, icon, swap } from "../lib/dom.js";
import { get, post, put } from "../lib/api.js";
import { poll, state, subscribe } from "../lib/store.js";
import { copy, dialog, guard, toast } from "../lib/ui.js";

/* The extension runs a small script on this page, and the two talk by messages that never leave the window. */
export const plug = { here: false, paired: false };
const listeners = new Set();
let answer = null;
const mine = (e) => e.source === window && e.origin === location.origin && e.data && typeof e.data === "object";
addEventListener("message", (e) => {
  if (!mine(e)) return;
  if (e.data.dossier === "extension") Object.assign(plug, { here: true, paired: !!e.data.paired });
  else if (e.data.dossier === "paired") { plug.paired = !!e.data.ok; answer?.(plug.paired); answer = null; }
  else return;
  for (const fn of [...listeners]) fn();
});
const say = (data) => postMessage(data, location.origin);
say({ dossier: "hello" });
export const onPlug = (fn) => { listeners.add(fn); return () => listeners.delete(fn); };
/* The app's own browser, where there is one: {name, running, error, used}. The browser release has none. */
export const own = () => state.apply?.own || null;
export const ours = () => !!own()?.used;
export const openOurs = async () => { if (!ours()) await put("/api/apply/settings", { browser: "own" }); await post("/api/browser/open", {}); await poll(); };
/* A practice copy has no extension and needs none, because nothing in it is ever sent. */
export const connected = () => !!state.practice || !!state.apply?.extension_ok || plug.paired;

export async function pair() {
  const { token } = await get("/api/settings");
  const ok = await new Promise((done) => { answer = done; say({ dossier: "pair", token }); setTimeout(() => done(false), 6000); });
  if (!ok) throw Object.assign(new Error("The extension didn't answer. Reload it on the extensions page, then try again"), { code: 400 });
  poll();
}

/* Everything needed to connect, in a box that redraws itself. done() runs once when the connection is there. */
export function connector(done) {
  const box = h("div", { class: "connector" });
  let settings = null, over = false;
  const draw = () => {
    if (!box.isConnected && box.dataset.seen) { off(); return; }
    if (connected()) { swap(box, h("p", { class: "joined good", role: "status" }, icon("check", 22), "Your browser is connected")); if (!over) { over = true; off(); done?.(); } return; }
    const o = own(), offer = o && h("div", { class: "acts" }, h("button", { class: "btn key", onclick: guard(async () => { await openOurs(); draw(); }) }, `Use Dossier's own ${o.name} window`), h("p", { class: "quiet grow" }, o.error || "Nothing to install. Or connect the browser you use every day:"));
    if (plug.here) return swap(box, h("p", { class: "lead" }, "The extension is installed. One press connects it to Dossier."), h("button", { class: "btn key big", onclick: guard(async () => { await pair(); draw(); }) }, "Connect"));
    const folder = settings?.extension_path || "";
    swap(box, offer, h("ol", { class: "three" },
      h("li", {}, h("div", {}, h("b", {}, "Open the extensions page"), h("p", { class: "quiet" }, "Paste this in the address bar. In Edge it's edge://extensions.")), h("button", { class: "btn", onclick: () => copy("chrome://extensions", "Copied. Paste it in the address bar") }, icon("copy", 18), "chrome://extensions")),
      h("li", {}, h("div", {}, h("b", {}, "Turn on Developer mode"), h("p", { class: "quiet" }, "It's a switch in the corner of that page."))),
      h("li", {}, h("div", {}, h("b", {}, "Press Load unpacked and choose this folder"), folder && h("p", { class: "quiet path" }, folder)), folder && h("button", { class: "btn", onclick: () => copy(folder, "Folder copied") }, icon("copy", 18), "Copy"))),
    h("p", { class: "quiet waitline", role: "status" }, h("i", { class: "pulse", "aria-hidden": "true" }), "Waiting for the extension. It connects from here by itself."),
    settings && h("details", {}, h("summary", {}, "It's installed, but nothing happens"), h("p", {}, "Press the Dossier button in your browser's toolbar and paste this code:"), h("div", { class: "paircode" }, h("code", { "aria-label": "Pairing code" }, settings.token), h("button", { class: "btn small", onclick: () => copy(settings.token, "Code copied") }, icon("copy", 16), "Copy"))));
  };
  const stops = [onPlug(draw), subscribe(() => { if (connected()) draw(); })], ask = setInterval(() => { if (box.isConnected) { box.dataset.seen = "1"; say({ dossier: "hello" }); } else if (box.dataset.seen) off(); }, 2000);
  const off = () => { clearInterval(ask); for (const s of stops) s(); };
  get("/api/settings").then((s) => { settings = s; if (!connected() && !plug.here) draw(); }).catch(() => {});
  draw();
  return box;
}
/* Resolves to true once the browser is connected, or false when the person closed the box. */
export function connect() {
  if (connected()) return Promise.resolve(true);
  return new Promise((ok) => {
    let yes = false;
    const box = connector(() => { yes = true; toast("Your browser is connected"); setTimeout(() => d.close(), 900); });
    const d = dialog("Connect your browser", h("div", { class: "connectbox" }, h("p", { class: "quiet" }, "Dossier fills in application forms through its browser extension. This takes a minute, and only once."), box), { onclose: () => ok(yes) });
  });
}
