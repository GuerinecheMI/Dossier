/* The page nobody sees (chrome.offscreen) in the full extension. It holds the program (worker.js) and the downloaded AI model (ai/local.js). */
import { working } from "../ai/local.js";

const worker = new Worker(new URL("worker.js", import.meta.url), { type: "module" });
worker.onmessage = async ({ data }) => {
  if (data.failed) return setTimeout(() => window.close(), 3000); // the next request starts it afresh
  if (!data.rest || working()) return;
  await chrome.runtime.sendMessage({ type: "rest", ...data.rest }).catch(() => {});
  window.close();
};
