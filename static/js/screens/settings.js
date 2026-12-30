/* How Dossier looks and runs on this computer. Everything here is saved the moment it changes. */
import { h, icon, mark, memory, swap } from "../lib/dom.js";
import { get, post, put } from "../lib/api.js";
import { again, go } from "../lib/router.js";
import { forgetProfile, refresh, state, subscribe } from "../lib/store.js";
import { ask, choice, copy, guard, save, toast } from "../lib/ui.js";
import { setTheme, stopped } from "../main.js";
import { aiSettings } from "../parts/ai.js";
import { ours, own } from "../parts/connect.js";

export default {
  title: "Settings",
  async open(root, [at]) {
    const s = await get("/api/settings");
    const part = (name, text, ...kids) => h("section", { class: "setting" }, h("div", {}, h("h2", {}, name), h("p", { class: "quiet" }, text)), h("div", { class: "does" }, kids));

    /* extension */
    const seen = h("p", {});
    const copyCode = h("button", { class: "btn", onclick: () => copy(s.token, "Code copied") }, icon("copy", 18), "Copy code");
    const drawSeen = () => { const on = !!state.apply?.extension_ok; seen.hidden = ours(); seen.className = "seen " + (on ? "good" : "quiet"); swap(seen, icon(on ? "check" : "plug", 18), on ? "Paired and working" : "Not seen in the last two minutes"); copyCode.classList.toggle("key", !on); };
    drawSeen();

    const ai = aiSettings(s);

    /* your data */
    const file = h("input", { type: "file", accept: ".json,application/json", hidden: true, "aria-label": "Backup file", onchange: guard(async () => {
      const f = file.files[0];
      if (!f) return;
      let data = null;
      try { data = JSON.parse(await f.text()); } catch { /* said below */ }
      file.value = "";
      if (!data || typeof data !== "object" || Array.isArray(data)) throw Object.assign(new Error(`${f.name} isn't a Dossier backup. Nothing was changed`), { code: 400 });
      if (!(await ask({ title: "Restore this backup?", text: `Everything in Dossier now is replaced by what's in ${f.name}. Save a backup of today's data first if you might want it back.`, ok: "Restore backup" }))) return;
      await post("/api/restore", data);
      forgetProfile();
      await refresh();
      toast("Backup restored");
      again();
    }) });
    const backup = guard(async () => { save(`dossier-backup-${new Date().toISOString().slice(0, 10)}.json`, JSON.stringify(await get("/api/backup"), null, 1), "application/json"); toast("Backup saved to your downloads"); });
    const stop = guard(async () => { await post("/api/quit"); stopped(); goodbye(); });
    const wipe = guard(async () => {
      const v = await ask({ title: "Delete everything?", text: "Your profile, answers, jobs and letters are removed from this computer. This can't be undone.", danger: true, ok: "Delete everything", fields: [{ key: "confirm", label: "Type “delete everything” to confirm", wide: true, required: true }] });
      if (!v) return;
      await post("/api/wipe", { confirm: v.confirm.trim().toLowerCase().replace(/[“”"]/g, "") });
      forgetProfile();
      memory.set("welcome", 1);
      await refresh();
      toast("Everything is deleted");
      go("welcome/1");
    });

    const solo = state.solo, sites = h("div", { class: "does" }); // solo: the full extension, with no program beside it
    if (solo) drawSites(sites);
    root.append(h("div", { class: "page formpage" }, h("header", { class: "pagehead" }, h("h1", {}, "Settings")), h("div", { class: "panel settings" },
      part("Look", "Light, dark, or the same as the rest of your computer.", choice("Look", [{ value: "", label: "Computer", icon: "screen" }, { value: "light", label: "Light", icon: "sun" }, { value: "dark", label: "Dark", icon: "moon" }], memory.get("look", ""), setTheme)),
      own() && part("Where forms open", "Dossier can work in a window of its own, or in the browser you use every day.", choice("Where forms open", [{ value: "own", label: `Its own ${own().name} window` }, { value: "mine", label: "My browser" }], ours() ? "own" : "mine", guard(async (browser) => { await put("/api/apply/settings", { browser }); await refresh(); drawSeen(); toast(browser === "own" ? "Forms open in Dossier's own window" : "Forms open in your browser, through the extension"); })),
        h("p", { class: "quiet" }, own().error || "Its own window needs nothing installed. It keeps its own sign-ins, and opens by itself when auto-apply has work. My browser needs the extension below.")),
      solo ? part("Other sites", "Dossier reads the job sites it knows, and fills in Greenhouse, Lever, Ashby and Workable forms. For careers pages and forms elsewhere it needs your browser's permission.", sites)
        : part("Browser extension", own() ? "Only for “My browser”, and for saving a job from any site with one press." : "It fills in application forms from your profile, and saves jobs from any site.", seen, h("div", { class: "paircode" }, h("code", { "aria-label": "Pairing code" }, s.token), copyCode),
        h("ol", { class: "howto" }, h("li", {}, "In Chrome open ", h("code", {}, "chrome://extensions"), ", in Edge ", h("code", {}, "edge://extensions"), ", and turn on Developer mode."), h("li", {}, "Press Load unpacked and choose the ", h("code", {}, "extension"), " folder inside the Dossier folder."), h("li", {}, "Press the Dossier button in your browser, paste the code and press Pair with Dossier."))),
      Object.assign(part("AI", "Writes answers to open questions, letters and resumes from your profile. What it writes is checked against your profile, and Dossier works without it too.", ai.el), { id: "ai-part" }),
      part("Your data", solo ? "Your profile, jobs, letters and answers are kept inside this extension, on this computer. Removing the extension deletes them, so save a backup now and then." : "Your profile, jobs, letters and answers are in one file on this computer.",
        solo ? h("p", { class: "quiet" }, "Coming from the Dossier program? Save a backup there, under Settings, and restore it here.") : h("div", { class: "where" }, h("code", {}, s.data_path), h("button", { class: "tool", title: "Copy the path", "aria-label": "Copy the path", onclick: () => copy(s.data_path, "Path copied") }, icon("copy", 18))),
        h("div", { class: "acts" }, h("button", { class: "btn", onclick: backup }, icon("download", 18), "Save a backup"), h("button", { class: "btn", onclick: () => file.click() }, icon("upload", 18), "Restore a backup"), file)),
      !state.practice && part("See it as a new user", "An empty practice copy, from the very first step.", h("p", { class: "quiet" }, "It can't see your data and never sends anything. It's deleted when you close it."), h("a", { class: "btn", href: "#/practice", target: "_blank" }, "Open a practice copy", icon("out", 17))),
      !solo && part("Stop Dossier", "It keeps running after you close this page, so it can look for jobs. While it's stopped, nothing is searched or sent.", h("div", { class: "acts" }, h("button", { class: "btn", onclick: stop }, icon("power", 18), "Stop Dossier"))),
      part("Delete everything", "Removes your profile, answers, jobs and letters from this computer. It can't be undone.", h("div", { class: "acts" }, h("button", { class: "btn bad", onclick: wipe }, icon("bin", 18), "Delete everything"))))));
    const off = subscribe(drawSeen);
    if (at === "ai") requestAnimationFrame(() => { const el = document.getElementById("ai-part"); el?.scrollIntoView({ block: "start" }); el?.querySelector("select")?.focus({ preventScroll: true }); });
    return { close() { ai.close(); off(); return true; } };
  },
};

/* Asking the browser for every site, or giving that back. Only a click may ask. */
const EVERYWHERE = { origins: ["https://*/*"] };
async function drawSites(box) {
  const has = await chrome.permissions.contains(EVERYWHERE);
  swap(box, h("p", { class: "seen " + (has ? "good" : "quiet") }, icon(has ? "check" : "globe", 18), has ? "Allowed on every site" : "Only on the sites it knows"),
    h("div", { class: "acts" }, h("button", { class: "btn", onclick: guard(async () => { await chrome.permissions[has ? "remove" : "request"](EVERYWHERE); await drawSites(box); }) }, has ? "Stop working on other sites" : "Allow other sites")));
}

/* The last page. The server is gone, so nothing else on the screen would work. */
function goodbye() {
  const note = h("p", { role: "status" });
  const back = h("button", { class: "btn", onclick: guard(async () => { try { await get("/api/state"); } catch { note.textContent = "It's still stopped. Start it with the icon first."; return; } location.reload(); }) }, "Open Dossier again");
  for (const el of document.body.children) el.inert = true;
  const page = h("main", { class: "ended", tabindex: "-1" }, h("div", {}, mark(64), h("h1", {}, "Dossier has stopped"), h("p", {}, "Everything is saved. Start it again with the Dossier icon on your desktop. You can close this tab."), back, note));
  document.body.append(page);
  document.title = "Dossier has stopped";
  page.focus();
}
