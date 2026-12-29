// Loads the extension in Playwright's Chromium and runs it against the made-up forms in tests/forms, served at the real
// Greenhouse, Lever and Ashby addresses, with a small fake Dossier. Every other request is refused and no other host
// name resolves, so nothing can reach a real employer. Needs Node and a playwright package with its Chromium:
//   set PLAYWRIGHT=C:\path\to\node_modules\playwright    (then)    node tests\browser\test_extension.js [name filter]
// HEADED=1 shows the window (off screen). The cases run 6 at a time (JOBS=1 for one by one), about three minutes in all.
// test_real_server.js runs the same forms against the real server.
"use strict";
const http = require("http"), assert = require("assert");
const { launch, sleep } = require("./harness");
const PDF = Buffer.from("%PDF-1.4 sample resume for tests\n%%EOF").toString("base64");
const URLS = {
  greenhouse: (v) => `https://job-boards.greenhouse.io/sample-co/jobs/${v}`,
  lever: (v) => `https://jobs.lever.co/sample-co/${v}/apply`,
  ashby: (v) => `https://jobs.ashbyhq.com/sample-co/${v}/application`,
};

// ---------- a fake Dossier that follows docs/auto-apply.md ----------
const ANSWERS = [
  [/^first name/i, "Amina"], [/^last name/i, "Test"], [/^(full |legal )?name/i, "Amina Test"], [/^email/i, "amina@example.test"],
  [/^phone/i, "+213 555 00 00 00"], [/^country/i, "Algeria"], [/location|working from/i, "Algiers, Algeria"],
  [/linkedin/i, "https://www.linkedin.com/in/example"], [/why do you want|what would you want/i, "I like networks.\nI have set up a few."],
  [/sponsorship/i, "No"], [/languages|language skill/i, ["Arabic", "English", "Arabic (ARA)", "English (ENG)"]],
  [/legally authorized|european hours|remotely before/i, "Yes"], [/years have you worked/i, "2"], [/level/i, "Junior"],
  [/university/i, "Other - School Not Listed"], [/^github/i, "https://github.com/example"],
];
const server = { token: "test-token", jobs: 0 };
function reset(options = {}) {
  Object.assign(server, { queue: [], log: [], fields: [], results: [], questions: [], sent: [], submitting: 0, consent: false, noResume: false, refuse: false, slowMatch: 0, stop: "" }, options);
}
function plan(fields) {
  const values = {}, files = {}, questions = [];
  for (const f of fields) {
    if (f.type === "file") { if (/resume|cv/i.test(f.label)) files[f.id] = "resume"; continue; }
    if (/i consent|i agree/i.test(f.label)) {
      if (server.consent && /consent/i.test(f.label)) values[f.id] = "Yes";
      else if (f.required) questions.push({ question: f.label, type: f.type, options: ["Yes", "No"], multiple: false, consent: true });
      continue;
    }
    const hit = ANSWERS.find(([re]) => re.test(f.label));
    if (hit) {
      let v = hit[1];
      if (Array.isArray(v)) v = v.filter((x) => f.options.includes(x));
      values[f.id] = v;
    } else if (f.required) questions.push({ question: f.label, type: f.type, options: f.options, multiple: f.multiple, consent: false });
  }
  return { values, files, questions };
}
const api = http.createServer(async (req, res) => {
  let raw = "";
  for await (const chunk of req) raw += chunk;
  const reply = (code, body) => { res.writeHead(code, { "Content-Type": "application/json" }); res.end(JSON.stringify(body)); };
  if (req.headers["x-dossier-token"] !== server.token) return reply(401, { error: "Wrong pairing code" });
  if (req.url === "/api/ext/jobs") return reply(200, { jobs: [] });
  const body = raw ? JSON.parse(raw) : {};
  if (req.url === "/api/ext/match") { // the manual "Fill this form" route
    return reply(200, { values: Object.fromEntries(body.fields.filter((f) => /email/i.test(f.label)).map((f) => [f.id, "amina@example.test"])), unknown: [] });
  }
  const route = req.url.replace("/api/ext/apply/", "");
  if (route === "next") {
    const task = server.queue.shift();
    server.active = task;
    return reply(200, task ? { task } : { task: null, why: "empty" });
  }
  if (!server.active || body.run !== server.active.run) return reply(409, { error: "Old run" });
  server.log.push(route);
  if (route === "match") {
    await sleep(server.slowMatch);
    server.fields.push(...body.fields);
    if (server.stop) return reply(409, { error: server.stop });
    const out = plan(body.fields);
    server.questions.push(...out.questions);
    return reply(200, out);
  }
  if (route === "file") return server.noResume ? reply(404, { error: "No resume" }) : reply(200, { name: "Amina-Test.pdf", type: "application/pdf", data: PDF });
  if (route === "submitting") {
    if (server.refuse) return reply(409, { error: "Auto-apply was turned off" });
    if (server.submitting++) return reply(409, { error: "Already given" });
    return reply(200, { ok: true });
  }
  if (route === "result") { server.results.push(body); return reply(200, {}); }
  reply(404, { error: "Not found" });
});

