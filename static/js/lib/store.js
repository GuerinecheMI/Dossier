/* What every screen shares: counts, the running search, auto-apply. Read again every so often, sooner while something runs. */
import { get, put } from "./api.js";

export const state = { counts: {}, fetching: { running: false, results: [], step: "", finished_at: "" }, has_profile: true, open_questions: 0, ai: false, apply: null };
const listeners = new Set();
export const subscribe = (fn) => { listeners.add(fn); return () => listeners.delete(fn); };
let timer, was = false, scoring = false;

export async function refresh() {
  Object.assign(state, await get("/api/state"));
  const ended = was && !state.fetching.running;
  was = state.fetching.running;
  for (const fn of listeners) fn(state);
  const scored = scoring && !state.rescoring;
  scoring = !!state.rescoring;
  if (scored) dispatchEvent(new Event("dossier:rescored"));
  if (ended) dispatchEvent(new Event("dossier:searched"));
  return state;
}
export async function poll() {
  clearTimeout(timer);
  try { await refresh(); } catch { /* the notice about a stopped server is already up */ }
  timer = setTimeout(poll, state.fetching.running || state.rescoring ? 1000 : state.apply?.on ? 5000 : document.hidden ? 60000 : 20000);
}
document.addEventListener("visibilitychange", () => { if (!document.hidden) poll(); });
export const stopPolling = () => clearTimeout(timer);

let mine;
export const profile = async (fresh) => (mine = !fresh && mine ? mine : await get("/api/profile"));
export const saveProfile = async (p) => (mine = await put("/api/profile", p));
export const forgetProfile = () => { mine = null; };
