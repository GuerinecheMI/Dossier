// The LinkedIn companion in a real browser: the side panel's page, the real Dossier server, and made-up LinkedIn pages
// served at LinkedIn's address by this test. Nothing reaches LinkedIn or anybody else.
//   node tests/browser/test_companion.js            with the program (PYTHON names the Python to use)
//   FULL=1 node tests/browser/test_companion.js     with the full extension, after python tools/build_extension.py
// SHOTS=folder also saves pictures of the panel.
"use strict";
const fs = require("fs"), os = require("os"), path = require("path"), net = require("net"), assert = require("assert");
const { spawn } = require("child_process");
const { launch, sleep } = require("./harness");

const ROOT = path.resolve(__dirname, "..", "..");
const PAGE = (name) => fs.readFileSync(path.join(ROOT, "tests", "forms", `linkedin-${name}.html`), "utf8");
const freePort = () => new Promise((done) => {
  const s = net.createServer().listen(0, "127.0.0.1", () => { const { port } = s.address(); s.close(() => done(port === 8765 ? freePort() : port)); });
});
async function until(check, limit, what) {
  for (const end = Date.now() + limit; Date.now() < end; await sleep(250)) { const got = await check(); if (got) return got; }
  throw new Error(`Timed out waiting ${what}`);
}

