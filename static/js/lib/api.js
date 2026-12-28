/* One place that talks to the server, so an extension can swap it later. */
export class Trouble extends Error { constructor(message, code) { super(message); this.code = code; } }

export async function api(method, path, body) {
  let res, data = null;
  try {
    res = await fetch(path, { method, headers: { "X-Dossier": "1", "Content-Type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body) });
  } catch {
    dispatchEvent(new Event("dossier:gone"));
    throw new Trouble("Dossier isn't running", 0);
  }
  dispatchEvent(new Event("dossier:here"));
  try { data = await res.json(); } catch { /* not JSON */ }
  if (!res.ok || data === null) throw new Trouble(data?.error || "That didn't work. Try again", res.status);
  return data;
}
export const get = (path) => api("GET", path);
export const post = (path, body = {}) => api("POST", path, body);
export const put = (path, body) => api("PUT", path, body);
