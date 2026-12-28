/* Ctrl+K: every job and every command, one box. */
import { $$, h, icon, later, swap } from "../lib/dom.js";
import { get } from "../lib/api.js";
import { STAGES, title } from "../lib/format.js";
import { go } from "../lib/router.js";
import { line, logo } from "./job-bits.js";

let open;
export function palette(commands) {
  if (open) return open.close();
  let items = [], at = 0, turn = 0, jobs = [];
  const input = h("input", { type: "text", role: "combobox", "aria-expanded": "true", "aria-controls": "found", "aria-label": "Search or jump to", placeholder: "Job, company or command", autocomplete: "off", spellcheck: "false" });
  const list = h("div", { id: "found", class: "scroll", role: "listbox", "aria-label": "Results" });
  const d = open = h("dialog", { class: "palette", "aria-label": "Search or jump to" }, h("div", { class: "line" }, icon("search", 22), input, h("kbd", {}, "Esc")), list);
  const run = (i) => { const it = items[i]; if (!it) return; d.close(); it.onclick(); };
  const pick = (i) => { at = i; $$("[role=option]", list).forEach((x, n) => { const on = n === i; x.setAttribute("aria-selected", String(on)); if (on) { input.setAttribute("aria-activedescendant", x.id); x.scrollIntoView({ block: "nearest" }); } }); };
  const draw = () => {
    const q = input.value.trim().toLowerCase();
    const hit = commands.filter((c) => !q || q.split(/\s+/).every((w) => c.label.toLowerCase().includes(w)));
    items = [...jobs.map((j) => ({ job: j, group: "Jobs", onclick: () => go(["inbox", "skipped"].includes(j.status) ? `jobs/${j.blocked && j.status === "inbox" ? "closed" : j.status}/${j.id}` : `job/${j.id}`) })), ...hit];
    let group;
    swap(list, items.length ? items.flatMap((it, i) => [it.group !== group && h("h3", { role: "presentation" }, (group = it.group)),
      h("div", { id: "hit" + i, role: "option", "aria-selected": "false", onpointermove: () => at !== i && pick(i), onclick: () => run(i) }, it.job ? [logo(it.job, 32), h("span", { class: "what" }, h("span", { class: "t cut", dir: "auto" }, title(it.job)), h("span", { class: "s cut" }, line(it.job))), h("span", { class: "quiet" }, it.job.blocked && it.job.status === "inbox" ? "Not open to you" : STAGES[it.job.status])] : [icon(it.icon), h("span", {}, it.label)])]) : h("p", { class: "quiet none" }, "Nothing matches. Try fewer or shorter words."));
    pick(0);
  };
  const look = later(async () => {
    const mine = ++turn, q = input.value.trim();
    try { const found = q.length > 1 ? (await get(`/api/jobs?folder=all&limit=12&q=${encodeURIComponent(q)}`)).jobs : []; if (mine === turn) { jobs = found; draw(); } } catch { /* shown elsewhere */ }
  }, 130);
  input.addEventListener("input", () => { draw(); look(); });
  input.addEventListener("keydown", (e) => {
    const move = { ArrowDown: 1, ArrowUp: -1 }[e.key];
    if (move && items.length) { e.preventDefault(); pick((at + move + items.length) % items.length); }
    if (e.key === "Enter") { e.preventDefault(); run(at); }
  });
  d.addEventListener("click", (e) => e.target === d && d.close());
  d.addEventListener("close", () => { d.remove(); open = null; });
  document.body.append(d);
  d.showModal();
  input.focus();
  draw();
}
