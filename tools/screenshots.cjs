// Takes pictures of Dossier on invented data. The README uses jobs.png and form.png. Start python tests/demo.py --port 8771 fresh, then:
//   PLAYWRIGHT=/path/to/node_modules/playwright node tools/screenshots.cjs 8771 <folder>
"use strict";
const path = require("path");
const { launch, sleep } = require("../tests/browser/harness");
const port = Number(process.argv[2] || 8771), base = `http://127.0.0.1:${port}/`, out = (name) => path.join(process.argv[3] || ".", name + ".png");
const api = async (method, url, body) => (await fetch(base + url, { method, headers: { "X-Dossier": "1", "Content-Type": "application/json" }, body: body && JSON.stringify(body) })).json();

(async () => {
  const { token } = await api("GET", "api/settings");
  const browser = await launch({ port, token, onSubmit: () => {}, others: true });
  try {
    const page = await browser.context.newPage();
    await page.setViewportSize({ width: 1440, height: 900 });
    const jobs = (await api("GET", "api/jobs?folder=inbox")).jobs, saved = (await api("GET", "api/applications")).jobs;
    const english = jobs.find((j) => /Embedded Linux/.test(j.title)) || jobs[1];
    const open = async (address, scheme) => { await page.emulateMedia({ colorScheme: scheme, reducedMotion: "reduce" }); await page.goto("about:blank"); await page.goto(base + "#/" + address); await sleep(1300); };
    await open("today", "light");
    await page.screenshot({ path: out("today") });
    await open("jobs/inbox/" + english.id, "light");
    const later = page.getByRole("button", { name: "Later" }); // the pop-up with a question
    if (await later.count()) { await later.click(); await sleep(400); }
    await page.screenshot({ path: out("jobs") });
    await open("jobs/inbox/" + english.id, "dark");
    await page.screenshot({ path: out("jobs-dark") });
    for (const [name, address, scheme] of [["applications", "applications", "light"], ["resume", `job/${saved.find((j) => j.status === "shortlist").id}/resume`, "light"], ["auto-apply", "auto", "dark"]]) {
      await open(address, scheme);
      await page.screenshot({ path: out(name) });
    }
    await page.setViewportSize({ width: 1280, height: 1500 });
    await open("settings", "light");
    await page.getByLabel("AI in this browser").selectOption("model");
    await page.getByRole("button", { name: "Download Qwen3.5 2B" }).waitFor();
    await sleep(7000); // until the "Saved" message has gone
    const at = await page.locator(".setting").filter({ hasText: "AI in this browser" }).boundingBox();
    await page.screenshot({ path: out("ai-settings"), clip: { x: at.x - 24, y: at.y + 6, width: at.width + 48, height: at.height - 12 } });
    await page.getByLabel("AI in this browser").selectOption("");

    // A sample form, filled in for the person to check. It's served by the harness, never by a real site.
    const { id } = await api("POST", "api/jobs", { title: "Network technician", company: "Sample Co", url: "https://job-boards.greenhouse.io/sample-co/jobs/1", description: "Networking." });
    await api("POST", `api/jobs/${id}/approve`, {});
    for (const i of (await api("GET", "api/apply")).items.filter((x) => x.job_id !== id)) await api("POST", `api/apply/${i.job_id}/skip`, {});
    await api("PUT", "api/apply/settings", { on: true, mode: "check" });
    await browser.look();
    for (let i = 0; i < 60 && !(await browser.idle() && browser.atsTabs().length); i++) await sleep(500);
    const form = browser.atsTabs()[0];
    await form.setViewportSize({ width: 1440, height: 900 });
    await form.emulateMedia({ colorScheme: "light" });
    await sleep(1500);
    await form.screenshot({ path: out("form") });
  } finally { await browser.close(); }
})().catch((e) => { console.error(e); process.exit(1); });
