/* The models Dossier can download, and what is on the disk. The file is kept in the extension's own storage, so removing the
   extension removes it. Loaded by the worker (background.js), the page that runs the model (local.js) and the download (fetch.js). */
(() => {
  "use strict";
  // Each address names one exact version of the file, so what is downloaded can't change later. Apache 2.0.
  // The smaller Qwen3.5 0.8B was tried and left out: it said "email" for a phone number, see docs/ai.md.
  const at = (repo, rev, file) => `https://huggingface.co/unsloth/${repo}/resolve/${rev}/${file}`;
  const MODELS = {
    large: { name: "Qwen3.5 2B", about: "Without a good graphics card, one text can take a few minutes.", size: 1280835840, url: at("Qwen3.5-2B-GGUF", "f6d5376be1edb4d416d56da11e5397a961aca8ae", "Qwen3.5-2B-Q4_K_M.gguf") },
  };
  const folder = async () => (await navigator.storage.getDirectory()).getDirectoryHandle("models", { create: true });
  const file = async (which) => { try { return await (await (await folder()).getFileHandle(which + ".gguf")).getFile(); } catch { return null; } };
  // { which, name, size, have, ready } for a model that is here or on its way, or null.
  async function here() {
    for (const [which, m] of Object.entries(MODELS)) {
      const found = await file(which);
      if (found) return { which, name: m.name, size: m.size, have: found.size, ready: found.size === m.size };
    }
    return null;
  }
  const remove = async (keep = "") => { const dir = await folder(); for (const which of Object.keys(MODELS)) if (which !== keep) await dir.removeEntry(which + ".gguf").catch(() => {}); };
  globalThis.DossierModels = { MODELS, folder, file, here, remove };
})();