// ---------- the browser ----------
let browser, context, popup, extensionId;
async function start() {
  await new Promise((r) => api.listen(0, "127.0.0.1", r));
  browser = await launch({ port: api.address().port, token: server.token, onSubmit: (data) => { server.sent.push(data); server.log.push("SUBMIT"); } });
  ({ context, popup, extensionId } = browser);
}

const look = () => browser.look();
const atsTabs = () => browser.atsTabs();
async function until(check, limit = 90000, what = "") {
  for (const end = Date.now() + limit; Date.now() < end; await sleep(200)) {
    const got = await check();
    if (got) return got;
  }
  throw new Error(`Timed out waiting ${what}: ${JSON.stringify({ log: server.log, results: server.results, state: await popup.evaluate(() => chrome.storage.session.get()) })}`);
}
const idle = () => browser.idle();

async function run(url, during) {
  const id = ++server.jobs;
  server.queue.push({ job_id: id, run: `run-${id}`, url, title: "Sample job", company: "Sample Co" });
  await look();
  await until(() => server.log.length || server.results.length || !server.queue.length, 10000, "for the task to be taken");
  if (during) await during();
  await until(async () => !server.queue.length && (await idle()) && (server.results.length || server.questions.length || server.refuse || server.stop), 90000, "for the run to end");
  await sleep(300);
}

async function expectResult(result, reason, { submits, open }) {
  assert.strictEqual(server.results.length, 1, `results: ${JSON.stringify(server.results)}`);
  const r = server.results[0];
  assert.deepStrictEqual([r.result, r.reason || ""], [result, reason], JSON.stringify(r));
  assert.strictEqual(server.sent.length, submits, "number of submits");
  assert.strictEqual(atsTabs().length, open ? 1 : 0, "tab left open");
  return r;
}
const submittedInOrder = () => {
  assert.strictEqual(server.log.filter((x) => x === "submitting").length, 1);
  assert(server.log.indexOf("submitting") < server.log.indexOf("SUBMIT"), server.log.join(" "));
};

// ---------- the cases ----------
const cases = [];
const test = (name, fn, options) => cases.push({ name, fn, options });

test("greenhouse: fills everything, leaves traps alone, sends once", async () => {
  let visibility;
  await run(URLS.greenhouse("ok"), async () => { const tab = await until(() => atsTabs()[0]); visibility = await tab.evaluate(() => document.visibilityState).catch(() => "?"); });
  console.log(`     the form tab was ${visibility}`);
  await expectResult("applied", "", { submits: 1, open: false });
  submittedInOrder();
  const s = server.sent[0];
  assert.strictEqual(s.first_name, "Amina");
  assert.strictEqual(s.email, "amina@example.test");
  assert.strictEqual(s.country, "Algeria +213");
  assert.strictEqual(s["candidate-location"], "Algiers, Algiers, Algeria");
  assert.strictEqual(s.question_2, "I like networks.\nI have set up a few.");
  assert.strictEqual(s.question_3, "No");
  assert.deepStrictEqual(s.question_4, ["Arabic", "English"]);
  assert.strictEqual(s.resume.name, "Amina-Test.pdf");
  assert.strictEqual(s.resume.text.slice(0, 4), "%PDF");
  assert.strictEqual(s.cover_letter, null);
  assert.deepStrictEqual([s.gender, s.news, s.website, s.github, s.fax, s.nick], ["", false, "", "", "", ""]);
  const labels = server.fields.map((f) => f.label);
  assert(!labels.some((l) => /website|github|fax|nickname|search/i.test(l)), labels.join(" | "));
  const by = Object.fromEntries(server.fields.map((f) => [f.label, f]));
  assert.deepStrictEqual([by.Country.type, by.Country.required, by.Country.options.length], ["combobox", true, 3]);
  assert.deepStrictEqual([by["Resume/CV"].type, by["Resume/CV"].required, by["Cover Letter"].required], ["file", true, false]);
  assert.deepStrictEqual([by["Which languages do you work in?"].type, by["Which languages do you work in?"].required], ["checkboxes", true]);
  assert.strictEqual(by["LinkedIn Profile"].required, false);
  const notes = await popup.evaluate(() => chrome.notifications.getAll());
  assert(Object.keys(notes).length >= 1, "a notification");
});

