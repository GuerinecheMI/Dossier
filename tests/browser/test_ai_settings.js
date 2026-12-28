// The optional AIs in Settings, with the real server and the real extension: choosing one, downloading a model (a tiny one with random
// weights, tests/models/tiny.gguf), pausing, asking it, and removing it. And the relay (relay/worker.js) with a stand-in for Cloudflare's AI.
//   PLAYWRIGHT=/path/to/node_modules/playwright node tests/browser/test_ai_settings.js
// FULL=1 tries the full extension, after python tools/build_extension.py.
"use strict";
const fs = require("fs"), os = require("os"), path = require("path"), http = require("http"), net = require("net"), assert = require("assert");
const { spawn } = require("child_process");
const { launch, sleep } = require("./harness");

const ROOT = path.resolve(__dirname, "..", "..");
const TINY = fs.readFileSync(path.join(ROOT, "tests", "models", "tiny.gguf"));
const freePort = () => new Promise((done) => { const s = net.createServer().listen(0, "127.0.0.1", () => { const { port } = s.address(); s.close(() => done(port)); }); });
const listen = (fn) => new Promise((done) => { const s = http.createServer(fn).listen(0, "127.0.0.1", () => done(s)); });
const CODE = "a-long-made-up-code-123";

(async () => {
  // Hands out the model slowly, so there is time to press Pause.
  const ranges = [];
  let slow = true;
  const files = await listen(async (req, res) => {
    const from = parseInt((req.headers.range || "bytes=0-").slice(6));
    ranges.push(from);
    res.writeHead(req.headers.range ? 206 : 200, { "Access-Control-Allow-Origin": "*", "Content-Length": TINY.length - from });
    for (let at = from; at < TINY.length && !res.destroyed; at += 4096) { res.write(TINY.subarray(at, at + 4096)); if (slow) await sleep(250); }
    res.end();
  });
  const { default: worker } = await import("../../relay/worker.js");
  const relay = await listen(async (req, res) => {
    let body = "";
    for await (const part of req) body += part;
    const out = await worker.fetch(new Request("http://relay.test" + req.url, { method: req.method, headers: { Authorization: req.headers.authorization || "" }, body }),
      { ACCESS_CODE: CODE, AI: { run: async () => ({ response: { word: "ready" } }) } });
    res.writeHead(out.status, Object.fromEntries(out.headers));
    res.end(await out.text());
  });
  const port = await freePort(), data = fs.mkdtempSync(path.join(os.tmpdir(), "dossier-data-"));
  const full = !!process.env.FULL, python = full ? null : spawn(process.env.PYTHON || "python", [path.join(ROOT, "dossier.py"), "--port", String(port), "--data", data, "--no-browser"], { cwd: ROOT, env: { ...process.env, PYTHONDONTWRITEBYTECODE: "1", DOSSIER_BROWSER: "none" } });
  let base = `http://127.0.0.1:${port}`;
  let api = async (method, url, body) => (await fetch(base + url, { method, headers: { "X-Dossier": "1", "Content-Type": "application/json" }, body: body && JSON.stringify(body) })).json();
  const gone = new Promise((done) => (python ? python.once("exit", done) : done()));
  const slowest = setTimeout(() => { console.error("FAIL took over 90 seconds"); python?.kill(); process.exit(1); }, 90000);
  let browser;
  const models = { url: `http://127.0.0.1:${files.address().port}/tiny.gguf`, size: TINY.length };
  try {
    if (full) {
      browser = await launch({ port: 0, token: "", full, models });
      await browser.popup.reload();
      base = `chrome-extension://${browser.extensionId}/index.html?`;
      api = (method, url, body) => browser.popup.evaluate(async ([m, u, b]) => (await fetch(u, { method: m, headers: { "X-Dossier": "1" }, body: b && JSON.stringify(b) })).json(), [method, url, body]);
    }
    for (let i = 0; i < 80; i++) { try { await api("GET", "/api/state"); break; } catch { await sleep(250); } }
    await api("PUT", "/api/settings", { ...(await api("GET", "/api/settings")), auto: false }); // before the profile, so no job site is searched
    await api("PUT", "/api/profile", { full_name: "Lina Benali", first_name: "Lina", last_name: "Benali", email: "lina@example.com" });
    const { token } = await api("GET", "/api/settings");
    browser ||= await launch({ port, token, models });
    const page = await browser.context.newPage();
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await page.goto(base + "/#/settings");
    const inBrowser = page.getByLabel("AI in this browser"), writer = page.getByLabel("Who writes answers");
    await inBrowser.waitFor();

    assert.strictEqual(await inBrowser.inputValue(), "", "no AI until the person picks one");
    assert.strictEqual(await writer.inputValue(), "");
    console.log("ok   off by default");

    await inBrowser.selectOption("model");
    await page.getByRole("button", { name: "Download Qwen3.5 2B" }).click();
    await page.waitForFunction(() => document.querySelector("progress")?.value > 0, null, { timeout: 20000 });
    await page.getByRole("button", { name: "Pause" }).click({ timeout: 20000 });
    const on = page.getByRole("button", { name: "Carry on with Qwen3.5 2B" });
    await on.waitFor({ timeout: 20000 });
    slow = false;
    await on.click();
    await page.getByText("Qwen3.5 2B is on this computer").waitFor({ timeout: 30000 });
    assert(ranges.length === 2 && ranges[1] > 0, `carried on where it was: ${ranges}`);
    console.log("ok   the model is downloaded, paused and carried on from byte", ranges[1]);

    const asked = await browser.worker.evaluate(() => DossierAI.model("ask", { task: { system: "Reply with the word asked for.", prompt: "The word is: ready",
      schema: { type: "object", properties: { pick: { type: "string", enum: ["red", "blue"] }, n: { type: "integer", minimum: 1, maximum: 9 } }, required: ["pick", "n"], additionalProperties: false } } }));
    const got = JSON.parse(asked);
    assert(["red", "blue"].includes(got.pick) && got.n >= 1 && got.n <= 9, asked);
    console.log("ok   it runs in the extension and answers in the shape asked for:", asked);

    await page.getByRole("button", { name: "Try it" }).click();
    await page.locator(".toast").filter({ hasText: /The model answer/ }).waitFor({ timeout: 60000 });
    console.log("ok   Dossier's page reaches it too:", await page.locator(".toast span").last().innerText());

    await page.getByRole("button", { name: "Remove it" }).click();
    await page.getByRole("button", { name: "Remove model" }).click();
    await page.getByRole("button", { name: "Download Qwen3.5 2B" }).waitFor();
    assert.strictEqual(await browser.worker.evaluate(() => DossierModels.here()), null);
    console.log("ok   removed from the disk");

    await inBrowser.selectOption("");
    await writer.selectOption("relay");
    await page.getByLabel("Relay address").fill(`http://127.0.0.1:${relay.address().port}/some/path`);
    await page.getByLabel("Access code").click();
    await page.waitForFunction(() => !document.querySelector("[data-key=relay]").value.includes("/some"));
    for (const [code, says] of [["not-the-right-code-000", /didn't accept the access code/], [CODE, /Your relay answers\. You're set/]]) {
      await page.getByLabel("Access code").fill(code);
      await page.getByRole("button", { name: "Save code" }).click();
      await page.getByText("Code saved").last().waitFor();
      await page.getByRole("button", { name: "Try it" }).click();
      await page.locator(".toast").filter({ hasText: says }).waitFor({ timeout: 20000 });
    }
    assert.strictEqual((await api("GET", "/api/state")).writes, "relay");
    assert(!JSON.stringify([await api("GET", "/api/settings"), await api("GET", "/api/backup")]).includes(CODE), "the code is never shown or backed up");
    console.log("ok   the relay: a wrong code is refused, the right one answers");
    assert.deepStrictEqual(errors, []);
  } finally {
    await browser?.close().catch(() => {});
    clearTimeout(slowest);
    python?.kill();
    await gone;
    files.close(); relay.close();
    fs.rmSync(data, { recursive: true, force: true });
  }
})().then(() => process.exit(0), (e) => { console.error("FAIL", e); process.exit(1); });
