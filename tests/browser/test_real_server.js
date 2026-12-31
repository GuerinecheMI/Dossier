// The extension against the real Dossier server (python dossier.py), started on a free port with an empty temporary
// data folder, a made-up person and made-up jobs added through the API. The forms are the samples in tests/forms, as in
// test_extension.js; nothing can reach a real employer. Every case has its own server and browser and they run
// side by side.
//   set PLAYWRIGHT=C:\path\to\node_modules\playwright    (then)    node tests\browser\test_real_server.js [name filter]
// PYTHON names the Python to use (default "python"), JOBS how many cases run at once (default 6).
// FULL=1 tries the full extension instead, which has the program inside: python tools/build_extension.py first.
"use strict";
const fs = require("fs"), os = require("os"), path = require("path"), net = require("net"), assert = require("assert");
const { spawn } = require("child_process");
const { launch, sleep } = require("./harness");

const ROOT = path.resolve(__dirname, "..", "..");
const PDF = Buffer.from("%PDF-1.4 sample resume for tests\n%%EOF").toString("base64");
const uuid = (n) => `00000000-0000-4000-8000-${String(n).padStart(12, "0")}`;
const URLS = {
  greenhouse: (n) => `https://job-boards.greenhouse.io/sample-co/jobs/${n}`,
  lever: (n) => `https://jobs.lever.co/sample-co/${uuid(n)}`,
  workable: (n) => `https://apply.workable.com/sample-co/j/F8456F${String(n).padStart(4, "0")}`,
  ashby: (n) => `https://jobs.ashbyhq.com/sample-co/${uuid(n)}`,
};
// What the made-up person answers when Dossier asks.
const REPLIES = [[/why do you want|what would you want/i, "I like networks."], [/sponsorship/i, "No"], [/languages|language skill/i, "Arabic"],
  [/legally authorized|european hours|remotely before|i consent/i, "Yes"], [/years have you worked/i, "2"], [/^level/i, "Junior"], [/hours a week/i, "Up to 20"], [/english level/i, "C1"],
  [/university/i, "Other - School Not Listed"], [/working from/i, "Algiers, Algeria"]];
const reply = (q) => {
  const hit = REPLIES.find(([re]) => re.test(q.question));
  assert(hit, `no reply ready for: ${q.question}`);
  return { question: q.question, answer: q.question.match(/language skill/i) ? "Arabic (ARA)" : hit[1] };
};

const freePort = () => new Promise((done) => {
  const s = net.createServer().listen(0, "127.0.0.1", () => { const { port } = s.address(); s.close(() => done(port === 8765 ? freePort() : port)); });
});

async function until(check, limit, what) {
  for (const end = Date.now() + limit; Date.now() < end; await sleep(250)) {
    const got = await check();
    if (got) return got;
  }
  throw new Error(`Timed out waiting ${what}`);
}

const GOOD = "I like networks that work. I set up networking for a small lab, and your networks need the same care every day.";
// Stands in for the built-in AI. It runs inside the extension.
const AI = String((system, prompt) => {
  if (/sort the fields/.test(system)) return { fields: prompt.split("\n").slice(1).map((l) => ({ n: parseInt(l), asks: /Rufnummer/.test(l) ? "phone" : "none" })) };
  if (/numbered buttons/.test(system)) return { n: parseInt((prompt.match(/^(\d+)\. Count me in$/m) || [0, 0])[1]) };
  return { known: true, answer: "GOOD" };
}).replace('"GOOD"', JSON.stringify(GOOD));

// The full extension: no Python, no port. Dossier is asked from the extension's own page.
async function inside(options) {
  const w = { sent: [], variants: {}, jobs: 0 };
  w.browser = await launch({ port: 0, token: "", full: true, others: options.others, silent: options.silent, ai: options.ai ? AI : "", onSubmit: (d) => w.sent.push(d),
    variantFor: (url) => Object.entries(w.variants).find(([address]) => url.pathname.startsWith(address))?.[1] });
  w.base = `chrome-extension://${w.browser.extensionId}/index.html?`;
  await w.browser.popup.reload(); // so that the worker looks after it
  w.api = async (method, url, body) => {
    const got = await w.browser.popup.evaluate(async ([m, u, b]) => { const r = await fetch(u, { method: m, headers: { "X-Dossier": "1", "Content-Type": "application/json" }, body: b && JSON.stringify(b) }); return { ok: r.ok, status: r.status, out: await r.json() }; }, [method, url, body]);
    assert(got.ok, `${method} ${url}: ${got.status} ${got.out.error}`);
    return got.out;
  };
  w.close = () => w.browser.close();
  return w;
}

