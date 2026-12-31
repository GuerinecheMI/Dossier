// The full extension: what is kept, what is found, and whether it makes the same things as the program. Everything in it is invented.
//   python tools/build_extension.py    (then)    node tests/browser/test_full_extension.js [name filter]
// Applying is tried by FULL=1 node tests/browser/test_real_server.js. Every address leads to a small server in this file.
"use strict";
const fs = require("fs"), os = require("os"), path = require("path"), https = require("https"), assert = require("assert");
const { spawn, execFileSync } = require("child_process");
const { chromium } = require(process.env.PLAYWRIGHT || "playwright");

const ROOT = path.resolve(__dirname, "..", ".."), temp = fs.mkdtempSync(path.join(os.tmpdir(), "dossier-full-"));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function until(check, limit, what) {
  for (const end = Date.now() + limit; Date.now() < end; await sleep(200)) { const got = await check(); if (got) return got; }
  throw new Error(`Timed out waiting ${what}`);
}

// ---------- the only site there is ----------
const pixel = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAACAAAAAgCAIAAAD8GO2jAAAAKklEQVR4nO3NMQEAAAjDMMC/52ECvlRA00nqs3m9AwAAAAAAAAAAAJy1C7oDPd2B0R8AAAAASUVORK5CYII=", "base64");
const asked = [];
const text = "<p>You set up networking for our customers, in Python and Linux.</p>".repeat(40);
const SITES = {
  "remotive.com": () => JSON.stringify({ jobs: Array.from({ length: 600 }, (_, i) => ({ title: `Network technician ${i}`, company_name: `Sample Co ${i}`, url: `https://remotive.com/jobs/${i}`, candidate_required_location: "Worldwide",
    job_type: "full_time", publication_date: new Date().toISOString(), description: text, company_logo: i < 3 ? "https://remotive.com/logo.png" : "" })) }),
  "jobicy.com": () => JSON.stringify({ jobs: [{ jobTitle: "Support engineer", companyName: "Other Co", url: "https://jobicy.com/jobs/1", jobGeo: "Anywhere", jobType: ["Part-Time"], pubDate: "2026-12-01 10:00:00", jobDescription: text }] }),
  // The list of companies, as GitHub gives it: a release's file is sent on to another site, and neither says that other pages may read it.
  "github.com": (req, res) => { if (req.url === LIST) res.writeHead(302, { Location: `https://release-assets.githubusercontent.com${STORED}` }).end(); },
  "release-assets.githubusercontent.com": (req, res) => { if (req.url === STORED) res.writeHead(200, { "Content-Type": "application/octet-stream", "Content-Disposition": "attachment; filename=companies.json" }).end(COMPANIES); },
};
const LIST = "/GuerinecheMI/Dossier/releases/download/companies/companies.json", STORED = "/github-production-release-asset/1/2?sig=sample&se=2026";
const COMPANIES = JSON.stringify({ version: 1, made_at: "2026-12-29T03:00:00Z", companies: [{ name: "Acme Säure", url: "https://jobs.lever.co/acme", jobs: 12, places: ["Remote, EMEA", "Worldwide"] }] });
execFileSync("openssl", ["req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=sample", "-keyout", path.join(temp, "key"), "-out", path.join(temp, "cert")], { stdio: "ignore" });
const site = https.createServer({ key: fs.readFileSync(path.join(temp, "key")), cert: fs.readFileSync(path.join(temp, "cert")) }, (req, res) => {
  asked.push({ host: req.headers.host, url: req.url, cookie: req.headers.cookie });
  if (req.url === "/logo.png") return res.setHeader("Content-Type", "image/png"), res.end(pixel);
  const body = SITES[req.headers.host]?.(req, res);
  if (res.headersSent) return;
  res.statusCode = body ? 200 : 404;
  res.end(body || "Nothing here");
});

