// How much of a real application form gets filled in. Works on saved copies, so nothing is ever typed into a real one.
//   set PLAYWRIGHT=...    node tests\browser\measure_forms.js save list.json folder     opens each form, reads it and keeps a copy
//                         node tests\browser\measure_forms.js fill folder [name filter]  fills in the copies, offline
// list.json: [{id, title, company, url}]. JOBS says how many run side by side (default 6). Made-up person, real extension and server.
"use strict";
const fs = require("fs"), os = require("os"), path = require("path"), net = require("net");
const { spawn } = require("child_process");
const { chromium } = require(process.env.PLAYWRIGHT || "playwright");
const { launch, sleep } = require("./harness");
const ROOT = path.resolve(__dirname, "..", "..");
const FORM_JS = fs.readFileSync(path.join(ROOT, "extension", "form.js"), "utf8");
const PDF = Buffer.from("%PDF-1.4 sample resume for tests\n%%EOF").toString("base64");
const [, , what, ...rest] = process.argv;
const limit = (promise, ms) => Promise.race([promise, sleep(ms).then(() => { throw new Error("too slow"); })]);

async function lanes(items, work) {
  let n = 0;
  await Promise.all(Array.from({ length: Number(process.env.JOBS || 6) }, async () => { while (n < items.length) { const x = items[n++]; await work(x); } }));
}

// The same steps as reach() in background.js, without the extension. Only looks and follows Apply links.
async function find(page, title) {
  for (let hop = 0; hop < 5; hop++) {
    let s, last = -1, same = 0;
    for (let i = 0; i < 30; i++) {
      await page.waitForTimeout(500);
      s = await page.evaluate(`${FORM_JS}; DossierForm.status()`).catch(() => null);
      if (!s) continue;
      same = s.controls === last ? same + 1 : 0; last = s.controls;
      if (s.closed || same >= 4 && (s.submit || s.next || s.way || s.login) || same >= 14) break;
    }
    if (!s) return { state: "unreadable" };
    if (s.closed) return { state: "closed" };
    if ((s.submit || s.next) && (s.resume || (s.contact && !s.login))) return { state: "form", about: await page.evaluate((t) => DossierForm.about(t), title), captcha: s.captcha };
    if (s.login) return { state: "login" };
    if (s.captcha) return { state: "captcha" };
    const way = await page.evaluate("DossierForm.way()");
    if (way?.url) await page.goto(way.url, { waitUntil: "domcontentloaded", timeout: 20000 }).catch(() => {});
    else if (way?.text) {
      await page.evaluate(() => { window.open = (u) => { if (u) location.href = new URL(u, location.href).href; return window; }; });
      await page.evaluate((t) => DossierForm.press(t), way.text).catch(() => {});
      await page.waitForTimeout(1500);
    } else return { state: way?.many ? "several" : "none" };
  }
  return { state: "none" };
}

async function save() {
  const [list, folder] = rest;
  fs.mkdirSync(folder, { recursive: true });
  const browser = await chromium.launch({ channel: "chromium", args: ["--disable-blink-features="] });
  await lanes(JSON.parse(fs.readFileSync(list, "utf8")), async (job) => {
    const meta = path.join(folder, `${job.id}.json`), har = path.join(folder, `${job.id}.har`);
    if (fs.existsSync(meta)) return;
    const context = await browser.newContext({ recordHar: { path: har, content: "embed" }, serviceWorkers: "block" }), page = await context.newPage();
    let out;
    try {
      await page.goto(job.url, { waitUntil: "domcontentloaded", timeout: 25000 });
      out = await limit(find(page, job.title), 60000);
    } catch (e) { out = { state: "failed", detail: e.message.split("\n")[0] }; }
    Object.assign(out, { ...job, first: job.url, url: page.url() });
    await context.close().catch(() => {});
    fs.writeFileSync(meta, JSON.stringify(out));
    if (out.state !== "form") fs.rmSync(har, { force: true });
    console.log(out.state, out.about === false ? "(another job?)" : "", job.company, "|", out.url.slice(0, 110), out.detail || "");
  });
  await browser.close();
}

const freePort = () => new Promise((done) => { const s = net.createServer().listen(0, "127.0.0.1", () => { const { port } = s.address(); s.close(() => done(port)); }); });