test("lever: resume parser overwrite, location suggestions, radios, select, consent with a saved yes", async () => {
  await run(URLS.lever("ok"));
  await expectResult("applied", "", { submits: 1, open: false });
  submittedInOrder();
  const s = server.sent[0];
  assert.strictEqual(s.name, "Amina Test");
  assert.strictEqual(s.location, "Algiers, Algiers, DZA");
  assert(s.selectedLocation.includes("Algiers, Algiers, DZA"));
  assert.strictEqual(s.resume.name, "Amina-Test.pdf");
  assert.deepStrictEqual(s["cards[a][field0]"], ["Arabic (ARA)", "English (ENG)"]);
  assert.strictEqual(s["cards[b][field0]"], "Yes");
  assert.strictEqual(s["cards[c][field0]"], "Other");
  assert.strictEqual(s["consent[store]"], "on");
  assert.strictEqual(s.hp_url, "");
  assert(!server.fields.some((f) => /leave this empty/i.test(f.label)));
}, { consent: true });

test("lever: a two-step form", async () => {
  await run(URLS.lever("steps"));
  await expectResult("applied", "", { submits: 1, open: false });
  assert.strictEqual(server.sent[0]["cards[b][field0]"], "Yes");
  assert.strictEqual(server.sent[0].name, "Amina Test");
}, { consent: true });

test("ashby: yes/no buttons, follow-up question, autofill box left alone", async () => {
  await run(URLS.ashby("ok"));
  await expectResult("applied", "", { submits: 1, open: false });
  submittedInOrder();
  const s = server.sent[0];
  assert.strictEqual(s._systemfield_name, "Amina Test");
  assert.strictEqual(s._systemfield_location, "Algiers, Algeria");
  assert.strictEqual(s._systemfield_resume.name, "Amina-Test.pdf");
  assert.deepStrictEqual([s.relocate, s.sponsor, s.remote, s.years_remote, s.seniority], ["Yes", "No", "Yes", "2", "Junior"]);
  assert.strictEqual(s.autofill, 0);
  assert(!server.fields.some((f) => /autofill/i.test(f.label)), "autofill input reported");
  assert(server.fields.find((f) => f.label === "Will you need visa sponsorship?").required);
  assert(server.fields.find((f) => f.type === "file" && f.label === "Resume"), "the upload is called what the page calls it");
});

test("lever: a consent box with no answer is a question, not ticked", async () => {
  await run(URLS.lever("ok"));
  assert.strictEqual(server.questions.length, 1);
  assert(server.questions[0].consent);
  assert.strictEqual(server.results.length + server.sent.length + server.submitting, 0);
  assert.strictEqual(atsTabs().length, 0);
});

test("greenhouse: an extra required question stops it", async () => {
  await run(URLS.greenhouse("extra"));
  assert.deepStrictEqual(server.questions.map((q) => q.question), ["What is your notice period in weeks?"]);
  assert.strictEqual(server.results.length + server.sent.length + server.submitting, 0);
  assert.strictEqual(atsTabs().length, 0);
});