async function outside(options) {
  const port = await freePort();
  const data = fs.mkdtempSync(path.join(os.tmpdir(), "dossier-data-"));
  const python = spawn(process.env.PYTHON || "python", [path.join(ROOT, "dossier.py"), "--port", String(port), "--data", data, "--no-browser"],
    { cwd: ROOT, env: { ...process.env, PYTHONDONTWRITEBYTECODE: "1", DOSSIER_BROWSER: "none" } });
  let log = "";
  python.stdout.on("data", (d) => (log += d));
  python.stderr.on("data", (d) => (log += d));
  const api = async (method, url, body) => {
    const res = await fetch(`http://127.0.0.1:${port}${url}`, { method, headers: { "X-Dossier": "1", "Content-Type": "application/json" }, body: body && JSON.stringify(body) });
    const out = await res.json();
    assert(res.ok, `${method} ${url}: ${res.status} ${out.error}`);
    return out;
  };
  const w = { api, base: `http://127.0.0.1:${port}`, sent: [], variants: {}, jobs: 0 };
  w.close = async () => {
    if (w.browser) await w.browser.close().catch(() => {});
    const gone = new Promise((done) => python.once("exit", done));
    python.kill();
    await gone;
    fs.rmSync(data, { recursive: true, force: true });
  };
  try {
    await until(() => api("GET", "/api/state").catch(() => false), 20000, `for Dossier to start: ${log}`);
    const { token } = await api("GET", "/api/settings");
    w.browser = await launch({ port, token, others: options.others, silent: options.silent, ai: options.ai ? AI : "", onSubmit: (d) => w.sent.push(d),
      variantFor: (url) => Object.entries(w.variants).find(([address]) => url.pathname.startsWith(address))?.[1] });
  } catch (e) {
    await w.close();
    throw e;
  }
  return w;
}

async function world({ resume = true, ai = false, others = false, silent = false } = {}) {
  const w = await (process.env.FULL ? inside : outside)({ ai, others, silent }), { api } = w;
  try {
    const { token, ...settings } = await api("GET", "/api/settings");
    await api("PUT", "/api/settings", { ...settings, auto: false, ai: { ...settings.ai, builtin: ai ? "chrome" : "" } }); // before the profile, so no job site is searched
    await api("PUT", "/api/profile", { first_name: "Amina", last_name: "Test", full_name: "Amina Test", email: "amina@example.test",
      phone: "+213 555 00 00 00", city: "Algiers", country: "Algeria", linkedin: "https://www.linkedin.com/in/example", skills: ["networking"], education: [{ title: "Telecoms", place: "Test School" }] });
    if (resume) await api("PUT", "/api/apply/resume", { name: "Amina-Test.pdf", data: PDF });
  } catch (e) {
    await w.close();
    throw e;
  }

  // A job that is Ready to send, shown as the given variant of the sample form.
  w.add = async (ats, variant = "ok") => {
    const n = ++w.jobs;
    const url = URLS[ats](n);
    w.variants[new URL(url).pathname] = variant;
    const { id } = await api("POST", "/api/jobs", { title: `Network technician ${n}`, company: `Sample Co ${n}`, url, description: "Networking." });
    await api("POST", `/api/jobs/${id}/approve`, {});
    return id;
  };
  // A job on a careers site of its own.
  w.site = async (variant, mode = "send", host = "careers.sample.test") => {
    const n = ++w.jobs;
    const { id } = await api("POST", "/api/jobs", { title: variant === "ats" ? "Support engineer" : `Network technician ${n}`, company: `Sample Co ${n}`, url: `https://${host}/${variant}/${n}`, description: "Networking." });
    await api("POST", `/api/jobs/${id}/approve`, {});
    await api("PUT", "/api/apply/settings", { on: true, others: true, mode });
    return id;
  };
  w.on = (on = true) => api("PUT", "/api/apply/settings", { on, pick: false, daily: 10, mode: "send" });
  w.item = async (id) => (await api("GET", "/api/apply")).items.find((i) => i.job_id === id);
  // Look for work and wait until the job is in one of these states and the extension has finished with it.
  w.run = async (id, states, limit = 90000) => {
    await w.browser.look();
    const item = await until(async () => { const i = await w.item(id); return i && states.includes(i.state) && (await w.browser.idle()) && i; }, limit,
      `for ${states}: ${JSON.stringify({ item: await w.item(id), state: await w.browser.state() })}`);
    await sleep(300);
    return item;
  };
  // Answer whatever Dossier asks, and send again, until it's through.
  w.through = async (id) => {
    const asked = [];
    for (let round = 0; round < 4; round++) {
      const item = await w.run(id, ["questions", "applied", "needs_you", "unsure"]);
      if (item.state !== "questions") return { item, asked };
      assert.strictEqual(w.sent.length, 0);
      assert.strictEqual(w.browser.atsTabs().length, 0, "tab closed after questions");
      asked.push(...item.questions);
      await api("POST", `/api/apply/${id}/answers`, { answers: item.questions.map(reply) });
      await until(async () => (await w.item(id)).state === "queued", 5000, "to be queued again");
    }
    throw new Error("Still asking");
  };
  w.latest = async () => (await w.browser.state()).latest || "";
  w.notified = async () => (await w.browser.notes()).length > 0;
  return w;
}