// ---------- the extension ----------
async function open(profile, change = () => {}) {
  const extension = path.join(profile, "extension");
  if (!fs.existsSync(extension)) { fs.cpSync(path.join(ROOT, "dist", "dossier-extension"), extension, { recursive: true }); change(extension); }
  const context = await chromium.launchPersistentContext(path.join(profile, "browser"), { channel: "chromium", headless: !process.env.HEADED, ignoreHTTPSErrors: true, ignoreDefaultArgs: ["--disable-extensions"],
    args: [`--disable-extensions-except=${extension}`, `--load-extension=${extension}`, "--no-proxy-server", "--ignore-certificate-errors", `--host-resolver-rules=MAP * 127.0.0.1:${site.address().port}`] });
  const worker = context.serviceWorkers()[0] || (await context.waitForEvent("serviceworker")), base = `chrome-extension://${new URL(worker.url()).host}/index.html`;
  const page = await context.newPage(), errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto(base);
  await page.waitForFunction(() => navigator.serviceWorker.controller && document.querySelector("#main h1, #main h2"), null, { timeout: 30000 });
  const api = async (method, url, body, from = page) => {
    const got = await from.evaluate(async ([m, u, b]) => { const r = await fetch(u, { method: m, headers: { "X-Dossier": "1" }, body: b && JSON.stringify(b) }); return { ok: r.ok, out: await r.json() }; }, [method, url, body]);
    if (!got.ok) throw new Error(got.out.error);
    return got.out;
  };
  const bytes = (url) => page.evaluate(async (u) => [...new Uint8Array(await (await fetch(u)).arrayBuffer())], url).then((b) => Buffer.from(b));
  return { context, worker, base, page, api, bytes, errors, close: () => context.close() };
}
const folder = () => fs.mkdtempSync(path.join(temp, "x-"));

const PERSON = { first_name: "Amina", last_name: "Test", full_name: "Amina Test", email: "amina@example.test", phone: "+213 555 00 00 00", education: [{ title: "Telecoms", place: "Test School" }], city: "Algiers", country: "Algeria", skills: ["Networking", "Python", "Linux"], preferences: { titles: ["Network technician"] } };
const feeds = (on) => async (x) => { const { token, ...s } = await x.api("GET", "/api/settings"); await x.api("PUT", "/api/settings", { ...s, auto: false, feeds: Object.fromEntries(Object.keys(s.feeds).map((k) => [k, on.includes(k)])) }); };

