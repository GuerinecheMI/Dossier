/* How the extension reaches Dossier's program. There are two ways, and this is the only place that knows them apart:
   - the program runs on this computer, and is asked at SERVER with the pairing code;
   - the full extension carries the program inside (engine/), and asks it by message.
   Only the full extension, made by tools/build_extension.py, has an options page. The app's own browser says "app" in version_name. */
(() => {
  "use strict";
  const SERVER = "http://127.0.0.1:8765", OWN = `chrome-extension://${chrome.runtime.id}`, about = chrome.runtime.getManifest();
  const solo = !!about.options_page && about.version_name !== "app";
  const home = solo ? OWN + "/index.html" : SERVER + "/";
  // Messages from Dossier's own page, and from no other.
  const ours = (sender) => sender.id === chrome.runtime.id && sender.origin === (solo ? OWN : SERVER);

  // ---------- the page nobody sees: the downloaded model, and in the full extension the program ----------
  let opening = null;
  const isOpen = async () => (await chrome.runtime.getContexts({ contextTypes: ["OFFSCREEN_DOCUMENT"] })).length > 0;
  async function open() {
    if (await isOpen()) return;
    opening ||= chrome.offscreen.createDocument({ url: solo ? "engine/host.html" : "ai/local.html", reasons: ["WORKERS"], justification: solo ? "Runs Dossier, and the AI model if you downloaded one, on this computer" : "Runs the AI model you downloaded, on this computer" })
      .catch(async (e) => { if (!(await isOpen())) throw e; }).finally(() => { opening = null; });
    await opening;
  }

  // ---------- one request ----------
  const LIMIT = 280000, waiting = new Map();
  let channel = null;
  function listen() {
    if (channel) return;
    channel = new BroadcastChannel("dossier");
    channel.onmessage = ({ data }) => {
      const mine = waiting.get(data?.got || data?.reply);
      if (!mine) return;
      if (data.got) mine.got = true; else { waiting.delete(data.reply); mine.done(data); }
    };
  }
  // Said again until the program answers that it heard, because it may still be starting, or was just closing.
  async function ask(method, path, { headers = {}, body = null, practice = false } = {}) {
    listen();
    const id = crypto.randomUUID(), mine = { got: false };
    const answer = new Promise((done) => { mine.done = done; });
    waiting.set(id, mine);
    const end = Date.now() + LIMIT, awake = setInterval(() => chrome.runtime.getPlatformInfo(), 20000);
    try {
      for (let tries = 0; !mine.got && waiting.has(id); tries++) {
        if (tries > 100) throw new Error("Dossier couldn't start");
        await open();
        channel.postMessage({ ask: id, method, path, headers, body, practice });
        await Promise.race([answer, new Promise((r) => setTimeout(r, 300))]);
      }
      const got = await Promise.race([answer, new Promise((r) => setTimeout(r, end - Date.now(), { failed: "Dossier took too long" }))]);
      if (got.failed) throw new Error(got.failed);
      return got;
    } finally { clearInterval(awake); waiting.delete(id); }
  }

  // POST with JSON to one of the extension's own routes. A Response, like from fetch.
  async function post(path, body, token) {
    if (!solo) return fetch(SERVER + path, { method: "POST", signal: AbortSignal.timeout(25000), headers: { "X-Dossier-Token": token, "Content-Type": "application/json" }, body: JSON.stringify(body) });
    const got = await ask("POST", path, { body: new TextEncoder().encode(JSON.stringify(body)).buffer });
    return new Response(got.body, { status: got.status, headers: got.headers });
  }

  // Dossier's page in a tab, or null.
  async function tab() {
    if (!solo) return (await chrome.tabs.query({ url: `${SERVER}/*` }))[0]?.id ?? null;
    return (await chrome.runtime.getContexts({ contextTypes: ["TAB"] })).find((c) => c.documentUrl?.startsWith(home) && !c.documentUrl.includes("?practice"))?.tabId ?? null;
  }

  // In the full extension, Dossier's page asks for the same addresses as on a computer. The worker answers them.
  if (solo && globalThis.ServiceWorkerGlobalScope) {
    addEventListener("install", () => skipWaiting());
    addEventListener("activate", (e) => e.waitUntil(clients.claim()));
    addEventListener("fetch", (e) => {
      const url = new URL(e.request.url);
      if (url.origin !== OWN || !/^\/(api|print|resume|logo)\//.test(url.pathname)) return;
      e.respondWith((async () => {
        const from = (e.clientId && (await clients.get(e.clientId))?.url) || e.request.referrer || "";
        try {
          const body = ["GET", "HEAD"].includes(e.request.method) ? null : await e.request.arrayBuffer();
          const got = await ask(e.request.method, url.pathname + url.search, { headers: Object.fromEntries(e.request.headers), body, practice: from.includes("?practice") });
          return new Response(got.body, { status: got.status, headers: { ...got.headers, "Cross-Origin-Embedder-Policy": "require-corp" } });
        } catch (x) { console.error(x); return Response.error(); } // the page shows that Dossier isn't running, and tries again
      })());
    });
  }

  globalThis.DossierLink = { solo, home, ours, open, isOpen, post, tab };
})();