const cases = [];
const test = (name, fn, options) => cases.push({ name, fn, options });

for (const ats of ["greenhouse", "lever", "ashby"]) {
  test(`${ats}: questions, answers, then sent once`, async (w) => {
    await w.on();
    const id = await w.add(ats);
    const { item, asked } = await w.through(id);
    assert.strictEqual(item.state, "applied", JSON.stringify(item));
    assert(asked.length > 0);
    if (ats === "lever") assert(asked.some((q) => q.consent), "the consent box was asked about");
    assert.strictEqual(w.sent.length, 1);
    const s = w.sent[0];
    assert.match((s.resume || s._systemfield_resume).name, /^Amina-Test-CV-Sample-Co.*\.pdf$/, "the resume made for this job, not the uploaded one");
    assert.strictEqual(s.email || s._systemfield_email, "amina@example.test");
    assert.strictEqual((await w.api("GET", `/api/jobs/${id}`)).status, "applied");
    assert.strictEqual(w.browser.atsTabs().length, 0);
  });
}

// The whole path as a person sees it: turned on with the switch, asked by the pop-up, answered there, sent once.
test("in the interface: switch on, the pop-up asks, the answers go out", async (w) => {
  const id = await w.add("greenhouse");
  const page = await w.browser.context.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await w.on(false); // this is about sending in the background
  await page.goto(`${w.base}/#/auto`);
  await page.locator("input[role=switch]").first().click();
  await page.getByRole("button", { name: "Save and carry on" }).click(); // the usual questions, left for later
  await page.getByRole("button", { name: "Carry on without AI" }).click();
  await page.getByRole("button", { name: "Turn on", exact: true }).click();
  await until(async () => (await w.api("GET", "/api/apply")).settings.on, 5000, "for the switch");
  await page.goto(`${w.base}/#/jobs`);
  await w.browser.look();
  const panel = page.locator("#dock .panelbox");
  await panel.waitFor({ timeout: 60000 });
  assert.strictEqual(w.sent.length, 0);
  const asked = [];
  for (let i = 0; i < 20 && (await panel.count()); i++) {
    const text = (await panel.locator(".question .q").innerText()).trim();
    const { answer } = reply({ question: text });
    asked.push(text);
    const option = panel.locator(".opt", { hasText: new RegExp(`^${answer.replace(/[()]/g, "\\$&")}$`) });
    if (await option.count()) await option.first().click();
    else if (await panel.locator("select").count()) await panel.locator("select").selectOption(answer);
    else {
      await panel.locator("textarea, input").first().fill(answer);
      if (await panel.locator("[role=option]").count()) await panel.locator("[role=option]").first().click();
    }
    const last = await panel.getByRole("button", { name: /^Save answer/ }).count();
    await panel.locator("form footer .ink").click();
    if (last) break;
  }
  assert(asked.length > 1, "several questions, one at a time");
  await until(async () => ["queued", "filling", "submitting", "applied"].includes((await w.item(id)).state), 5000, "for the answers to be taken");
  assert.strictEqual((await w.through(id)).item.state, "applied");
  assert.strictEqual(w.sent.length, 1);
  await page.waitForFunction(() => !document.querySelector("#dock .panelbox"), null, { timeout: 70000 });
  assert.deepStrictEqual(errors, []);
});

test("a form doesn't wait for a built-in AI that never answers", async (w) => {
  await w.on();
  const { item } = await w.through(await w.add("greenhouse"));
  assert.strictEqual(item.state, "applied", JSON.stringify(item));
}, { silent: true });

// match answers 409 when it ends the application itself: the person has to hear about it.
async function refused(w, id, reason, words) {
  const item = await w.run(id, ["needs_you"]);
  assert.strictEqual(item.reason, reason, JSON.stringify(item));
  await until(async () => words.test(await w.latest()), 5000, `for the popup to say why, it says: ${await w.latest()}`);
  assert(await w.notified(), "a notification");
  assert.strictEqual(w.sent.length, 0);
  assert.strictEqual(w.browser.atsTabs().length, 1, "tab left open");
}
test("match 409: a field Dossier never fills", async (w) => {
  await w.on();
  await refused(w, await w.add("greenhouse", "secret"), "error", /never fills: Passport number/);
});
test("nothing uploaded: the resume made for the job is attached", async (w) => {
  await w.on();
  const { item } = await w.through(await w.add("greenhouse"));
  assert.strictEqual(item.state, "applied", JSON.stringify(item));
  assert.match(w.sent[0].resume.name, /^Amina-Test-CV-Sample-Co.*\.pdf$/);
  assert(w.sent[0].resume.text.startsWith("%PDF"), "a real PDF");
}, { resume: false });
test("match 409: consent answered No", async (w) => {
  await w.on();
  const id = await w.add("lever");
  const item = await w.run(id, ["questions"]);
  await w.api("POST", `/api/apply/${id}/answers`, { answers: item.questions.map((q) => (q.consent ? { question: q.question, answer: "No" } : reply(q))) });
  await refused(w, id, "error", /You answered No/);
});