const cases = {
  async "a backup from the program gives the same jobs, scores, letters and resumes"() {
    const python = spawn(process.env.PYTHON || "python", [path.join(ROOT, "tests", "demo.py"), "--port", "0"], { cwd: ROOT, env: { ...process.env, PYTHONUNBUFFERED: "1" } });
    let said = "";
    python.stdout.on("data", (d) => (said += d));
    const x = await open(folder());
    try {
      const there = await until(() => said.match(/http:\/\/[\d.:]+/)?.[0], 30000, "for the program");
      const ask = async (method, url, body) => (await fetch(there + url, { method, headers: { "X-Dossier": "1" }, body: body && JSON.stringify(body) })).json();
      const backup = path.join(temp, "backup.json");
      fs.writeFileSync(backup, JSON.stringify(await ask("GET", "/api/backup")));
      // the way a person does it
      await x.page.goto(x.base + "#/settings");
      const chosen = x.page.waitForEvent("filechooser");
      await x.page.getByRole("button", { name: "Restore a backup" }).click();
      await (await chosen).setFiles(backup);
      await x.page.locator("dialog").getByRole("button", { name: "Restore backup" }).click();
      await x.page.getByText("Backup restored").waitFor();
      // Both score every job afresh and write every letter afresh.
      for (const a of [ask, x.api]) { await a("PUT", "/api/profile", await a("GET", "/api/profile")); await until(async () => !(await a("GET", "/api/state")).rescoring, 60000, "for the scores"); }
      const list = async (a) => (await a("GET", "/api/jobs?folder=all")).jobs.map(({ logo, ...j }) => j);
      const jobs = await list(ask);
      assert(jobs.length > 20);
      assert.deepStrictEqual(await list(x.api), jobs);
      assert.deepStrictEqual(await x.api("GET", "/api/profile"), await ask("GET", "/api/profile"));
      assert.deepStrictEqual(await x.api("GET", "/api/answers"), await ask("GET", "/api/answers"));
      for (const j of jobs.filter((j) => ["inbox", "shortlist"].includes(j.status)).slice(0, 6)) {
        const [a, b] = await Promise.all([ask("POST", `/api/jobs/${j.id}/draft`), x.api("POST", `/api/jobs/${j.id}/draft`)]);
        assert(a.letter.length > 200);
        for (const k of ["letter", "score", "reasons", "match", "claims", "form"]) assert.deepStrictEqual(b[k], a[k], `${k} of job ${j.id}`);
      }
      for (const j of jobs.slice(0, 6)) for (const kind of ["pdf", "docx"]) {
        const mine = await x.bytes(`/resume/${j.id}.${kind}`), theirs = Buffer.from(await (await fetch(`${there}/resume/${j.id}.${kind}`)).arrayBuffer());
        assert(mine.length > 1000 && mine.equals(theirs), `${kind} of job ${j.id}: ${mine.length} and ${theirs.length} bytes`);
      }
      assert.deepStrictEqual(x.errors, []);
    } finally { python.kill(); await x.close(); }
  },

  async "everything is still there after the browser was closed"() {
    const at = folder();
    let x = await open(at);
    await feeds([])(x);
    await x.api("PUT", "/api/profile", PERSON);
    const { id } = await x.api("POST", "/api/jobs", { title: "Network technician", company: "Sample Co", url: "https://careers.sample.test/1", description: "Networking" });
    await x.api("POST", `/api/jobs/${id}/draft`);
    const before = [await x.api("GET", `/api/jobs/${id}`), await x.api("GET", "/api/profile")];
    await x.close();
    x = await open(at);
    try {
      assert.deepStrictEqual([await x.api("GET", `/api/jobs/${id}`), await x.api("GET", "/api/profile")], before);
      await x.api("POST", "/api/wipe", { confirm: "delete everything" });
    } finally { await x.close(); }
    x = await open(at);
    try {
      assert.strictEqual((await x.api("GET", "/api/state")).has_profile, false);
      assert.strictEqual((await x.api("GET", "/api/jobs?folder=all")).jobs.length, 0);
    } finally { await x.close(); }
  },

  async "a search reads the job sites without cookies, and the page answers meanwhile"() {
    const at = folder();
    let x = await open(at);
    try {
      await x.context.addCookies([{ name: "session", value: "secret", domain: "remotive.com", path: "/", secure: true, sameSite: "None" }]);
      await feeds(["remotive", "jobicy", "wwr"])(x);
      await x.api("PUT", "/api/profile", PERSON);
      asked.length = 0;
      await x.api("POST", "/api/fetch");
      let slowest = 0;
      const done = await until(async () => { const began = Date.now(), s = await x.api("GET", "/api/state"); slowest = Math.max(slowest, Date.now() - began); return !s.fetching.running && s; }, 60000, "for the search");
      const row = (n) => done.fetching.results.find((r) => r.name === n);
      assert.deepStrictEqual([row("Remotive").added, row("Jobicy").added], [600, 1], JSON.stringify(done.fetching.results));
      assert(row("We Work Remotely").error, "a site that doesn't answer is named");
      assert(asked.length && asked.every((a) => !a.cookie), "no cookies");
      assert(slowest < 1500, `the page waited ${slowest} ms`);
      const logo = await until(async () => (await x.api("GET", "/api/jobs?folder=all")).jobs.find((j) => j.logo)?.logo, 20000, "for a logo");
      assert((await x.bytes(logo)).equals(pixel));
      await x.close();
      x = await open(at);
      assert((await x.bytes(logo)).equals(pixel), "the logo is kept too");
      console.log(`     the slowest answer during the search took ${slowest} ms`);
    } finally { await x.close(); }
  },

  async "the list of companies is read from GitHub, which sends the engine on to another site"() {
    // A source of its own, so this looks at the engine and the permissions, whatever the program does with the list.
    const added = `

def _listed(want):
    import json
    from .reader import get, job
    return [job("Listed", c["name"], c["name"], c["url"], c["places"][0]) for c in json.loads(get("https://github.com${LIST}"))["companies"]]


FEEDS["listed"] = ("Listed", _listed)
`;
    const read = async (change) => {
      const x = await open(folder(), (at) => { fs.appendFileSync(path.join(at, "engine", "program", "app", "sources.py"), added); change(at); });
      try {
        await x.context.addCookies(["github.com", "release-assets.githubusercontent.com"].map((domain) => ({ name: "session", value: "secret", domain, path: "/", secure: true, sameSite: "None" })));
        await feeds(["listed"])(x);
        await x.api("PUT", "/api/profile", PERSON);
        asked.length = 0;
        await x.api("POST", "/api/fetch");
        const done = await until(async () => { const s = await x.api("GET", "/api/state"); return !s.fetching.running && s; }, 60000, "for the search");
        return { row: done.fetching.results.find((r) => r.name === "Listed"), jobs: (await x.api("GET", "/api/jobs?folder=all")).jobs, asked: asked.filter((a) => [LIST, STORED].includes(a.url)) };
      } finally { await x.close(); }
    };
    const good = await read(() => {});
    assert.strictEqual(good.row.error, "");
    assert.deepStrictEqual(good.jobs.map((j) => [j.company, j.location]), [["Acme Säure", "Remote, EMEA"]]);
    assert(good.asked.some((a) => a.host === "github.com") && good.asked.some((a) => a.host === "release-assets.githubusercontent.com"), "it was sent on");
    assert(good.asked.every((a) => !a.cookie), "no cookies");
    // Each of the two permissions is needed.
    for (const host of ["github.com", "release-assets.githubusercontent.com"]) {
      const without = await read((at) => {
        const file = path.join(at, "manifest.json"), m = JSON.parse(fs.readFileSync(file, "utf8")), left = m.host_permissions.filter((h) => h !== `https://${host}/*`);
        assert.strictEqual(left.length, m.host_permissions.length - 1);
        fs.writeFileSync(file, JSON.stringify({ ...m, host_permissions: left }));
      });
      assert.match(without.row.error, /wasn't allowed to read it/, `without ${host}`);
    }
  },

  async "a practice copy is empty, and leaves the real one alone"() {
    const x = await open(folder());
    try {
      await feeds([])(x);
      await x.api("PUT", "/api/profile", PERSON);
      const { url } = await x.api("POST", "/api/practice"), p = await x.context.newPage();
      await p.goto(new URL(url, x.base).href);
      await p.getByText("Practice copy. It starts empty").waitFor({ timeout: 15000 });
      assert.strictEqual((await x.api("GET", "/api/profile", undefined, p)).full_name, "");
      await x.api("PUT", "/api/profile", { ...PERSON, full_name: "Someone Else" }, p);
      assert.strictEqual((await x.api("GET", "/api/profile")).full_name, "Amina Test");
      await p.getByRole("button", { name: "Close it" }).click();
      await sleep(500);
      await assert.rejects(x.api("GET", "/api/state", undefined, p.isClosed() ? await (async () => { const q = await x.context.newPage(); await q.goto(x.base + "?practice=1"); return q; })() : p), /practice copy is closed/);
      assert.strictEqual((await x.api("GET", "/api/state")).has_profile, true);
    } finally { await x.close(); }
  },

  async "it sleeps when there is nothing to do, and wakes up for a page"() {
    const x = await open(folder(), (at) => {
      const file = path.join(at, "engine", "worker.js"), code = fs.readFileSync(file, "utf8");
      assert(code.includes("IDLE = 3 * 60000") && code.includes("}, 15000);"));
      fs.writeFileSync(file, code.replace("IDLE = 3 * 60000", "IDLE = 4000").replace("}, 15000);", "}, 1000);"));
    });
    try {
      await feeds([])(x);
      await x.api("PUT", "/api/profile", PERSON);
      const popup = x.base.replace("index.html", "popup.html");
      await x.page.goto(popup);
      const awake = () => x.page.evaluate(async () => (await chrome.runtime.getContexts({ contextTypes: ["OFFSCREEN_DOCUMENT"] })).length);
      assert.strictEqual(await awake(), 1);
      await until(async () => !(await awake()), 40000, "for it to sleep");
      assert((await x.page.evaluate(() => chrome.storage.local.get("wake"))).wake > Date.now() + 3600000, "the next search is hours away");
      await sleep(1000);
      assert.strictEqual((await x.api("GET", "/api/profile")).full_name, "Amina Test");
      assert.strictEqual(await awake(), 1);
    } finally { await x.close(); }
  },

  async "a page reloaded without the worker finds it again"() {
    const x = await open(folder());
    try {
      await (await x.context.newCDPSession(x.page)).send("Page.reload", { ignoreCache: true });
      await sleep(500);
      await x.page.waitForFunction(() => navigator.serviceWorker.controller && document.querySelector("#main h1, #main h2"), null, { timeout: 20000 });
      assert.strictEqual((await x.api("GET", "/api/state")).solo, true);
    } finally { await x.close(); }
  },
};

(async () => {
  await new Promise((r) => site.listen(0, "127.0.0.1", r));
  const todo = Object.entries(cases).filter(([n]) => n.includes(process.argv[2] || ""));
  let next = 0, failed = 0;
  await Promise.all(Array.from({ length: Number(process.env.JOBS || 3) }, async () => {
    while (next < todo.length) {
      const [name, run] = todo[next++], began = Date.now();
      try { await run(); console.log(`ok   ${name} (${((Date.now() - began) / 1000).toFixed(1)} s)`); } catch (e) { failed++; console.log(`FAIL ${name}\n     ${e.stack.split("\n").slice(0, 14).join("\n     ")}`); }
    }
  }));
  site.close(); site.closeAllConnections();
  fs.rmSync(temp, { recursive: true, force: true });
  console.log(`\n${todo.length - failed} of ${todo.length} passed`);
  process.exit(failed ? 1 : 0);
})();
