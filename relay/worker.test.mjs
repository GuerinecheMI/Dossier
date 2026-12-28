// node --test relay/worker.test.mjs   Workers AI is replaced by a stand-in, so nothing is sent.
import test from "node:test";
import assert from "node:assert/strict";
import relay from "./worker.js";

const CODE = "a-long-made-up-code-123", TASK = { system: "Be brief", prompt: "Say hi", schema: { type: "object", properties: { hi: { type: "string" } } } };
const ask = (body, { code = CODE, method = "POST", path = "/write", env = {} } = {}) => relay.fetch(
  new Request("https://relay.test" + path, { method, headers: { Authorization: "Bearer " + code }, body: method === "POST" ? (typeof body === "string" ? body : JSON.stringify(body)) : undefined }),
  { ACCESS_CODE: CODE, AI: { run: async () => ({ response: { hi: "hello" } }) }, ...env });

test("answers a task, whichever way the model replies", async () => {
  let asked;
  const res = await ask(TASK, { env: { AI: { run: async (...a) => { asked = a; return { response: { hi: "hello" } }; } } } });
  assert.deepEqual(await res.json(), { reply: '{"hi":"hello"}' });
  assert.equal(asked[1].messages[0].content, "Be brief");
  assert.deepEqual(asked[1].response_format.json_schema, TASK.schema);
  const other = await ask(TASK, { env: { AI: { run: async () => ({ choices: [{ message: { content: '{"hi":"yo"}' } }] }) } } });
  assert.deepEqual(await other.json(), { reply: '{"hi":"yo"}' });
});

test("stays closed without the code, or when none is set", async () => {
  assert.equal((await ask(TASK, { code: "wrong" })).status, 401);
  assert.equal((await ask(TASK, { env: { ACCESS_CODE: undefined }, code: "undefined" })).status, 503);
  assert.equal((await ask(TASK, { env: { ACCESS_CODE: "short" }, code: "short" })).status, 503);
});

test("refuses what isn't a task", async () => {
  assert.equal((await ask("{", {})).status, 400);
  assert.equal((await ask({ prompt: "x" })).status, 400);
  assert.equal((await ask({ ...TASK, prompt: "x".repeat(70000) })).status, 413);
  assert.equal((await ask(null, { method: "GET" })).status, 405);
  assert.equal((await ask(TASK, { path: "/" })).status, 404);
});

test("says when the free allowance is gone, and keeps other errors to itself", async () => {
  const fail = (m) => ({ env: { AI: { run: async () => { throw new Error(m); } } } });
  assert.equal((await ask(TASK, fail("you have used up your daily free allocation of 10,000 neurons"))).status, 429);
  const res = await ask(TASK, fail("secret detail"));
  assert.equal(res.status, 502);
  assert.ok(!(await res.text()).includes("secret"));
});
