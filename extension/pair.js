"use strict";
/* Runs only on Dossier's own page. Tells it that the extension is here, and takes the pairing code from it, so nobody has to copy one. */
(() => {
  const solo = !!chrome.runtime.getManifest().options_page; // the full extension: Dossier's page is part of it, so there is nothing to pair
  const say = (data) => window.postMessage(data, location.origin);
  const hello = async () => {
    const { token } = await chrome.storage.local.get("token");
    say({ dossier: "extension", version: chrome.runtime.getManifest().version, paired: solo || !!token });
  };
  addEventListener("message", async (e) => {
    if (e.source !== window || e.origin !== location.origin || typeof e.data !== "object" || !e.data) return;
    try {
      if (e.data.dossier === "hello") await hello();
      if (e.data.dossier === "pair" && typeof e.data.token === "string") {
        say({ dossier: "paired", ok: (await chrome.runtime.sendMessage({ type: "pair", token: e.data.token.slice(0, 200) })) === true });
      }
      if (e.data.dossier === "model" && ["state", "download", "stop", "remove", "ask"].includes(e.data.do)) {
        const { id, do: what, which, task } = e.data;
        say({ dossier: "modeled", id, ...(await chrome.runtime.sendMessage({ type: "model", do: what, which, task }) || { error: "The model stopped. Try again" }) });
      }
      if (e.data.dossier === "begin") await chrome.runtime.sendMessage({ type: "begin" });
      if (e.data.dossier === "show") say({ dossier: "shown", ok: (await chrome.runtime.sendMessage({ type: "show", job_id: e.data.job_id })) === true });
    } catch { /* the extension was updated or removed while the page was open */ }
  });
  hello().catch(() => {});
})();