// What happens around submit. The questions are answered first, on the same kind of form.
for (const [variant, state, reason, submits] of [["errors", "needs_you", "rejected", 1], ["captcha", "needs_you", "captcha", 1],
  ["silent", "unsure", "", 1], ["closed", "needs_you", "closed", 0]]) {
  test(`lever: ${variant}`, async (w) => {
    await w.on();
    const { item } = await w.through(await w.add("lever", variant));
    assert.deepStrictEqual([item.state, item.reason || ""], [state, reason], JSON.stringify(item));
    assert.strictEqual(w.sent.length, submits);
    assert.strictEqual(w.browser.atsTabs().length, 1, "tab left open");
    assert(await w.notified());
  });
}

test("turned off while filling: nothing is pressed, nothing to report", async (w) => {
  await w.on();
  const id = await w.add("greenhouse");
  await w.browser.look();
  await until(async () => (await w.item(id))?.state === "filling", 10000, "for filling");
  await w.on(false);
  await until(() => w.browser.idle(), 60000, "for the extension to stop");
  await sleep(500);
  assert.strictEqual((await w.item(id)).state, "queued");
  assert.strictEqual(w.sent.length, 0);
  assert.strictEqual(w.browser.atsTabs().length, 0);
  assert(!(await w.notified()), "no notification");
});

test("the worker is stopped while filling: needs_you", async (w) => {
  await w.on();
  const id = await w.add("greenhouse");
  await w.browser.look();
  await until(async () => (await w.item(id))?.state === "filling" && w.browser.atsTabs().length, 10000, "for filling");
  await sleep(1500);
  const session = await w.browser.context.newCDPSession(w.browser.popup);
  await session.send("ServiceWorker.enable");
  await session.send("ServiceWorker.stopAllWorkers");
  await sleep(1000);
  const item = await w.run(id, ["needs_you"]);
  assert.strictEqual(item.reason, "error");
  assert(/stopped the extension/.test(item.detail), item.detail);
  assert.strictEqual(w.sent.length, 0);
});

test("two ready jobs go one after the other", async (w) => {
  await w.on();
  const first = await w.add("lever", "closed"), second = await w.add("ashby", "closed");
  await w.run(first, ["needs_you"]);
  await w.run(second, ["needs_you"]);
  assert.strictEqual(w.browser.atsTabs().length, 2);
});

