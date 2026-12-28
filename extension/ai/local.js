/* Runs the downloaded model, in a page nobody sees (chrome.offscreen): the extension's worker may not start workers or use the
   graphics card. background.js opens it and passes the messages on. It closes itself when it has had nothing to do for a while. */
import { Wllama } from "./llama/wllama.js";

const IDLE = 3 * 60000, CONTEXT = 8192, LONGEST = 1400;
const { MODELS, file } = globalThis.DossierModels;
let loaded = null, download = null, busy = 0, last = Date.now(), line = Promise.resolve();

async function load() {
  const { which, ready } = (await globalThis.DossierModels.here()) || {};
  if (!ready) throw new Error("The model isn't downloaded yet");
  if (loaded?.which === which) return loaded.llama;
  const model = await file(which);
  const start = async (gpu) => {
    const llama = new Wllama({ default: new URL("llama/wllama.wasm", import.meta.url).href }, { suppressNativeLog: true });
    try {
      await llama.loadModel([model], { n_ctx: CONTEXT, n_threads: Math.max(1, Math.min(8, Math.floor(navigator.hardwareConcurrency / 2))), ...(gpu ? {} : { n_gpu_layers: 0 }) });
      return llama;
    } catch (e) { await llama.exit().catch(() => {}); throw e; }
  };
  const gpu = !!(await navigator.gpu?.requestAdapter().catch(() => null));
  let llama;
  try { llama = await start(gpu); } catch (e) { if (!gpu) throw e; llama = await start(false); } // a graphics card with too little memory
  loaded = { which, llama };
  return llama;
}

async function ask({ system, prompt, schema }) {
  const llama = await load();
  try {
    const out = await llama.createChatCompletion({
      messages: [{ role: "system", content: system }, { role: "user", content: prompt }], max_tokens: LONGEST, temperature: 0.3, top_p: 0.9,
      response_format: { type: "json_schema", json_schema: { name: "reply", strict: true, schema } }, chat_template_kwargs: { enable_thinking: false },
    });
    return out.choices[0].message.content;
  } catch (e) {
    if (/does not match the expected/.test(e?.message)) return ""; // cut off or garbled. Dossier asks once more, and then says so
    loaded = null; // it may be broken now, so the next task starts it again
    await llama.exit().catch(() => {});
    throw e;
  }
}

function fetchModel(which) {
  if (!MODELS[which]) throw new Error("There is no such model");
  if (download?.worker) return;
  const worker = new Worker(new URL("fetch.js", import.meta.url));
  download = { worker, which, have: 0, error: "" };
  const end = (error = "") => { worker.terminate(); download = error ? { which, error } : null; last = Date.now(); };
  worker.onmessage = ({ data }) => { if (data.error) end(data.error); else if (data.done) end(); else download.have = data.have; };
  worker.onerror = () => end("The download couldn't start");
  worker.postMessage(which);
}

const DO = {
  state: async () => {
    const at = await globalThis.DossierModels.here();
    if (download) return { ...at, which: download.which, size: MODELS[download.which].size, have: download.worker ? Math.max(download.have, at?.have || 0) : at?.have || 0, ready: false, loading: !!download.worker, error: download.error };
    return at;
  },
  download: async ({ which }) => { await line; await loaded?.llama.exit().catch(() => {}); loaded = null; fetchModel(which); return true; },
  stop: async () => { download?.worker?.terminate(); download = null; return true; },
  remove: async () => { download?.worker?.terminate(); download = null; await loaded?.llama.exit().catch(() => {}); loaded = null; await globalThis.DossierModels.remove(); return true; },
  ask: ({ task }) => { const mine = line.then(() => ask(task)); line = mine.catch(() => {}); return mine; }, // one at a time
};

chrome.runtime.onMessage.addListener((message, sender, reply) => {
  if (message?.to !== "local" || sender.id !== chrome.runtime.id || sender.tab || !Object.hasOwn(DO, message.do)) return;
  if (message.do !== "state") { busy++; last = Date.now(); }
  Promise.resolve().then(() => DO[message.do](message)).then((value) => reply({ value }), (e) => reply({ error: e?.message || "The model stopped" }))
    .finally(() => { if (message.do !== "state") { busy--; last = Date.now(); } });
  return true;
});
// In the full extension this page also holds the program, so only the model goes, and engine/host.js closes the page.
const shared = location.pathname.startsWith("/engine/");
setInterval(async () => {
  if (busy || download?.worker || Date.now() - last <= IDLE) return;
  if (!shared) return window.close();
  const old = loaded;
  loaded = null;
  await old?.llama.exit().catch(() => {});
}, 15000);
export const working = () => !!busy || !!download?.worker;
