// The browser side shared by the two tests: Playwright's Chromium with a copy of the extension that talks to a test
// port, the made-up forms served at the real ATS addresses, and everything else refused.
"use strict";
const fs = require("fs"), os = require("os"), path = require("path"), assert = require("assert");
const { chromium } = require(process.env.PLAYWRIGHT || "playwright");

const ROOT = path.resolve(__dirname, "..", "..");
const FORM = (name) => fs.readFileSync(path.join(ROOT, "tests", "forms", `${name}.html`), "utf8");
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// variantFor(url) may name a form's variant when the address can't carry it. onSubmit(data) gets what a form sent.
// ai: the source of a function (system, prompt) => reply, which stands in for the browser's built-in AI.
// har: a saved copy of a real form (measure_forms.js), served instead of the samples. Nothing else is reachable.
// models: { url, size } of a small file to download instead of the real models.
// silent: Chrome's built-in AI is there but never answers, as when Chrome can't reach its servers.
// others: the person allowed the extension to work on every site.
// full: the full extension from tools/build_extension.py, which has the program inside, in place of one that talks to a port.
async function launch({ port, token, onSubmit, variantFor = () => null, ai = "", others = false, har = "", models = null, full = false, profile = "", silent = false }) {
  assert(port !== 8765, "8765 is the live app");
  const temp = fs.mkdtempSync(path.join(os.tmpdir(), "dossier-ext-"));
  const extension = path.join(temp, "extension");
  fs.cpSync(full ? path.join(ROOT, "dist", "dossier-extension") : path.join(ROOT, "extension"), extension, { recursive: true });
  for (const name of fs.readdirSync(extension)) {
    if (!/\.(js|json)$/.test(name)) continue;
    const file = path.join(extension, name);
    let text = fs.readFileSync(file, "utf8").replaceAll("127.0.0.1:8765", `127.0.0.1:${port || 1}`);
    if (name === "background.js") {
      text = text.replace("outcome: 45000", "outcome: 15000"); // so the silent case is quicker
      if (har) text = text.replace("upload: 45000", "upload: 4000").replace("options: 8000", "options: 2500"); // a saved copy can't answer, so don't wait for it
      // context.route misses the very first request of a tab an extension opens (the host rule below refuses it then),
      // so in the test copy the tab starts empty and goes to the form once Playwright is watching it.
      const create = "tab = await chrome.tabs.create({ url, active: false });";
      assert(text.includes(create));
      text = text.replace(create, 'tab = await chrome.tabs.create({ url: "about:blank", active: false }); await sleep(400); await chrome.tabs.update(tab.id, { url });');
    }
    if (name === "companion.js") { // the same for the tab that the companion sends from
      const create = "tab = await chrome.tabs.create({ url, active: false });";
      assert(text.includes(create));
      text = text.replace(create, 'tab = await chrome.tabs.create({ url: "about:blank", active: false }); await sleep(400); await chrome.tabs.update(tab.id, { url }); await sleep(400);');
    }
    assert(!text.includes("8765"), `${name} still points at the live app`);
    fs.writeFileSync(file, text);
  }
  if (others) {
    const file = path.join(extension, "manifest.json"), manifest = JSON.parse(fs.readFileSync(file, "utf8"));
    manifest.host_permissions.push(...manifest.optional_host_permissions);
    delete manifest.optional_host_permissions;
    fs.writeFileSync(file, JSON.stringify(manifest));
  }
  if (full && models) { // the tests' relay is on this computer, in place of *.workers.dev
    const file = path.join(extension, "manifest.json"), manifest = JSON.parse(fs.readFileSync(file, "utf8"));
    manifest.host_permissions.push("http://127.0.0.1/*");
    fs.writeFileSync(file, JSON.stringify(manifest));
  }
  if (models) {
    const file = path.join(extension, "ai", "models.js"), text = fs.readFileSync(file, "utf8");
    fs.writeFileSync(file, text.replace(/size: \d+/g, "size: " + models.size).replace(/url: at\([^)]*\)/g, "url: " + JSON.stringify(models.url)));
  }
  if (silent) {
    const file = path.join(extension, "ai", "engine.js");
    fs.writeFileSync(file, `Object.defineProperty(globalThis, "LanguageModel", { value: { availability: () => new Promise(() => {}) } });\n${fs.readFileSync(file, "utf8")}`);
  }
  if (ai) {
    const file = path.join(extension, "ai", "engine.js");
    fs.writeFileSync(file, `Object.defineProperty(globalThis, "LanguageModel", { value: { availability: async () => "available",
      create: async (o) => ({ prompt: async (text) => { await new Promise((r) => setTimeout(r, 300)); return JSON.stringify((${ai})(o.initialPrompts[0].content, text)); }, destroy() {} }) } });\n${fs.readFileSync(file, "utf8")}`);
  }
  const context = await chromium.launchPersistentContext(profile || path.join(temp, "profile"), {
    channel: "chromium",
    headless: !process.env.HEADED,
    // Playwright switches background throttling off by default. Leave it on, as in a real browser.
    ignoreDefaultArgs: ["--disable-extensions", "--disable-background-timer-throttling", "--disable-renderer-backgrounding", "--disable-backgrounding-occluded-windows"],
    args: [`--disable-extensions-except=${extension}`, `--load-extension=${extension}`, "--no-proxy-server",
      "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1", "--window-position=-2400,0"],
  });
  if (har) await context.routeFromHAR(har, { notFound: "abort" });
  // Requests of the page that runs the model hang when they are watched. The rules above already refuse every other host.
  if (!models) await context.route("**/*", (route) => {
    const url = new URL(route.request().url());
    if (url.hostname === "127.0.0.1" && url.port === String(port)) return route.continue();
    if (url.protocol === "chrome-extension:") return route.continue();
    if (har) return route.fallback(); // the saved copy, or nothing
    const form = { "job-boards.greenhouse.io": "greenhouse", "jobs.lever.co": "lever", "jobs.ashbyhq.com": "ashby", "careers.sample.test": "careers", "apply.workable.com": "workable", "careers.components.test": "components" }[url.hostname];
    if (url.hostname === "example.com") return route.fulfill({ contentType: "text/html", body: "<h1>Somewhere else</h1>" });
    if (!form) return route.abort();
    if (url.pathname === "/submit-log") {
      onSubmit(route.request().postDataJSON(), url);
      return route.fulfill({ body: "ok" });
    }
    const variant = variantFor(url);
    let body = FORM(form);
    if (variant) body = body.replace("<body>", `<body><script>window.VARIANT = ${JSON.stringify(variant)};</script>`);
    return route.fulfill({ contentType: "text/html; charset=utf-8", body });
  });
  const worker = context.serviceWorkers()[0] || (await context.waitForEvent("serviceworker"));
  const extensionId = new URL(worker.url()).host;
  const popup = await context.newPage();
  await popup.goto(`chrome-extension://${extensionId}/popup.html`);
  await popup.evaluate((t) => chrome.storage.local.set({ token: t }), token);

  return {
    context, popup, extensionId, worker,
    look: () => popup.evaluate(() => chrome.runtime.sendMessage({ type: "look" })),
    atsTabs: () => context.pages().filter((p) => /greenhouse|lever\.co|ashbyhq|example\.com|careers\.sample|components|workable/.test(p.url())),
    idle: () => popup.evaluate(async () => !(await chrome.storage.session.get("run")).run),
    state: () => popup.evaluate(() => chrome.storage.session.get()),
    notes: () => popup.evaluate(async () => Object.keys(await chrome.notifications.getAll())),
    close: async () => { await context.close(); fs.rmSync(temp, { recursive: true, force: true }); },
  };
}

module.exports = { launch, sleep };