// ---------- the AI, and sites of their own ----------
const wide = { ai: true, others: true };
const answerDraft = async (w, id) => {
  const item = await w.run(id, ["questions", "needs_you", "unsure", "applied"]);
  assert.strictEqual(item.state, "questions", JSON.stringify(item));
  assert.deepStrictEqual(item.questions.map((q) => q.draft), [GOOD], "the draft comes with the question");
  assert.strictEqual(w.sent.length, 0, "nothing goes out before the person has seen it");
  await w.api("POST", `/api/apply/${id}/answers`, { answers: [{ question: item.questions[0].question, answer: item.questions[0].draft }] });
};
for (const variant of ["ok", "popup", "odd"]) {
  test(`own site: ${variant}: finds the form, drafts the answer, sends once`, async (w) => {
    const id = await w.site(variant);
    await answerDraft(w, id);
    const item = await w.run(id, ["applied", "needs_you", "unsure", "questions"]);
    assert.strictEqual(item.state, "applied", JSON.stringify(item));
    assert.strictEqual(w.sent.length, 1);
    const s = w.sent[0];
    assert.deepStrictEqual([s.a1, s.a2, s.email, s.why, s.hp], ["Amina", "Test", "amina@example.test", GOOD, ""]);
    if (variant === "odd") assert.strictEqual(s.a4, "+213 555 00 00 00");
    assert.match(s.cv.name, /^Amina-Test-CV/);
    assert.strictEqual(item.url, `https://careers.sample.test/${variant}/1/apply`);
    assert.strictEqual(w.browser.atsTabs().length, 0);
  }, wide);
}
test("own site: captcha: fills in the rest, hands over, and notices when the person sends it", async (w) => {
  const id = await w.site("captcha");
  await answerDraft(w, id);
  const item = await w.run(id, ["needs_you", "applied", "unsure"]);
  assert.deepStrictEqual([item.state, item.reason, w.sent.length], ["needs_you", "captcha", 0], JSON.stringify(item));
  assert(await w.notified());
  const [tab] = w.browser.atsTabs();
  assert.strictEqual(await tab.locator("#why").inputValue(), GOOD);
  // The person solves it and presses submit.
  await tab.evaluate(() => { document.getElementById("box").remove(); document.querySelector("form button").disabled = false; });
  await tab.locator("form button").click();
  await until(async () => (await w.item(id)).state === "applied", 20000, "for the application to be marked as sent");
  assert.strictEqual(w.sent.length, 1);
  assert.strictEqual((await w.api("GET", `/api/jobs/${id}`)).status, "applied");
}, wide);
for (const [variant, reason, tabs] of [["account", "login", 1], ["several", "no_form", 0], ["none", "no_form", 0], ["linkedin", "no_form", 0], ["wrongjob", "error", 0]]) {
  test(`own site: ${variant}: left to the person`, async (w) => {
    const item = await w.run(await w.site(variant), ["needs_you", "applied", "unsure", "questions"]);
    assert.deepStrictEqual([item.state, item.reason], ["needs_you", reason], JSON.stringify(item));
    assert.strictEqual(w.sent.length, 0);
    assert.strictEqual(w.browser.atsTabs().length, tabs, "tabs left open");
    assert(await w.notified());
  }, wide);
}
test("own site: leads to Lever", async (w) => {
  w.variants[`/sample-co/${uuid(77)}`] = "ok";
  const id = await w.site("ats");
  const { item } = await w.through(id);
  assert.strictEqual(item.state, "applied", JSON.stringify(item));
  assert.match(item.url, /^https:\/\/jobs\.lever\.co\/.*77\/apply$/);
}, { others: true });
test("own site: not opened without the browser's permission", async (w) => {
  await w.site("ok");
  await w.browser.look();
  await sleep(3000);
  assert.deepStrictEqual([(await w.api("GET", "/api/apply")).items.length, w.browser.atsTabs().length], [0, 0]);
});
test("workable: words inside pictures, drawn options, a dropdown that can't be typed in", async (w) => {
  await w.on();
  const { item, asked } = await w.through(await w.add("workable"));
  assert.deepStrictEqual(asked.map((q) => [q.question, q.options]), [["How many hours a week are you free?", ["Up to 20", "Up to 40"]], ["Your English level", ["B1", "B2", "C1"]]]);
  assert.strictEqual(item.state, "applied", JSON.stringify(item));
  const s = w.sent[0];
  assert.deepStrictEqual([w.sent.length, s.firstname, s.lastname, s.hours, s.level], [1, "Amina", "Test", "Up to 20", "C1"]);
  assert.match(s.resume.name, /^Amina-Test-CV/);
});
// ---------- components, steps, schools and past jobs ----------
const PAST = { street: "1 Sample Street", postcode: "16000",
  experience: [{ title: "Lab assistant", place: "Sample Labs", dates: "Sep 2025 to Present" }, { title: "Technician", place: "Example Telecom", dates: "Jul 2024 to Sep 2024" }],
  education: [{ title: "BSc in Computer Science", place: "University of Example", dates: "2021 to 2024" }] };
