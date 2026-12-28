// The CV page in the extension and in the app, on invented data. Start python tests/demo.py --port 8772, then: node tests/browser/cv.cjs 8772 [folder for pictures].
// PLAYWRIGHT can point to an installed playwright folder. GitHub is never asked: its answers are made up here.
"use strict";
const path = require("path"), assert = require("assert");
const { launch } = require("./harness.js");
const port = Number(process.argv[2] || 8772), shots = process.argv[3], base = `http://127.0.0.1:${port}`, file = (n) => path.join(__dirname, "..", "cv", "files", n);
const repo = (name, description, more) => ({ name, description, fork: false, private: false, size: 9, stargazers_count: 1, pushed_at: "2026-10-01", language: "Python", topics: [], html_url: "https://github.com/lina-sample/" + name, ...more });
const HUB = { "/users/lina-sample": { login: "lina-sample", type: "User", name: "Lina Benali", bio: "Networks and small devices", location: "Algiers, Algeria", blog: "", email: null },
  "/users/lina-sample/repos": [repo("port-map", "Draws a map of the network ports in a building"), repo("soil-node", "Soil sensor that reports over MQTT", { language: "C++", topics: ["esp32"] }), repo("half-done", null)],
  "/search/issues": { items: [{ title: "Fix a wrong port number in the guide", repository_url: "https://api.github.com/repos/someone/netguide", html_url: "https://github.com/someone/netguide/pull/4" }] } };
