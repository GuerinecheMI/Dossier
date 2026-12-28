/* Runs Dossier's program (the Python files in app/) inside the extension, on Python for WebAssembly. What a browser does differently,
   such as threads, addresses and files that stay, is in port.py and disk.js. Everything asks it by BroadcastChannel, see link.js. */
import { loadPyodide } from "./python/pyodide.mjs";
import { mount } from "./disk.js";

const channel = new BroadcastChannel("dossier"), seen = new Set();
let resting = false, asked = Date.now(), open = 0;

// ---------- what port.py uses ----------
const MOST = 40_000_000;
async function read(address, options, body) {
  const { method, headers, seconds, redirect, most } = JSON.parse(options);
  const res = await fetch(address, { method, headers, body, redirect, signal: AbortSignal.timeout(seconds * 1000), credentials: "omit", cache: "no-store", referrerPolicy: "no-referrer" });
  if (res.type === "opaqueredirect") return { status: 302, url: address, headers: "{}", body: new Uint8Array() };
  const parts = [], limit = most || MOST;
  let size = 0;
  if (res.body) for await (const part of res.body) { parts.push(part); size += part.length; if (size > limit) break; }
  return { status: res.status, url: res.url || address, headers: JSON.stringify(Object.fromEntries(res.headers)), body: new Uint8Array(await new Blob(parts).arrayBuffer()) };
}
globalThis.dossier = {
  read: async (...args) => { try { return await read(...args); } catch (e) { return { error: `${e.name}: ${e.message}` }; } },
  nap: (ms) => new Promise((r) => setTimeout(r, ms)),
  // A door that one waits at and another opens. False when nobody opened it in time.
  gate() { let open; const passed = new Promise((r) => { open = () => r(true); }); return { open: () => open(), wait: (ms) => (ms < 0 ? passed : Promise.race([passed, new Promise((r) => setTimeout(r, ms, false))])) }; },
  start: (work) => { setTimeout(() => work.callPromising().catch((e) => console.error(e)).finally(() => work.destroy())); },
};

// ---------- starting ----------
async function start() {
  if (!WebAssembly.Suspending) throw new Error("Dossier needs a newer version of this browser. Update it, then try again");
  const here = (path) => new URL(path, import.meta.url);
  const [python, files] = await Promise.all([loadPyodide({ indexURL: here("python/").href }), fetch(here("files.json")).then((r) => r.json())]);
  const { FS } = python;
  await Promise.all(files.map(async (name) => {
    const at = "/program/" + name;
    FS.mkdirTree(at.slice(0, at.lastIndexOf("/")));
    FS.writeFile(at, new Uint8Array(await (await fetch(here(name === "port.py" ? name : "program/" + name))).arrayBuffer()));
  }));
  await mount(FS, "/disk", ["dossier.db", "dossier.db-journal"]);
  python.runPython("import sys; sys.path.insert(0, '/program')");
  const port = python.pyimport("port");
  await port.start.callPromising();
  return port;
}
const ready = start();
ready.catch((e) => { console.error(e); postMessage({ failed: true }); });

// ---------- answering ----------
channel.onmessage = async ({ data }) => {
  if (!data?.ask || resting) return;
  channel.postMessage({ got: data.ask });
  if (seen.has(data.ask)) return; // asked again because the first answer to "is anyone there" was slow
  seen.add(data.ask);
  if (seen.size > 5000) seen.delete(seen.values().next().value);
  if (data.path !== "/api/ext/apply/next") asked = Date.now(); // looking for work by itself doesn't keep Dossier awake
  open++;
  try {
    const port = await ready, body = new Uint8Array(data.body || 0);
    const out = await port.answer.callPromising(data.method, data.path, JSON.stringify(data.headers || {}), body, !!data.practice);
    const [status, headers, raw] = [out.get(0), JSON.parse(out.get(1)), out.get(2)];
    out.destroy();
    channel.postMessage({ reply: data.ask, status, headers, body: raw });
  } catch (e) {
    channel.postMessage({ reply: data.ask, failed: e?.message?.split("\n").filter(Boolean).at(-1) || "Dossier couldn't start" });
  } finally { open--; }
};

// ---------- resting ----------
// With nothing to do it says so, and link.js closes this page, which gives the memory back. It says when it has to be woken.
const IDLE = 3 * 60000, LONGEST = 20 * 60000;
setInterval(async () => {
  const port = await ready.catch(() => null), quiet = Date.now() - asked;
  if (!port || resting || open || quiet < IDLE) return;
  const { busy, fetching, due, on } = JSON.parse(port.plans());
  if (fetching || (busy && quiet < LONGEST)) return;
  resting = true;
  postMessage({ rest: { due, on } });
  setTimeout(() => { resting = false; asked = Date.now(); }, 10000); // still here, so something else keeps the page open
}, 15000);
