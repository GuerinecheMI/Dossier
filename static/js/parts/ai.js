/* The AI in the interface: asking it to write something, and its part of Settings. Who does what is decided in app/ai.py. */
import "/ai/engine.js"; // sets DossierAI, shared with the extension
import "/ai/models.js"; // sets DossierModels, the list of what can be downloaded
import { h, icon, swap } from "../lib/dom.js";
import { api, get, post, put } from "../lib/api.js";
import { go } from "../lib/router.js";
import { refresh, state } from "../lib/store.js";
import { ask, field, guard, toast, toggle } from "../lib/ui.js";
import { wrong } from "../screens/profile.js";
import { aiReady, offerAi } from "./ai-setup.js";
import { onPlug, ours, plug } from "./connect.js";

export const AI = globalThis.DossierAI, { MODELS } = globalThis.DossierModels;
export const size = (n) => (n >= 1e9 ? (n / 1e9).toFixed(1) + " GB" : Math.round(n / 1e6) + " MB");
export const call = (path, body) => post("/api/ai/" + path, body);

/* The downloaded model lives in the extension. This page reaches it through the extension's script on this page (pair.js). */
const asked = new Map();
addEventListener("message", (e) => {
  if (e.source !== window || e.origin !== location.origin || e.data?.dossier !== "modeled") return;
  const { id, value, error } = e.data, done = asked.get(id);
  asked.delete(id);
  done?.(error ? { error } : { value });
});
AI.model = async (what, more = {}) => {
  if (!plug.here) return null;
  const id = crypto.randomUUID();
  const got = await new Promise((done) => {
    asked.set(id, done);
    postMessage({ dossier: "model", id, do: what, ...more }, location.origin);
    setTimeout(() => { if (asked.delete(id)) done({ error: "The extension didn't answer. Reload it on the extensions page, then try again" }); }, what === "ask" ? 8 * 60000 : 15000);
  });
  if (got.error) throw Object.assign(new Error(got.error), { code: 400 });
  return got.value;
};

/* Writes a letter, suggests wording for a resume, or thinks of interview questions. Resolves to what changed, or null when there is no AI yet and the person was told. */
export async function write(kind, id) {
  if (!(await aiReady())) {
    if (state.ai) { if (await ask({ title: "The AI isn't ready yet", text: "The AI you chose isn't ready in this browser. Settings shows what it needs.", ok: "Open Settings" })) go("settings/ai"); return null; }
    if ((await offerAi({ without: "" })) !== true || !(await aiReady())) return null;
  }
  toast("Writing. This can take a minute", { ms: 5000 });
  return AI.run(await call("start", { kind, job_id: id, builtin: await AI.ready() }), call);
}

/* The headline, the summary and the sentence that opens letters, written from the saved profile. Nothing is saved: the person reads them first. */
export const describe = async () => (await AI.run(await call("start", { kind: "about", builtin: await AI.ready() }), call)).about;

/* ---------- settings ---------- */
export const COMPANY = { openai: ["OpenAI", "https://platform.openai.com/api-keys"], anthropic: ["Anthropic", "https://platform.claude.com/settings/keys"] };
const RELAY = "https://github.com/GuerinecheMI/Dossier/blob/main/relay/README.md";
const NEEDS = "It needs 22 GB of free space on the drive that holds your Chrome profile, and a graphics card with more than 4 GB of memory, or 16 GB of RAM and 4 processor cores.";

