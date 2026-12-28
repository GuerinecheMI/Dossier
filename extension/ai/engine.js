/* The AIs that run in the browser, and carrying out the tasks Dossier hands out. Shared by the extension's worker and the app's page,
   so it is a plain script that sets one name. What is asked and what is accepted is decided in Dossier: app/writer.py.

   There are two: "chrome", the one built into Chrome, and "model", the one the extension downloads (local.js). The second is reached
   through DossierAI.model, a function (what, more) => reply that the extension's worker and the page each set in their own way. */
(() => {
  "use strict";
  // The same options everywhere: Chrome answers "available" only for what will really be asked.
  const KIND = { expectedInputs: [{ type: "text", languages: ["en"] }], expectedOutputs: [{ type: "text", languages: ["en"] }] };
  const LIMIT = 120000;
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));

  // "available", "downloadable", "downloading", "unavailable" (this computer or browser setting), or "none" (this browser has none).
  async function state() {
    if (!globalThis.LanguageModel?.availability) return "none";
    // Chrome can leave this question open for as long as it can't reach its own servers. No form waits for that.
    let timer;
    const late = new Promise((done) => { timer = setTimeout(done, 5000, "checking"); });
    try { return await Promise.race([LanguageModel.availability(KIND), late]); } catch { return "unavailable"; } finally { clearTimeout(timer); }
  }
  // Which of the two can be asked right now, for example ["model"].
  async function ready() {
    const [chrome, model] = await Promise.all([state(), Promise.resolve(DossierAI.model?.("state")).catch(() => null)]);
    return [chrome === "available" && "chrome", model?.ready && "model"].filter(Boolean);
  }

  // Downloads Chrome's model. Has to be started by a click. told(0 to 1) hears how far it is.
  async function prepare(told = () => {}) {
    const session = await LanguageModel.create({ ...KIND, monitor: (m) => m.addEventListener("downloadprogress", (e) => told(e.loaded)) });
    session.destroy();
  }

  async function ask(task) {
    if (task.with === "model") {
      if (!DossierAI.model) throw new Error("The downloaded model needs Dossier's browser extension");
      return DossierAI.model("ask", { task: { system: task.system, prompt: task.prompt, schema: task.schema } });
    }
    const signal = AbortSignal.timeout(LIMIT);
    const session = await LanguageModel.create({ ...KIND, signal, initialPrompts: [{ role: "system", content: task.system }] });
    try {
      return await session.prompt(task.prompt, { responseConstraint: task.schema, signal });
    } catch (e) {
      throw e.name === "QuotaExceededError" ? new Error("This is too long for the built-in AI") : e.name === "TimeoutError" ? new Error("The built-in AI took too long") : e;
    } finally {
      session.destroy();
    }
  }

  // Does one task to the end. post(path, body) talks to Dossier: "run" for an AI that Dossier asks itself, "text" for a reply from here.
  async function run(task, post) {
    for (const end = Date.now() + 8 * 60000; Date.now() < end;) {
      const got = task.by === "builtin" ? await post("text", { id: task.id, text: await ask(task) }) : await post("run", { id: task.id });
      if ("result" in got) return got.result;
      if (got.task) task = got.task; else await wait(300);
    }
    throw new Error("The AI took too long");
  }

  globalThis.DossierAI = { state, ready, prepare, run, model: null };
})();