const past = async (w) => { const { api } = w, now = await api("GET", "/api/profile"); await api("PUT", "/api/profile", { ...now, ...PAST }); };
const PARTS = "careers.components.test";
const filledIn = (s) => {
  assert.deepStrictEqual([s.first, s.last, s.email, s.phone, s.street, s.zip, s.country, s.trap], ["Amina", "Test", "amina@example.test", "+213 555 00 00 00", "1 Sample Street", "16000", "Algeria", undefined]);
  assert.match(s.cv, /^Amina-Test-CV/);
  assert.deepStrictEqual([s.company0, s.title0, s.from0m, s.from0y, s.now0], ["Sample Labs", "Lab assistant", "September", "2025", true]);
  assert.deepStrictEqual([s.company1, s.title1, s.from1m, s.from1y, s.to1m, s.to1y, s.now1], ["Example Telecom", "Technician", "July", "2024", "September", "2024", undefined]);
  assert.deepStrictEqual([s.place0, s.place1], [undefined, undefined], "where a past job was isn't where the person lives");
  assert.deepStrictEqual([s.school, s.degree, s.study, s.grad], ["University of Example", "Bachelor's Degree", "Computer Science", "2024"]);
};
for (const [variant, team] of [["ok", "Networks"], ["search", "Night shift"]]) {
  test(`components: ${variant}: two steps, past jobs and a school, sent once with everything in its place`, async (w) => {
    await past(w);
    const id = await w.site(variant, "send", PARTS);
    const asked = await w.run(id, ["questions", "needs_you", "unsure", "applied"]);
    assert.deepStrictEqual((asked.questions || []).map((q) => [q.question, q.options.length]), [["Team", variant === "ok" ? 2 : 0]], JSON.stringify(asked));
    await w.api("POST", `/api/apply/${id}/answers`, { answers: [{ question: "Team", answer: team }] });
    const item = await w.run(id, ["questions", "needs_you", "unsure", "applied"]);
    assert.strictEqual(item.state, "applied", JSON.stringify(item));
    assert.strictEqual(w.sent.length, 1);
    filledIn(w.sent[0]);
    assert.strictEqual(w.sent[0].team, team);
  }, { others: true });
}
test("components: the site says the person already applied", async (w) => {
  const item = await w.run(await w.site("already", "send", PARTS), ["needs_you", "unsure", "applied", "questions"]);
  assert.match(item.detail, /already applied/, JSON.stringify(item));
  assert.strictEqual(w.sent.length, 0);
}, { others: true });
test("components: a form in a frame of the same site", async (w) => {
  const item = await w.run(await w.site("framed", "send", PARTS), ["needs_you", "unsure", "applied", "questions"]);
  assert.strictEqual(item.state, "applied", JSON.stringify(item));
  assert.deepStrictEqual([w.sent.length, w.sent[0].email], [1, "amina@example.test"]);
}, { others: true });
test("check mode: the next step of a form is filled in when the person gets there", async (w) => {
  await past(w);
  const id = await w.site("ok", "check", PARTS);
  await w.run(id, ["needs_you"]);
  const [tab] = w.browser.atsTabs();
  assert.strictEqual(await tab.locator("x-field[name=first] input").inputValue(), "Amina");
  assert.strictEqual(w.sent.length, 0);
  await tab.locator("#next button").click();
  await until(async () => { await w.browser.look(); return (await tab.locator("x-field[name=company1] input").inputValue()) === "Example Telecom"; }, 20000, "for the second step to be filled in");
  await until(async () => /1 field needs you/.test(await tab.locator(".bar .say").innerText()), 20000, "for the bar to name what is left");
  await tab.locator("#tb").click();
  await tab.locator("li", { hasText: "Networks" }).click();
  await tab.locator("#send button").click();
  await until(async () => { await w.browser.look(); return (await w.item(id)).state === "applied"; }, 30000, "for it to be marked as sent");
  filledIn(w.sent[0]);
}, { others: true });
test("check mode: a dropdown that was filled in isn't listed as missing", async (w) => {
  const id = await w.add("greenhouse");
  await w.api("PUT", "/api/apply/settings", { on: true, mode: "check" });
  await w.run(id, ["needs_you"]);
  const [tab] = w.browser.atsTabs(), { left } = await w.browser.state();
  assert.match(await tab.locator("#country").locator("xpath=ancestor::*[contains(@class,'select__control')]").innerText(), /\+213/);
  assert(left[0].open.length > 0 && !left[0].open.some((f) => /^(Country|Location)/.test(f.label)), JSON.stringify(left[0].open));
  assert.strictEqual(w.sent.length, 0);
});
test("check mode: forms open filled in, the person sends each one and goes to the next", async (w) => {
  const first = await w.site("ok", "check"), second = await w.site("popup", "check");
  await w.browser.popup.evaluate(() => chrome.storage.session.set({ front: true }));
  await w.run(first, ["needs_you"]);
  await w.run(second, ["needs_you"]);
  assert.deepStrictEqual([(await w.item(first)).reason, (await w.item(second)).reason, w.sent.length], ["check", "check", 0]);
  const at = (v) => w.browser.atsTabs().find((p) => p.url().includes(`/${v}/`));
  const one = at("ok"), two = at("popup");
  assert.strictEqual(await one.evaluate(() => document.visibilityState), "visible", "the first form is in front");
  assert.strictEqual(await one.locator("#a1").inputValue(), "Amina");
  assert.match(await one.locator("#why").evaluate((e) => e.style.outline), /255, 90, 31/, "what is missing is marked");
  assert.match(await one.locator(".bar .say").innerText(), /1 field needs you/);
  await one.locator("#why").fill("Because I like networks.");
  await one.locator("form button[type=submit]").click();
  await until(async () => (await w.item(first)).state === "applied", 20000, "for the first to be marked as sent");
  await one.locator(".bar .say", { hasText: "Sent" }).waitFor({ timeout: 10000 });
  assert.strictEqual(w.sent.length, 1);
  await one.getByRole("button", { name: "Next form" }).click();
  await until(() => two.evaluate(() => document.visibilityState === "visible"), 5000, "for the next form to come up");
  // The person types something and has the page filled in again: their words stay.
  await two.locator("#a1").fill("Mina");
  await two.getByRole("button", { name: "Fill this page" }).click();
  await sleep(2500);
  assert.strictEqual(await two.locator("#a1").inputValue(), "Mina");
  await two.close();
  await until(async () => (await w.item(second)).state === "unsure", 40000, "for the closed form to be a question");
  assert.strictEqual(w.sent.length, 1);
}, { others: true });
test("check mode: a site that wants an account stays open with a word about it", async (w) => {
  const id = await w.site("account", "check");
  const item = await w.run(id, ["needs_you"]);
  assert.strictEqual(item.reason, "check");
  assert.match(await w.browser.atsTabs()[0].locator(".bar .say").innerText(), /account first/);
}, { others: true });
test("check mode: the person signs in and opens the form, and it gets filled in there", async (w) => {
  const id = await w.site("gate", "check");
  await w.run(id, ["needs_you"]);
  const [listing] = w.browser.atsTabs();
  assert.match(await listing.locator(".bar .say").innerText(), /account first/);
  await listing.bringToFront(); // as when a person clicks there
  await listing.locator("#gate button").click();
  await listing.locator("#in").click();
  await until(() => w.browser.atsTabs().find((p) => /\/apply$/.test(p.url())), 10000, "for the form's own tab");
  const form = w.browser.atsTabs().find((p) => /\/apply$/.test(p.url()));
  await until(async () => (await form.locator("#a1").inputValue()) === "Amina", 45000, "for the form to be filled in");
  await form.locator(".bar .say", { hasText: "1 field needs you" }).waitFor({ timeout: 10000 });
  assert.strictEqual(w.sent.length, 0, "nothing is sent by itself");
  await form.locator("#why").fill("Because I like networks.");
  await form.locator("form button[type=submit]").click();
  await until(async () => (await w.item(id)).state === "applied", 40000, "for the application to be marked as sent");
}, { others: true });
test("own site: a listing that repeats its Apply link next to other jobs", async (w) => {
  const item = await w.run(await w.site("twice", "check"), ["needs_you"]);
  assert.strictEqual(item.reason, "check");
  assert.match(w.browser.atsTabs()[0].url(), /\/twice\/\d+\/apply$/);
}, { others: true });
// ---------- the card on a job's page, in the person's own tab ----------
const visit = async (w, url) => { const page = await w.browser.context.newPage(); await page.goto(url); return page; };
const everyJob = async (w) => (await w.api("GET", "/api/jobs?folder=all")).jobs;
const items = async (w) => (await w.api("GET", "/api/apply")).items;
test("job page: the card offers to apply, and the form is filled in there", async (w) => {
  await w.api("PUT", "/api/apply/settings", { on: false, mode: "check" });
  const page = await visit(w, URLS.greenhouse(901)), card = page.locator(".card");
  await card.waitFor({ timeout: 15000 });
  assert.match(await card.innerText(), /Application form found\. Match \d+ of 100/);
  assert.strictEqual((await everyJob(w)).length, 0, "nothing is kept yet");
  if (process.env.SHOTS) await page.screenshot({ path: path.join(process.env.SHOTS, "card.png") });
  await page.evaluate(() => { globalThis.moves = 0; new MutationObserver((l) => { for (const m of l) for (const n of m.addedNodes) if (n.shadowRoot?.querySelector(".ring")) globalThis.moves++; }).observe(document.documentElement, { childList: true }); });
  await card.getByRole("button", { name: "Apply for me" }).click();
  if (process.env.SHOTS) { await page.locator(".ring").waitFor({ state: "attached", timeout: 20000 }); await sleep(2500); await page.screenshot({ path: path.join(process.env.SHOTS, "pointer.png") }); }
  await page.locator(".bar .say").waitFor({ timeout: 90000 });
  if (process.env.SHOTS) await page.screenshot({ path: path.join(process.env.SHOTS, "ready.png") });
  assert.strictEqual(await card.count(), 0, "the card made way for the bar");
  assert.strictEqual(await page.evaluate(() => globalThis.moves), 1, "the pointer was there");
  assert.strictEqual(await page.locator(".ring").count(), 0, "and is gone");
  assert.strictEqual(await page.locator("#first_name").inputValue(), "Amina");
  const [item] = await items(w);
  assert.deepStrictEqual([item.state, item.reason, w.sent.length, w.browser.atsTabs().length], ["needs_you", "check", 0, 1]);
});
test("job page: Save job, and Not now stays away", async (w) => {
  const page = await visit(w, URLS.ashby(902)), card = page.locator(".card");
  await card.getByRole("button", { name: "Save job" }).click({ timeout: 15000 });
  await card.getByText("Saved to your Shortlist.").waitFor({ timeout: 5000 });
  assert.strictEqual((await everyJob(w)).length, 1);
  await card.getByRole("button", { name: "Not now" }).click();
  await page.reload();
  await sleep(7000);
  assert.strictEqual(await card.count(), 0);
});
test("job page: Stop leaves the form to the person", async (w) => {
  await w.api("PUT", "/api/apply/settings", { on: false, mode: "check" });
  const page = await visit(w, URLS.greenhouse(903)), card = page.locator(".card");
  await card.getByRole("button", { name: "Apply for me" }).click({ timeout: 15000 });
  await card.getByRole("button", { name: "Stop" }).click({ timeout: 20000 });
  await page.locator(".bar .say", { hasText: "You stopped it" }).waitFor({ timeout: 20000 });
  assert.strictEqual(w.sent.length, 0);
});
test("job page: sent from there when Dossier sends, and the tab stays", async (w) => {
  await w.on();
  const page = await visit(w, URLS.greenhouse(904)), card = page.locator(".card");
  await card.getByRole("button", { name: "Apply for me" }).click({ timeout: 15000 });
  await card.getByText("Answer them in Dossier").waitFor({ timeout: 90000 });
  const [item] = await items(w);
  await w.api("POST", `/api/apply/${item.job_id}/answers`, { answers: item.questions.map(reply) });
  await page.reload();
  await card.waitFor({ timeout: 15000 });
  await w.browser.popup.evaluate(() => chrome.storage.session.get()); // the queue may be quicker than the person
  const { item: done } = await w.through(item.job_id);
  assert.strictEqual(done.state, "applied", JSON.stringify(done));
  assert.strictEqual(w.sent.length, 1);
  assert(!page.isClosed());
});
test("job page: starts by itself where that is on", async (w) => {
  await w.api("PUT", "/api/apply/settings", { on: false, mode: "check", spot: "auto", min_score: 0 });
  const page = await visit(w, URLS.lever(905)), card = page.locator(".card");
  await card.getByText(/Starting in \d seconds/).waitFor({ timeout: 15000 });
  await page.locator(".bar .say").waitFor({ timeout: 90000 });
  assert.strictEqual(w.sent.length, 0);
});
test("job page: a careers site of its own, from its Apply button to the form", async (w) => {
  await w.api("PUT", "/api/apply/settings", { on: false, mode: "check", spot: "auto", min_score: 0 });
  const page = await visit(w, "https://careers.sample.test/popup/906?from=jobs"), card = page.locator(".card");
  await card.waitFor({ timeout: 15000 });
  assert.doesNotMatch(await card.innerText(), /Starting in/, "never by itself on an unknown site");
  await card.getByRole("button", { name: "Apply for me" }).click();
  await page.waitForURL(/\/apply$/, { timeout: 40000 });
  await page.locator(".bar .say").waitFor({ timeout: 60000 });
  assert.strictEqual(await page.locator("#a1").inputValue(), "Amina");
  // On to another job in the same tab: the first one's form isn't filled in there, and the new job gets its own card.
  await page.goto("https://careers.sample.test/twice/907?from=jobs");
  await card.getByText("Network technician 907").waitFor({ timeout: 15000 });
  assert.strictEqual(await page.locator(".bar").count(), 0, "the bar belongs to the other job");
  await page.goto("https://careers.sample.test/popup/908");
  await card.getByText("Network technician 908").waitFor({ timeout: 15000 });
}, { others: true });
test("job page: no card on other pages", async (w) => {
  for (const url of ["https://careers.sample.test/none/908?from=jobs", "https://careers.sample.test/several/910?from=jobs", "https://jobs.lever.co/sample-co"]) {
    const page = await visit(w, url);
    await sleep(7000);
    assert.strictEqual(await page.locator(".card").count(), 0, url);
    await page.close();
  }
}, { others: true });
if (!process.env.FULL) test("one-click pairing", async (w) => {
  const page = await w.browser.context.newPage();
  await w.browser.popup.evaluate(() => chrome.storage.local.remove("token"));
  const { token } = await w.api("GET", "/api/settings");
  await page.goto(w.base);
  const say = (m) => page.evaluate((x) => new Promise((done) => { addEventListener("message", (e) => e.data.dossier === (x.dossier === "pair" ? "paired" : "extension") && done(e.data)); postMessage(x, location.origin); setTimeout(() => done(null), 5000); }), m);
  assert.strictEqual((await say({ dossier: "hello" })).paired, false);
  assert.deepStrictEqual(await say({ dossier: "pair", token: "wrong" }), { dossier: "paired", ok: false });
  assert.deepStrictEqual(await say({ dossier: "pair", token }), { dossier: "paired", ok: true });
  assert.strictEqual((await say({ dossier: "hello" })).paired, true);
});

(async () => {
  const todo = cases.filter((c) => c.name.includes(process.argv[2] || ""));
  let next = 0, failed = 0;
  const lane = async () => {
    while (next < todo.length) {
      const c = todo[next++];
      const began = Date.now();
      let w;
      try {
        w = await world(c.options);
        await c.fn(w);
        console.log(`ok   ${c.name} (${((Date.now() - began) / 1000).toFixed(1)} s)`);
      } catch (e) {
        failed++;
        console.log(`FAIL ${c.name}\n     ${e.message.split("\n").slice(0, 12).join("\n     ")}`);
      } finally {
        if (w) await w.close();
      }
    }
  };
  await Promise.all(Array.from({ length: Number(process.env.JOBS || 6) }, lane));
  console.log(`\n${todo.length - failed} of ${todo.length} passed`);
  process.exit(failed ? 1 : 0);
})();