export function aiSettings(first) {
  let s = first, local = "", mine = null, models = null, dead = false, note = "", timer = 0;
  const box = h("div", { class: "stack-gap" });
  const save = async (change, el) => {
    try { const fresh = await get("/api/settings"); s = await put("/api/settings", { ...fresh, ai: { ...fresh.ai, ...change } }); toast("Saved"); refresh().catch(() => {}); return true; }
    catch (e) { if (!el) throw e; if (e.code !== 0) wrong(el, e.message); return false; }
  };
  const flip = (key, label, hint) => toggle({ key, label, hint, checked: s.ai[key], onchange: guard(async (on, input) => { try { await save({ [key]: on }); } catch (e) { input.checked = s.ai[key]; throw e; } draw(); }) });
  const line = (good, text) => h("p", { class: "seen " + (good ? "good" : "quiet"), role: "status" }, icon(good ? "check" : "info", 18), text);

  const tryIt = (name) => h("button", { class: "btn", onclick: guard(async () => {
    const r = await AI.run(await call("start", { kind: "test", builtin: await AI.ready() }), call);
    toast(r.ok ? `${name} answers. You're set` : `${name} answered, but not as asked. Try another model`, { bad: !r.ok });
  }) }, "Try it");

  /* the AI in the browser */
  const chrome = () => {
    const download = h("button", { class: "btn", "data-key": "download", onclick: guard(async () => {
      try { await AI.prepare((n) => { download.lastChild.textContent = n < 1 ? `Downloading, ${Math.round(n * 100)}%` : "Getting it ready"; }); toast("The built-in AI is ready"); }
      finally { local = await AI.state(); draw(); }
    }) }, icon("download", 18), h("span", {}, "Download it"));
    return ({ available: () => [line(true, "Ready in this browser"), !s.ai.writer && h("div", { class: "acts" }, tryIt("Chrome's AI"))], downloading: () => line(false, "Chrome is downloading it. Come back in a while"),
      downloadable: () => h("div", { class: "acts" }, download, h("p", { class: "quiet grow" }, "Chrome downloads it once, and it can take a while.")),
      unavailable: () => line(false, "This computer or browser can't run it right now. " + NEEDS), none: () => line(false, "This browser doesn't have one. Chrome on a computer does. " + NEEDS) }[local] || (() => line(false, "Checking")))();
  };
  const model = (what, more) => guard(async () => { try { await AI.model(what, more); } finally { await see(); } });
  const downloaded = () => {
    if (!plug.here) return line(false, ours() ? "This one runs in Dossier's own window. Open Dossier there to download it" : "This one runs in Dossier's browser extension. Install it first, then come back here");
    if (mine?.loading) return [h("progress", { class: "getting", max: mine.size, value: mine.have, "aria-label": "Download" }), h("div", { class: "acts" }, h("button", { class: "btn", "data-key": "stop", onclick: model("stop") }, "Pause"),
      h("p", { class: "quiet grow", role: "status" }, `${size(mine.have)} of ${size(mine.size)}. You can leave this page, but keep the browser open.`))];
    if (mine?.ready) return [line(true, `${MODELS[mine.which].name} is on this computer`), h("div", { class: "acts" }, !s.ai.writer && tryIt("The model"),
      h("button", { class: "btn plain", "data-key": "remove", onclick: guard(async () => { if (await ask({ title: "Remove the model?", text: `This frees ${size(mine.size)}. You can download it again later.`, ok: "Remove model" })) await model("remove")(); }) }, "Remove it"))];
    return [mine?.error && line(false, mine.error), Object.entries(MODELS).map(([which, m]) => {
      const part = mine?.which === which && mine.have;
      return h("div", { class: "acts" }, h("button", { class: "btn", "data-key": "get-" + which, onclick: model("download", { which }) }, icon("download", 18), h("span", {}, part ? `Carry on with ${m.name}` : `Download ${m.name}`)),
        h("p", { class: "quiet grow" }, part ? `${size(mine.have)} of ${size(m.size)} is here.` : `${size(m.size)}. ${m.about}`));
    })];
  };
  const browser = () => {
    const pick = field({ key: "builtin", label: "AI in this browser", value: s.ai.builtin, options: [{ value: "", label: "None" }, { value: "chrome", label: "The one built into Chrome" }, { value: "model", label: "A model that Dossier downloads" }],
      hint: "Free and private: it runs on this computer. It sorts out unusual form fields and buttons, and can draft answers. It's small, so you check every text" });
    pick.addEventListener("change", async (e) => { if (await save({ builtin: e.target.value }, pick)) { draw(); see(); } });
    return [pick, s.ai.builtin === "chrome" && chrome(), s.ai.builtin === "model" && downloaded()];
  };

  /* the AI that writes */
  const store = async (who, value) => { s = { ...s, ai_view: await api("PUT", "/api/ai/key", { who, key: value }) }; await refresh().catch(() => {}); draw(); };
  const company = (who) => {
    const [name, address] = COMPANY[who], has = s.ai_view.keys[who];
    const key = field({ key: "key", label: `${name} API key`, type: "password", placeholder: has ? "A key is saved" : "", hint: "Stays on this computer. It's left out of backups and never shown again" });
    const model = field({ key: "model", label: "Model", value: s.ai.models[who], hint: "The name as in the company's own list" });
    model.addEventListener("change", (e) => save({ models: { ...s.ai.models, [who]: e.target.value.trim() } }, model));
    const keep = h("button", { class: "btn", onclick: guard(async () => { const value = key.querySelector("input").value.trim(); if (!value) return wrong(key, "Paste the key first"); try { await store(who, value); toast("Key saved"); } catch (e) { if (e.code === 0) throw e; wrong(key, e.message); } }) }, "Save key");
    return [h("div", { class: "grid" }, key, model),
      h("div", { class: "acts" }, keep, has && tryIt(name), has && h("button", { class: "btn plain", onclick: guard(async () => { await store(who, ""); toast("Key removed"); }) }, "Remove key"), h("a", { class: "link", href: address, target: "_blank", rel: "noopener noreferrer" }, `Get a key from ${name}`)),
      h("p", { class: "quiet" }, `${name} gets the job post, the question and your profile without your name, email, phone or links. It charges your account for each use.`),
      flip("review", "Show me every answer before it's sent", "Off: answers that pass the checks go out with auto-apply. Anything your profile doesn't back up always comes to you")];
  };
  const relay = () => {
    const has = s.ai_view.keys.relay;
    const address = field({ key: "relay", label: "Relay address", value: s.ai.relay, placeholder: "https://dossier-relay.your-name.workers.dev" });
    const code = field({ key: "code", label: "Access code", type: "password", placeholder: has ? "A code is saved" : "", hint: "The ACCESS_CODE you gave the relay. Stays on this computer and out of backups" });
    address.addEventListener("change", (e) => save({ relay: e.target.value.trim() }, address).then((ok) => ok && draw()));
    const keep = h("button", { class: "btn", onclick: guard(async () => { const value = code.querySelector("input").value.trim(); if (!value) return wrong(code, "Paste the code first"); try { await store("relay", value); toast("Code saved"); } catch (e) { if (e.code === 0) throw e; wrong(code, e.message); } }) }, "Save code");
    return [h("div", { class: "grid" }, address, code),
      h("div", { class: "acts" }, keep, has && s.ai.relay && tryIt("Your relay"), has && h("button", { class: "btn plain", onclick: guard(async () => { await store("relay", ""); toast("Code removed"); }) }, "Remove code"), h("a", { class: "link", href: RELAY, target: "_blank", rel: "noopener noreferrer" }, "How to set one up")),
      h("p", { class: "quiet" }, "A small program on your own free Cloudflare account. Cloudflare gets the job post, the question and your profile without your name, email, phone or links. When the day's free allowance is used up, it says so and carries on the next day.")];
  };
  const ollama = () => {
    const model = field({ key: "model", label: "Model", value: s.ai.model, ...(models?.length ? { options: [...(s.ai.model ? [] : [{ value: "", label: "Choose a model" }]), ...new Set([...models, ...(s.ai.model ? [s.ai.model] : [])])] } : { placeholder: "llama3.1:8b" }) });
    const url = field({ key: "url", label: "Address", value: s.ai.url, hint: state.solo ? "Has to be on this computer. Ollama refuses extensions until it's started with OLLAMA_ORIGINS=chrome-extension://*" : "Has to be on this computer" });
    model.addEventListener("change", (e) => save({ model: e.target.value.trim() }, model));
    url.addEventListener("change", async (e) => { if (await save({ url: e.target.value.trim() }, url)) look(); });
    return [h("div", { class: "grid" }, model, url), h("div", { class: "acts" }, h("button", { class: "btn", onclick: guard(look) }, "Check Ollama"), note && h("p", { class: "quiet grow", role: "status" }, note))];
  };
  const look = async () => { try { ({ models } = await get("/api/models")); note = models.length ? "" : "Ollama is running but has no models yet. Install one, for example with: ollama pull llama3.1:8b"; } catch (e) { models = null; note = e.message; } draw(); };

  function draw() {
    if (dead) return;
    const had = box.contains(document.activeElement) ? document.activeElement.dataset.key : null;
    const who = field({ key: "writer", label: "Who writes answers, letters and resumes", value: s.ai.writer, options: [{ value: "", label: s.ai.builtin ? "The AI in this browser" : "Nobody. Dossier works without AI" }, { value: "openai", label: "OpenAI, with my own key" }, { value: "anthropic", label: "Anthropic, with my own key" }, { value: "relay", label: "My own Cloudflare relay. You check every text" }, { value: "ollama", label: "Ollama on this computer. You check every text" }],
      hint: "A larger AI writes better. With none, open questions wait for you" });
    who.addEventListener("change", async (e) => { if (await save({ writer: e.target.value }, who)) { draw(); if (s.ai.writer === "ollama") look(); } });
    const style = field({ key: "style", label: "Your own guidelines", rows: 3, value: s.ai.style, placeholder: "For example: keep it short, mention that I can start in July", hint: "Added to Dossier's writing rules. The AI may only use facts from your profile" });
    const wishes = h("div", { class: "suggest" }, "Often used", ["Keep it short.", "Sound friendly, not formal.", "Mention when I can start.", "Say that I work remotely."].filter((x) => !s.ai.style.includes(x)).map((x) => h("button", { type: "button", onclick: guard(async () => { if (await save({ style: [s.ai.style, x].filter(Boolean).join(" ") }, style)) draw(); }) }, x)));
    if (wishes.childNodes.length > 1) style.append(wishes);
    style.addEventListener("change", (e) => save({ style: e.target.value.trim() }, style));
    swap(box, browser(), who, COMPANY[s.ai.writer] ? company(s.ai.writer) : { relay, ollama }[s.ai.writer]?.(), style);
    if (had) box.querySelector(`[data-key="${had}"]`)?.focus();
  }
  /* Looks at both AIs again, and keeps looking while a download runs. Not redrawn while a box is being typed in. */
  async function see() {
    clearTimeout(timer);
    if (dead) return;
    const was = JSON.stringify([local, mine]);
    [local, mine] = await Promise.all([AI.state(), AI.model("state").catch((e) => ({ error: e.message }))]);
    if (JSON.stringify([local, mine]) !== was && !box.querySelector("input:focus, textarea:focus")) draw();
    if (!dead && mine?.loading) timer = setTimeout(see, 1000);
  }
  draw();
  see();
  const off = onPlug(see);
  if (s.ai.writer === "ollama") look();
  return { el: box, close: () => { dead = true; clearTimeout(timer); off(); } };
}