for (const [ats, wanted] of [["greenhouse", /already applied/], ["lever", /Phone field/], ["ashby", /possible spam/]]) {
  test(`${ats}: errors after submit are rejected, with their text`, async () => {
    await run(URLS[ats]("errors"));
    const r = await expectResult("needs_you", "rejected", { submits: 1, open: true });
    assert(wanted.test(r.detail), r.detail);
  }, { consent: true });
}
for (const ats of ["greenhouse", "lever"]) {
  test(`${ats}: a captcha challenge after submit`, async () => {
    await run(URLS[ats]("captcha"));
    await expectResult("needs_you", "captcha", { submits: 1, open: true });
  }, { consent: true });
}
test("greenhouse: a captcha box before submit is never pressed past", async () => {
  await run(URLS.greenhouse("captchafirst"));
  await expectResult("needs_you", "captcha", { submits: 0, open: true });
  assert.strictEqual(server.submitting, 0);
});
test("greenhouse: an emailed security code", async () => {
  await run(URLS.greenhouse("code"));
  await expectResult("needs_you", "code", { submits: 1, open: true });
});
for (const [ats, variant, reason] of [["greenhouse", "closed", "closed"], ["lever", "closed", "closed"], ["ashby", "closed", "closed"],
  ["greenhouse", "login", "login"], ["greenhouse", "noform", "no_form"]]) {
  test(`${ats}: ${variant}`, async () => {
    await run(URLS[ats](variant));
    await expectResult("needs_you", reason, { submits: 0, open: true });
  });
}
for (const ats of ["greenhouse", "lever", "ashby"]) {
  test(`${ats}: a slow confirmation still counts`, async () => {
    await run(URLS[ats]("slow"));
    await expectResult("applied", "", { submits: 1, open: false });
  }, { consent: true });
}
test("greenhouse: nothing happens after submit: unsure, one click", async () => {
  await run(URLS.greenhouse("silent"));
  await expectResult("unsure", "", { submits: 1, open: true });
});
test("greenhouse: the page leaves for another site after submit: unsure", async () => {
  await run(URLS.greenhouse("away"));
  await expectResult("unsure", "error", { submits: 1, open: true });
});
test("an address outside the allowlist is never opened", async () => {
  await run("https://example.com/jobs/1");
  await expectResult("needs_you", "error", { submits: 0, open: false });
});
test("turned off before submit: nothing is pressed", async () => {
  await run(URLS.greenhouse("ok"));
  assert.strictEqual(server.sent.length + server.results.length, 0);
  assert.strictEqual(atsTabs().length, 0);
}, { refuse: true });
test("greenhouse: a form the browser would refuse is not sent", async () => {
  await run(URLS.greenhouse("invalid"));
  const r = await expectResult("needs_you", "error", { submits: 0, open: true });
  assert(/LinkedIn/.test(r.detail), r.detail);
  assert.strictEqual(server.submitting, 0);
});
test("match refuses with a reason: the person is told, the tab stays", async () => {
  await run(URLS.greenhouse("ok"));
  await until(async () => (await popup.evaluate(() => chrome.storage.session.get("latest"))).latest?.includes("card number"), 10000);
  assert.strictEqual(server.results.length + server.sent.length + server.submitting, 0);
  assert.strictEqual(atsTabs().length, 1);
  assert(Object.keys(await popup.evaluate(() => chrome.notifications.getAll())).includes(`dossier-run-${server.jobs}`));
}, { stop: "The form asks for something Dossier never fills: card number" });
test("match says the run is over: dropped silently", async () => {
  await run(URLS.greenhouse("ok"));
  assert.strictEqual(server.results.length + server.sent.length + server.submitting, 0);
  assert.strictEqual(atsTabs().length, 0);
  assert(!Object.keys(await popup.evaluate(() => chrome.notifications.getAll())).includes(`dossier-run-${server.jobs}`));
}, { stop: "This run is over" });
// Things the site says or does that must not be misread.
for (const [variant, result, reason, submits, open, why] of [
  ["toast", "applied", "", 1, false, "a confirmation in an alert box is a confirmation, not an error"],
  ["progress", "applied", "", 1, false, "an alert that says it is being sent is not an error"],
  ["outage", "unsure", "error", 1, true, "something went wrong: it may have arrived"],
  ["failed", "unsure", "", 1, true, "thanks, but it could not be submitted"],
  ["back", "unsure", "", 1, true, "the same form at a new address, with its old words of thanks"],
  ["moved", "needs_you", "error", 0, true, "the address leads to a different job"],
  ["disabled", "needs_you", "error", 0, true, "a greyed out submit button"],
  ["wakes", "applied", "", 1, false, "a submit button that wakes up late"],
  ["shift", "needs_you", "error", 0, true, "fields that change places while it is being filled"],
  ["quietupload", "applied", "", 1, false, "an upload that shows late, on a bar that was turning before, is waited for"],
  ["notice", "applied", "", 1, false, "a heading that starts with Processing"],
  ["phone", "applied", "", 1, false, "a phone number rewritten the national way"],
  ["places", "applied", "", 1, false, "a town with the city in its address comes first"],
  ["twoplaces", "needs_you", "error", 0, true, "two cities with the same name"],
  ["preticked", "applied", "", 1, false, "an optional box ticked by the page"],
]) {
  test(`greenhouse: ${variant}: ${why}`, async () => {
    await run(URLS.greenhouse(variant));
    const r = await expectResult(result, reason, { submits, open });
    assert.strictEqual(server.submitting, submits, "permission asked for a submit that was never pressed");
    if (variant === "places") assert.strictEqual(server.sent[0]["candidate-location"], "Algiers, Algiers, Algeria");
    if (variant === "preticked") assert.strictEqual(server.sent[0].news, false);
    if (variant === "moved") assert(!server.log.includes("match") && /different job/.test(r.detail), r.detail);
    if (variant === "outage") assert(/went wrong/.test(r.detail), r.detail);
  });
}
test("greenhouse: the embedded form's address", async () => {
  await run("https://job-boards.greenhouse.io/embed/job_app?for=sample-co&token=123");
  await expectResult("applied", "", { submits: 1, open: false });
});
test("greenhouse: consent: the question holds the whole text", async () => {
  await run(URLS.greenhouse("consent"));
  const asked = server.questions.map((q) => q.question);
  assert.deepStrictEqual(asked.slice(0, 2), ["Sample Co may keep my details for ten years. I agree", "Sample Co may sell my details. I agree"]);
  assert(asked[2].endsWith("The end."), `cut at ${asked[2].length}`);
  assert.strictEqual(server.results.length + server.sent.length + server.submitting, 0);
});
test("ashby: classes: yes/no buttons that show the choice by class only", async () => {
  await run(URLS.ashby("classes"));
  await expectResult("applied", "", { submits: 1, open: false });
  assert.deepStrictEqual([server.sent[0].relocate, server.sent[0].sponsor], ["Yes", "No"]);
});
test("ashby: ownwords: a confirmation in the company's own words", async () => {
  await run(URLS.ashby("ownwords"));
  await expectResult("applied", "", { submits: 1, open: false });
});
test("ashby: blocked: the form is replaced by a refusal", async () => {
  await run(URLS.ashby("blocked"));
  const r = await expectResult("needs_you", "rejected", { submits: 1, open: true });
  assert(/two jobs a month/.test(r.detail), r.detail);
});
test("lever: invalid: a form the browser would refuse, with a plain button", async () => {
  await run(URLS.lever("invalid"));
  await expectResult("needs_you", "error", { submits: 0, open: true });
  assert.strictEqual(server.submitting, 0);
}, { consent: true });
test("lever: continue: a Next button that really sends: unsure, never a second try", async () => {
  await run(URLS.lever("continue"));
  await expectResult("unsure", "error", { submits: 1, open: true });
}, { consent: true });
test("lever: byhand: the person presses submit while it is being filled: unsure", async () => {
  await run(URLS.lever("byhand"), async () => { await until(() => server.log.includes("match")); await atsTabs()[0].evaluate(() => document.getElementById("btn-submit").click()); });
  await expectResult("unsure", "error", { submits: 1, open: true });
}, { consent: true, slowMatch: 2500 });
test("no resume", async () => {
  await run(URLS.greenhouse("ok"));
  await expectResult("needs_you", "no_resume", { submits: 0, open: true });
}, { noResume: true });
test("the person closes the tab while it is being filled", async () => {
  await run(URLS.greenhouse("ok"), async () => { await until(() => server.log.includes("match")); await atsTabs()[0].close(); });
  await expectResult("needs_you", "tab_closed", { submits: 0, open: false });
}, { slowMatch: 1500 });