const hub = async (context) => {
  await context.route("https://api.github.com/**", (r) => { const a = HUB[new URL(r.request().url()).pathname]; return r.fulfill({ status: a ? 200 : 404, headers: { "access-control-allow-origin": "*" }, contentType: "application/json", body: JSON.stringify(a || {}) }); });
  await context.route("https://raw.githubusercontent.com/**", (r) => r.fulfill({ status: 404, headers: { "access-control-allow-origin": "*" }, body: "" }));
  await context.route("https://github.com/**", (r) => r.fulfill({ contentType: "text/html", body: '<meta name="user-login" content="lina-sample"><h1>GitHub</h1>' }));
};
const EMPTY = { full_name: "", skills: [], experience: [], projects: [], education: [], languages: [], preferences: { titles: ["Network Engineer"] } };
(async () => {
  let bad = 0;
  const t = async (name, f) => { try { await f(); console.log("ok  ", name); } catch (e) { bad++; console.log("FAIL", name, "\n    ", e.message.split("\n").slice(0, 16).join("\n     ")); } };
  const call = async (method, url, body) => { const r = await fetch(base + url, { method, headers: { "X-Dossier": "1" }, body: body && JSON.stringify(body) }); assert(r.ok, `${url} ${r.status}`); return r.json(); };
  assert.equal((await call("GET", "/api/profile")).email, "lina@example.com", "this isn't the demo"); // never touch a real profile
  const mine = await call("GET", "/api/profile"), { token } = await call("GET", "/api/settings"), errors = [];
  const watch = (p) => { p.setDefaultTimeout(8000); p.on("pageerror", (e) => errors.push(e.message)); p.on("console", (m) => m.type() === "error" && !/status of 4|ERR_FAILED/.test(m.text()) && errors.push(m.text())); return p; };
  const x = await launch({ port, token: "", onSubmit() {} }), { context } = x;
  await hub(context);
  const ext = (p) => `chrome-extension://${x.extensionId}/${p}`, paper = (p) => p.innerText(".mk-paper"), shot = (p, n) => shots && p.screenshot({ path: path.join(shots, n + ".png") });

  const p = watch(await context.newPage());
  await p.setViewportSize({ width: 1440, height: 900 });
  await t("extension without the app: GitHub gives a CV with nothing typed", async () => {
    await p.goto(ext("cv.html?github=lina-sample&go=1"));
    await p.waitForSelector(".mk-found .mk-row");
    const s = await paper(p);
    for (const w of ["Lina Benali", "Algiers, Algeria", "github.com/lina-sample", "port-map", "soil-node", "Contributions to netguide", "Python"]) assert(s.includes(w), w + " is missing");
    assert(!s.includes("half-done"), "a project nobody described is in");
    await shot(p, "extension-github");
  });
  await t("LinkedIn's PDF joins it, and unticking takes something out", async () => {
    await p.setInputFiles("input[type=file]", file("linkedin.pdf"));
    await p.waitForFunction(() => document.querySelector(".mk-paper").innerText.includes("Noorlane Relay"));
    const s = await paper(p);
    assert(s.includes("port-map") && s.includes("Telecom engineering student |"), "LinkedIn's own headline goes first");
    await p.click(".mk-row:has-text('Lab Volunteer') input");
    assert(!(await paper(p)).includes("Lab Volunteer"));
    await shot(p, "extension-both");
  });
  await t("saved in the browser, and there after a reload", async () => {
    await p.click("text=Save in this browser");
    await p.waitForFunction(() => /^Saved in this browser/.test(document.querySelector(".mk-say").textContent));
    await p.goto(ext("cv.html"));
    const s = await paper(p);
    assert(s.includes("Noorlane Relay") && !s.includes("Lab Volunteer"));
  });
  await t("printing leaves only the CV", async () => { await p.emulateMedia({ media: "print" }); assert(!(await p.isVisible(".mk-left")) && !(await p.isVisible(".mk-bar")) && (await p.isVisible(".mk-paper"))); await p.emulateMedia({ media: "screen" }); });
  await t("a file that can't be used says so and changes nothing", async () => {
    const s = await paper(p);
    await p.setInputFiles("input[type=file]", { name: "photo.png", mimeType: "image/png", buffer: Buffer.from("no") });
    await p.waitForSelector(".mk-say.mk-bad");
    assert.equal(await paper(p), s);
  });
  await t("paired: the CV kept in the browser moves to Dossier, wishes stay", async () => {
    await call("PUT", "/api/profile", EMPTY);
    await p.evaluate((v) => chrome.storage.local.set({ token: v }), token);
    await p.goto(ext("cv.html"));
    await p.click("text=Save to Dossier");
    await p.waitForFunction(() => /^Saved to Dossier/.test(document.querySelector(".mk-say").textContent));
    const now = await call("GET", "/api/profile");
    assert.deepEqual([now.full_name, now.experience.length, now.preferences.titles], ["Lina Benali", 2, ["Network Engineer"]]);
  });
  await t("a profile that changed meanwhile isn't overwritten", async () => {
    await p.goto(ext("cv.html?github=lina-sample&go=1"));
    await p.waitForSelector(".mk-found .mk-row");
    await call("PUT", "/api/profile", { ...EMPTY, full_name: "Changed Elsewhere" });
    await p.click(".mk-row:has-text('half-done') input");
    await p.click("text=Save to Dossier");
    await p.waitForSelector(".mk-say.mk-bad");
    assert.equal((await call("GET", "/api/profile")).full_name, "Changed Elsewhere");
  });
  await t("the popup's button opens it", async () => {
    await x.popup.goto(ext("popup.html")); await x.popup.waitForTimeout(500); await shot(x.popup, "popup");
    const [n] = await Promise.all([context.waitForEvent("page"), x.popup.click("#cv")]);
    await n.waitForSelector(".mk-paper");
    await n.close();
  });

  const a = watch(await context.newPage());
  await a.setViewportSize({ width: 1440, height: 900 });
  await t("app: a full profile keeps its own words, new things are offered, Undo works", async () => {
    await call("PUT", "/api/profile", mine);
    await a.goto(base + "/#/profile");
    await a.click("text=Fill from GitHub, LinkedIn or a CV");
    await a.fill("#mk-github", "lina-sample");
    await a.keyboard.press("Enter");
    await a.waitForSelector(".mk-found .mk-row");
    await a.setInputFiles("input[type=file]", file("cv.pdf"));
    await a.waitForFunction(() => /^Read your old CV/.test(document.querySelector(".mk-say").textContent));
    assert((await paper(a)).includes(mine.headline));
    await shot(a, "app-full");
    await a.click("text=Save to my profile");
    await a.waitForSelector(".screen.profile input");
    const now = await call("GET", "/api/profile");
    assert.deepEqual([now.headline, now.experience, now.preferences], [mine.headline, mine.experience, mine.preferences]);
    assert(now.projects.length > mine.projects.length);
    await a.click(".toast .act");
    await a.waitForTimeout(700);
    assert.deepEqual(await call("GET", "/api/profile"), mine);
  });
  await t("app: leaving with something unsaved asks first", async () => {
    await a.goto(base + "/#/import");
    await a.setInputFiles("input[type=file]", file("linkedin.pdf"));
    await a.waitForSelector(".mk-found .mk-row");
    await a.click(".nav >> text=Jobs");
    await a.waitForSelector("dialog >> text=Leave without saving?");
    await a.click("dialog >> text=Leave >> nth=-1");
    await a.waitForSelector(".rows .row");
  });
  await t("app: the first run is filled in and goes on from there", async () => {
    await call("PUT", "/api/profile", EMPTY);
    await a.goto(base + "/#/welcome/start"); await a.reload();
    await a.waitForSelector(".tiles"); await a.waitForTimeout(600); await shot(a, "app-welcome");
    await a.setInputFiles("input[type=file]", file("word.docx"));
    await a.waitForSelector(".tile.done");
    await a.click(".wfoot >> text=Continue");
    await a.waitForSelector("[data-key=full_name]");
    assert.equal(await a.inputValue("[data-key=full_name]"), "Lina Benali");
  });
  await t("phone and light", async () => {
    await a.setViewportSize({ width: 375, height: 760 }); await a.emulateMedia({ colorScheme: "light" });
    await a.goto(base + "/#/import"); await a.waitForSelector(".mk-paper"); await a.waitForTimeout(700);
    assert(await a.evaluate(() => document.documentElement.scrollWidth <= innerWidth), "it scrolls sideways");
    await shot(a, "app-phone");
  });
  await call("PUT", "/api/profile", mine);
  if (errors.length) { bad++; console.log("ERRORS", [...new Set(errors)].join("\n  ")); }
  console.log(bad ? `${bad} failed` : "all passed");
  await context.close();
  process.exit(bad ? 1 : 0);
})();
