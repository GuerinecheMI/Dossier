/* The CV page of the extension. It works without the Dossier app: the CV then stays in this browser until the app is there. */
import { mount } from "./cv/maker.js";

const EMPTY = { skills: [], experience: [], projects: [], education: [], languages: [], preferences: {} };
const { token = "", cv = null } = await chrome.storage.local.get(["token", "cv"]), q = new URLSearchParams(location.search);
async function app(method, body) {
  const { solo, home } = DossierLink;
  if (!token && !solo) return null;
  let res;
  try { res = await fetch((solo ? "/" : home) + "api/ext/profile", { method, headers: { "X-Dossier-Token": token, "Content-Type": "application/json" }, body: body && JSON.stringify(body) }); } catch { return null; }
  const data = await res.json().catch(() => ({}));
  if (!res.ok && res.status !== 401 && res.status !== 404) throw new Error(data.error || "Dossier had a problem. Try again");
  return res.ok ? data : null; // not paired any more, or an older Dossier
}
let there = await app("GET").catch(() => null);
await mount(document.getElementById("cv"), {
  github: q.get("github") || "", go: q.get("go") === "1", print: true, saveName: there ? "Save to Dossier" : "Save in this browser",
  load: () => (there ? { profile: there, found: cv ? [{ from: "this browser", facts: cv }] : [] } : { profile: cv || EMPTY }),
  async save(next) {
    if (there) {
      const now = await app("GET");
      if (!now) throw new Error("Dossier isn't running. Start it, then press Save again");
      if (JSON.stringify(now) !== JSON.stringify(there)) throw new Error("Your profile changed in Dossier while this page was open. Reload this page first");
      there = await app("PUT", next);
      if (!there) throw new Error("Dossier isn't running. Start it, then press Save again");
      await chrome.storage.local.remove("cv");
      return "Saved to Dossier. Your resumes and letters now use it";
    }
    await chrome.storage.local.set({ cv: next });
    return "Saved in this browser. Print it from here, or open this page again when Dossier is running to move it there";
  },
});
