/* A relay for one person: Dossier sends a writing task, Cloudflare's Workers AI answers it.
   It runs on that person's own Cloudflare account, keeps nothing and logs nothing. How to set it up: relay/README.md. */

const MODEL = "@cf/meta/llama-3.3-70b-instruct-fp8-fast"; // answers in JSON, and is on the free plan
const MOST = { body: 60000, system: 12000, prompt: 40000, schema: 12000, out: 3000 };

const say = (status, data) => new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json", "Cache-Control": "no-store" } });
const refuse = (status, error) => say(status, { error });

// Compares digests, so the time it takes says nothing about how much of a wrong code was right.
async function same(a, b) {
  const [x, y] = await Promise.all([a, b].map(async (t) => new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(t)))));
  return x.reduce((d, v, i) => d | (v ^ y[i]), 0) === 0;
}

const text = (v, most) => typeof v === "string" && v.length > 0 && v.length <= most;

export default {
  async fetch(request, env) {
    if (new URL(request.url).pathname !== "/write") return refuse(404, "This is a Dossier relay. There is nothing to see here");
    if (request.method !== "POST") return refuse(405, "Use POST");
    // Without a code anyone who finds the address could use up the owner's allowance, so it stays closed.
    if (!env.ACCESS_CODE || env.ACCESS_CODE.length < 16) return refuse(503, "Set ACCESS_CODE on the relay first, at least 16 characters");
    if (!(await same(request.headers.get("Authorization") || "", "Bearer " + env.ACCESS_CODE))) return refuse(401, "Wrong access code");

    const raw = await request.text();
    if (raw.length > MOST.body) return refuse(413, "Too long");
    let task;
    try { task = JSON.parse(raw); } catch { return refuse(400, "Not JSON"); }
    if (!text(task?.system, MOST.system) || !text(task.prompt, MOST.prompt) || task.schema?.type !== "object" || JSON.stringify(task.schema).length > MOST.schema)
      return refuse(400, "Expected system, prompt and schema");

    try {
      const out = await env.AI.run(env.MODEL || MODEL, {
        messages: [{ role: "system", content: task.system }, { role: "user", content: task.prompt }],
        response_format: { type: "json_schema", json_schema: task.schema }, max_tokens: MOST.out, temperature: 0.3,
      });
      // Older models answer in "response", newer ones the way OpenAI does.
      const reply = out?.response ?? out?.choices?.[0]?.message?.content;
      if (reply == null || reply === "") return refuse(502, "The model gave no answer");
      return say(200, { reply: typeof reply === "string" ? reply : JSON.stringify(reply) });
    } catch (e) {
      const why = String(e?.message || e);
      if (/neurons|allocation|quota|limit/i.test(why)) return refuse(429, "Today's free allowance is used up. It starts again at 00:00 UTC");
      return refuse(502, "The model couldn't do this one");
    }
  },
};
