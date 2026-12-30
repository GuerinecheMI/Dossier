/* Offering an AI where it would help. Nothing is chosen for the person, and everything carries on without one. */
import { $, h, icon, memory, swap } from "../lib/dom.js";
import { api, get, put } from "../lib/api.js";
import { go } from "../lib/router.js";
import { refresh, state } from "../lib/store.js";
import { choice, dialog, field, guard, toast } from "../lib/ui.js";
import { wrong } from "../screens/profile.js";
import { AI, call, COMPANY, MODELS, size } from "./ai.js";
import { ours, plug } from "./connect.js";

/* Whether something can write right now: a company's key, a relay, Ollama, or the picked AI in this browser. */
export async function aiReady() {
  if (state.writes) return true;
  if (!state.ai) return false;
  const [ready, { ai }] = await Promise.all([AI.ready(), get("/api/settings")]);
  return ready.includes(ai.builtin);
}
const choose = async (change) => { const s = await get("/api/settings"); await put("/api/settings", { ...s, ai: { ...s.ai, ...change } }); await refresh(); };

/* The two ways most people need. done() runs once one is set up, or on its way. */
export function aiChoices(done) {
  const box = h("div", { class: "aichoices" });
  let way = "key", who = "anthropic", chrome = "";
  const own = () => {
    const [name, address] = COMPANY[who], key = field({ key: "key", label: `${name} API key`, type: "password", hint: `Stays on this computer. ${name} charges your account for each text, and gets the job post and your profile without your name, email, phone or links` });
    const save = guard(async (e) => {
      e.preventDefault();
      const value = $("input", key).value.trim(), button = $("button.key", box);
      if (!value) return wrong(key, "Paste the key first");
      button.setAttribute("aria-busy", "true");
      try {
        await api("PUT", "/api/ai/key", { who, key: value });
        await choose({ writer: who });
        const r = await AI.run(await call("start", { kind: "test", builtin: [] }), call);
        if (!r.ok) return wrong(key, `${name} answered, but not as asked. Settings has other models to try`);
        toast(`${name} answers. It writes for you from now on`);
        done();
      } catch (x) { if (x.code === 0) throw x; await api("PUT", "/api/ai/key", { who, key: "" }); await choose({ writer: "" }); wrong(key, x.message); } finally { button.removeAttribute("aria-busy"); }
    });
    return h("form", { class: "stack-gap", novalidate: true, onsubmit: save }, choice("Whose AI", Object.entries(COMPANY).map(([value, [label]]) => ({ value, label })), who, (v) => { who = v; draw(); }), key,
      h("div", { class: "acts" }, h("button", { class: "btn key" }, "Save and try it"), h("a", { class: "link", href: address, target: "_blank", rel: "noopener noreferrer" }, `Get a key from ${name}`)));
  };
  const here = () => {
    const m = MODELS.large, can = plug.here;
    if (["available", "downloadable", "downloading"].includes(chrome)) return [h("p", {}, "Your browser has an AI of its own. It's free and nothing leaves this computer. It writes short, simple drafts, so you check every text."),
      h("div", { class: "acts" }, h("button", { class: "btn key", onclick: guard(async (e) => { const b = e.currentTarget; if (chrome !== "available") await AI.prepare((n) => { b.textContent = n < 1 ? `Downloading, ${Math.round(n * 100)}%` : "Getting it ready"; }); await choose({ builtin: "chrome" }); toast("Your browser's AI is ready"); done(); }) }, chrome === "available" ? "Use it" : "Download and use it"))];
    return [h("p", {}, `Dossier downloads ${m.name}, an open model of ${size(m.size)}. It's free and nothing leaves this computer. It writes short, simple drafts, so you check every text. ${m.about}`),
      can ? h("div", { class: "acts" }, h("button", { class: "btn key", onclick: guard(async () => { await AI.model("download", { which: "large" }); await choose({ builtin: "model" }); toast("Downloading the AI. You can carry on meanwhile"); done(); }) }, icon("download", 18), "Download it"))
        : h("p", { class: "quiet" }, ours() ? "It runs in Dossier's own window. Open Dossier there to download it." : "It runs in Dossier's browser extension, which isn't in this browser yet.")];
  };
  const draw = () => swap(box, choice("Which AI", [{ value: "key", label: "With my own key" }, { value: "here", label: "Free, on this computer" }], way, (v) => { way = v; draw(); }), way === "key" ? own() : here());
  AI.state().then((s) => { chrome = s; if (way === "here") draw(); });
  draw();
  return box;
}

/* Resolves to true with an AI, "without" when the person carries on without one, or null when the box was closed. */
export function offerAi({ without = "Carry on without AI" } = {}) {
  return new Promise((result) => {
    let got = null;
    const end = (value) => { got = value; d.close(); };
    const d = dialog("Let an AI do the writing", h("div", { class: "aibox" },
      h("p", {}, "No AI is set up. With one, Dossier answers questions like “Why do you want to work here?” and fits each letter and resume to the job. Without one, open questions wait for you."),
      aiChoices(() => end(true)),
      h("footer", {}, h("button", { class: "btn plain", onclick: () => { end(null); go("settings/ai"); } }, "All choices in Settings"), h("span", { class: "grow" }), without && h("button", { class: "btn", onclick: () => { memory.set("ai.without", true); end("without"); } }, without))), { cls: "ask aidialog", onclose: () => result(got) });
  });
}
/* One line with a way to set an AI up. It stays empty while there is one. */
export function aiNote(text, then) {
  const box = h("div", { class: "ainote", hidden: true });
  aiReady().then((ready) => {
    if (ready) return;
    swap(box, icon("pen", 18), h("p", {}, state.ai ? "The AI you chose isn't ready yet. " : "", text), state.ai ? h("a", { class: "btn small", href: "#/settings/ai" }, "See what it needs") : h("button", { class: "btn small", onclick: guard(async () => { if ((await offerAi({ without: "" })) === true) { box.hidden = true; then?.(); } }) }, "Set up AI"));
    box.hidden = false;
  }).catch(() => {});
  return box;
}
/* Before the first application: offers an AI once. False when the person closed the box to do something else. */
export const aiOffered = async () => memory.get("ai.without") || state.ai || (await aiReady()) || !!(await offerAi());