(async () => {
  const full = !!process.env.FULL;
  let python, data, port = 0, token = "", browser, log = "";
  try {
    if (!full) {
      port = await freePort();
      data = fs.mkdtempSync(path.join(os.tmpdir(), "dossier-data-"));
      python = spawn(process.env.PYTHON || "python", [path.join(ROOT, "dossier.py"), "--port", String(port), "--data", data, "--no-browser"],
        { cwd: ROOT, env: { ...process.env, PYTHONDONTWRITEBYTECODE: "1", DOSSIER_BROWSER: "none" } });
      python.stdout.on("data", (d) => (log += d));
      python.stderr.on("data", (d) => (log += d));
      await until(() => fetch(`http://127.0.0.1:${port}/api/state`, { headers: { "X-Dossier": "1" } }).then((r) => r.ok, () => false), 20000, `for Dossier: ${log}`);
      token = (await (await fetch(`http://127.0.0.1:${port}/api/settings`, { headers: { "X-Dossier": "1" } })).json()).token;
    }
    browser = await launch({ port, token, full, others: true, onSubmit: () => {} });
    const { context, extensionId, popup } = browser;
    const asked = [];
    await context.route("https://www.linkedin.com/**", (route) => {
      const url = new URL(route.request().url());
      asked.push(url.pathname);
      const name = url.pathname.startsWith("/jobs/") ? "job" : url.pathname.startsWith("/feed") ? "feed" : "";
      return route.fulfill({ contentType: "text/html; charset=utf-8", body: name ? PAGE(name) : "<main><h1>Sara Example</h1></main>" });
    });
    if (full) await popup.reload();
    const api = async (method, url, body) => {
      if (!full) return (await fetch(`http://127.0.0.1:${port}${url}`, { method, headers: { "X-Dossier": "1", "Content-Type": "application/json" }, body: body && JSON.stringify(body) })).json();
      return popup.evaluate(async ([m, u, b]) => (await fetch(u, { method: m, headers: { "X-Dossier": "1", "Content-Type": "application/json" }, body: b && JSON.stringify(b) })).json(), [method, url, body]);
    };
    const { token: _, ...settings } = await api("GET", "/api/settings");
    await api("PUT", "/api/settings", { ...settings, auto: false });
    await api("PUT", "/api/profile", { first_name: "Amina", last_name: "Test", full_name: "Amina Test", email: "amina@example.test", city: "Algiers", country: "Algeria",
      skills: ["Python", "Linux", "Wireshark", "OSPF"], preferences: { titles: ["Network Technician", "Network Engineer"] } });

    const linkedin = await context.newPage();
    await linkedin.goto("https://www.linkedin.com/jobs/view/123456/");
    const panel = await context.newPage();
    const errors = [];
    panel.on("pageerror", (e) => errors.push(e.message));
    // In a browser the panel sits beside the tab. Here it is a tab itself, so "the tab in front" is the LinkedIn one.
    await panel.addInitScript(() => {
      const query = chrome.tabs.query.bind(chrome.tabs);
      chrome.tabs.query = async (q) => (q.active ? (await query({})).filter((t) => /^https:\/\/www\.linkedin\.com\/(jobs|feed|in)/.test(t.url)).slice(0, 1) : query(q));
    });
    await panel.setViewportSize({ width: 380, height: 900 });
    await panel.goto(`chrome-extension://${extensionId}/companion.html`);
    const shot = async (name) => process.env.SHOTS && (await panel.screenshot({ path: path.join(process.env.SHOTS, `${name}.png`), fullPage: true }));

    // Off until the person accepts the risk.
    await panel.locator("#off").waitFor();
    assert(await panel.locator("#on").isDisabled());
    await sleep(3500);
    assert.strictEqual((await api("GET", "/api/jobs?folder=shortlist")).jobs?.length || 0, 0, "nothing is read while it's off");
    await shot("off");
    await panel.locator("#agree").check();
    await panel.locator("#on").click();

    // A good job is read, rated and kept, with the people hiring for it.
    await panel.locator("#title", { hasText: "Network Technician" }).waitFor({ timeout: 30000 });
    await panel.locator("#people li").first().waitFor({ timeout: 30000 });
    assert.strictEqual(await panel.locator("#where").innerText(), "Northwind Telecom, Algiers, Algeria");
    assert(Number(await panel.locator("#score").innerText()) >= 65);
    const people = await panel.locator("#people li strong").allInnerTexts();
    assert.deepStrictEqual(people, ["Sara Example", "Yacine Sample", "jobs@northwind.example"]);
    assert.match(await panel.locator("#people li").first().innerText(), /Talent Partner at Northwind Telecom/);

    await panel.locator("#people li button").first().click();
    await until(async () => (await panel.locator("#words").inputValue()).startsWith("Hi Sara,"), 10000, "for the note");
    assert((await panel.locator("#words").inputValue()).length <= 200);
    await shot("job");
    await panel.locator("#done").click();
    await panel.locator("#people li", { hasText: "You wrote on" }).waitFor();

    // In the feed, only hiring posts that are on screen.
    await linkedin.goto("https://www.linkedin.com/feed/");
    await panel.locator("#seen li", { hasText: "Junior Network Engineer" }).waitFor({ timeout: 30000 });
    await sleep(3500);
    const listed = await panel.locator("#seen li").allInnerTexts();
    assert.strictEqual(listed.length, 2, listed.join(" | "));
    assert(!listed.join().includes("chef"), "a post below the screen isn't read");
    await panel.locator("#seen li button", { hasText: "Junior Network Engineer" }).click();
    await shot("feed");

    // On somebody's profile, they can be added to the job that is shown.
    await linkedin.goto("https://www.linkedin.com/in/sara-example/");
    await panel.locator("#watch button", { hasText: "Add Sara Example" }).click();
    await panel.locator("#people li", { hasText: "Sara Example" }).waitFor({ timeout: 10000 });

    // Turned off, it stops looking.
    await panel.locator("#stop").click();
    await panel.locator("#off").waitFor();
    assert.deepStrictEqual(errors, []);
    assert.deepStrictEqual(asked.filter((p) => !/^\/(jobs\/view\/123456\/|feed\/|in\/sara-example\/|favicon\.ico)$/.test(p)), [], "the companion never asks LinkedIn for anything");
    console.log(`ok - the companion (${full ? "full extension" : "with the program"})`);
  } finally {
    if (browser) await browser.close().catch(() => {});
    if (python) python.kill();
    if (data) setTimeout(() => fs.rmSync(data, { recursive: true, force: true }), 500);
  }
})().catch((e) => { console.error(e); process.exitCode = 1; });