async function stopWorker() {
  const session = await context.newCDPSession(popup);
  await session.send("ServiceWorker.enable");
  await session.send("ServiceWorker.stopAllWorkers");
  await session.detach();
  await sleep(1000);
}
test("the worker is stopped while filling: needs_you, nothing sent", async () => {
  await run(URLS.greenhouse("ok"), async () => { await until(() => server.log.includes("match")); await stopWorker(); await look(); });
  await expectResult("needs_you", "error", { submits: 0, open: true });
  assert(/stopped the extension/.test(server.results[0].detail), server.results[0].detail);
}, { slowMatch: 3000 });
test("the worker is stopped after submit: unsure, never pressed again", async () => {
  await run(URLS.greenhouse("silent"), async () => { await until(() => server.log.includes("SUBMIT")); await stopWorker(); await look(); });
  await sleep(2000);
  await expectResult("unsure", "error", { submits: 1, open: true });
});

test("popup: shows auto-apply state; Fill this form still works", async () => {
  const tab = await context.newPage();
  await tab.goto(URLS.lever("ok"));
  const view = await context.newPage();
  await view.goto(`chrome-extension://${extensionId}/popup.html`);
  await view.locator("#fill").waitFor();
  await until(async () => /Nothing waiting/.test(await view.locator("#state").innerText()), 10000, "for the state");
  // The popup is a tab here, so point it at the form the way the toolbar popup would be.
  await view.evaluate(async () => {
    const [form] = await chrome.tabs.query({ url: "https://jobs.lever.co/*" });
    chrome.tabs.query = async () => [form];
  });
  await view.locator("#fill").click();
  await until(async () => /^Filled 1 of/.test(await view.locator("#msg").innerText()), 10000, "for Fill this form");
  assert.strictEqual(await tab.locator("[name=email]").inputValue(), "amina@example.test");
  assert.strictEqual(server.sent.length, 0);
  assert((await view.evaluate(() => chrome.alarms.get("poll"))).periodInMinutes === 0.5);
  await view.close();
  await tab.close();
});