async function fill() {
  const [folder, only = ""] = rest;
  const forms = fs.readdirSync(folder).filter((f) => f.endsWith(".json") && f.includes(only)).map((f) => JSON.parse(fs.readFileSync(path.join(folder, f), "utf8"))).filter((f) => f.state === "form");
  await lanes(forms, async (form) => {
    const target = path.join(folder, `${form.id}.filled`);
    if (fs.existsSync(target) && !only) return;
    const port = await freePort(), data = fs.mkdtempSync(path.join(os.tmpdir(), "dossier-data-"));
    const python = spawn(process.env.PYTHON || "python", [path.join(ROOT, "dossier.py"), "--port", String(port), "--data", data, "--no-browser"], { cwd: ROOT, env: { ...process.env, PYTHONDONTWRITEBYTECODE: "1", DOSSIER_BROWSER: "none" } });
    const api = async (method, url, body) => {
      const res = await fetch(`http://127.0.0.1:${port}${url}`, { method, headers: { "X-Dossier": "1", "Content-Type": "application/json" }, body: body && JSON.stringify(body) }), out = await res.json();
      if (!res.ok) throw new Error(`${url}: ${out.error}`);
      return out;
    };
    let browser, out = { id: form.id, company: form.company, url: form.url };
    try {
      for (let i = 0; i < 80 && !(await api("GET", "/api/state").catch(() => null)); i++) await sleep(250);
      await api("PUT", "/api/profile", { first_name: "Amina", last_name: "Test", full_name: "Amina Test", email: "amina@example.test", phone: "+213 555 00 00 00", city: "Algiers", country: "Algeria",
        linkedin: "https://www.linkedin.com/in/example", github: "https://github.com/example", website: "https://example.com", skills: ["networking"],
        facts: { work_in: ["Algeria"], pay: "20000 USD a year", start: "Two weeks after an offer", adult: "Yes" }, languages: [{ name: "English", level: "Fluent" }],
        experience: [{ title: "Network technician", place: "Sample Lab", dates: "2024 to 2026", bullets: ["Set up networks"] }], education: [{ title: "Telecommunications", place: "Sample University", dates: "2023 to 2028" }] });
      await api("PUT", "/api/apply/resume", { name: "Amina-Test.pdf", data: PDF });
      const { token } = await api("GET", "/api/settings");
      browser = await launch({ port, token, others: true, onSubmit: () => {}, har: path.join(folder, `${form.id}.har`) });
      const { id } = await api("POST", "/api/jobs", { title: form.title, company: form.company || "Sample", url: form.first, description: "Networking." });
      await api("POST", `/api/jobs/${id}/approve`, {});
      await api("PUT", "/api/apply/settings", { on: true, others: true, mode: "check" });
      if (process.env.TIMES) await browser.worker.evaluate(() => { const p = page; self.spent = {}; page = async (run, n, ...a) => { const s = Date.now(); try { return await p(run, n, ...a); } finally { const t = (spent[n] ||= [0, 0]); t[0]++; t[1] += Date.now() - s; } }; });
      const began = Date.now();
      await browser.look();
      let item, state;
      for (const end = Date.now() + 100000; Date.now() < end; await sleep(500)) {
        item = (await api("GET", "/api/apply")).items.find((i) => i.job_id === id);
        state = await browser.state();
        if (item && !["queued", "filling"].includes(item.state) && !state.run) break;
      }
      out.seconds = Math.round((Date.now() - began) / 1000);
      if (process.env.TIMES) console.log(form.company, out.seconds, JSON.stringify(await browser.worker.evaluate(() => spent)));
      const run = (state.left || [])[0], page = browser.context.pages().find((p) => /^https:/.test(p.url()));
      Object.assign(out, { state: item?.state, reason: item?.reason, detail: item?.detail, note: run?.note, guesses: run?.guess?.map((g) => g.label) });
      if (page) out.fields = await page.evaluate(`${FORM_JS}; (() => { const f = DossierForm.collect(), v = DossierForm.values(); return f.map((x) => ({ label: x.label.slice(0, 160), type: x.type, required: x.required, options: x.options.length, value: v[x.id] })); })()`);
      if (page && process.env.SHOTS) await page.screenshot({ path: path.join(folder, `${form.id}.png`), fullPage: true }).catch(() => {});
    } catch (e) { out.error = e.message.split("\n")[0]; }
    if (browser) await browser.close().catch(() => {});
    const gone = new Promise((done) => python.once("exit", done));
    python.kill(); await gone;
    fs.rmSync(data, { recursive: true, force: true, maxRetries: 5 });
    fs.writeFileSync(target, JSON.stringify(out));
    const need = (out.fields || []).filter((f) => f.required), have = need.filter((f) => f.value?.length);
    console.log(`${have.length}/${need.length} required, ${out.seconds} s`, form.company, "|", out.reason || out.error || out.state, out.detail || "", out.note || "");
  });
}
({ save, fill })[what]().then(() => process.exit(0));