// The cases are independent, so they're shared out between JOBS processes, each with its own port, browser and
// temp folder. JOBS=1 runs them one after another.
function inParallel(jobs) {
  const { spawn } = require("child_process");
  let failed = 0, passed = 0, total = 0;
  return Promise.all(Array.from({ length: jobs }, (_, i) => new Promise((done) => {
    const child = spawn(process.execPath, [__filename, ...process.argv.slice(2)], { env: { ...process.env, SHARD: `${i}/${jobs}` } });
    let out = "";
    child.stdout.on("data", (d) => (out += d));
    child.stderr.on("data", (d) => (out += d));
    child.on("close", (code) => {
      const sum = out.match(/(\d+) of (\d+) passed/);
      if (sum) { passed += Number(sum[1]); total += Number(sum[2]); }
      if (code || !sum) failed++;
      process.stdout.write(out.replace(/\n\d+ of \d+ passed\n/, ""));
      done();
    });
  }))).then(() => {
    console.log(`\n${passed} of ${total} passed`);
    process.exit(failed ? 1 : 0);
  });
}

(async () => {
  const jobs = Number(process.env.JOBS || 6);
  if (!process.env.SHARD && !process.argv[2] && jobs > 1) return inParallel(jobs);
  const [shard, shards] = (process.env.SHARD || "0/1").split("/").map(Number);
  await start();
  let failed = 0, ran = 0;
  for (const c of cases.filter((x, i) => i % shards === shard && x.name.includes(process.argv[2] || ""))) {
    reset(c.options);
    ran++;
    const began = Date.now();
    try {
      await c.fn();
      console.log(`ok   ${c.name} (${((Date.now() - began) / 1000).toFixed(1)} s)`);
    } catch (e) {
      failed++;
      console.log(`FAIL ${c.name}\n     ${e.message.split("\n").slice(0, 12).join("\n     ")}`);
    }
    server.queue = [];
    await until(idle, 90000, "for the worker to finish").catch(() => {});
    for (const p of atsTabs()) await p.close().catch(() => {});
  }
  console.log(`\n${ran - failed} of ${ran} passed`);
  await browser.close();
  api.close();
  process.exit(failed ? 1 : 0);
})();
