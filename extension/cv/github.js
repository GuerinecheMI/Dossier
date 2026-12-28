/* A public GitHub profile, from GitHub's own API. No sign-in and no key: 60 questions an hour for each internet address,
   and one profile takes three. */
import { place, split, web } from "./read.js";

const API = "https://api.github.com/", RAW = "https://raw.githubusercontent.com/";
const NOT_SKILLS = new Set(["Makefile", "CMake", "Batchfile", "Roff", "Procfile", "M4", "Rich Text Format", "Mustache", "Nix"]);
/* The name in "lina-b", "@lina-b" or "https://github.com/lina-b/tool". "" when there is none. */
export function login(text) {
  const t = (text || "").trim(), m = /github\.com\/([^/?#\s]+)/i.exec(t), name = (m ? m[1] : t).replace(/^@/, "");
  return /^[a-z\d](?:-?[a-z\d]){0,38}$/i.test(name) && !/^(orgs|settings|topics|search|features|marketplace|explore|login|join|about|pricing|notifications|pulls|issues|sponsors|new|dashboard|apps|collections|trending|codespaces)$/i.test(name) ? name : "";
}
async function ask(path, who) {
  let res;
  try { res = await fetch(API + path, { headers: { Accept: "application/vnd.github+json" }, credentials: "omit", referrerPolicy: "no-referrer" }); } catch { throw new Error("GitHub didn't answer. Check your internet connection"); }
  if (res.status === 404) throw new Error(`GitHub has nobody called ${who}`);
  if (res.status === 403 || res.status === 429) throw new Error("GitHub only answers so many questions an hour. Try again later");
  if (!res.ok) throw new Error(`GitHub had a problem (${res.status}). Try again later`);
  return res.json();
}
/* The first real sentence of a README: no title, badges, pictures, lists or code. */
export function opening(md) {
  const text = md.replace(/<!--[\s\S]*?-->/g, "").replace(/```[\s\S]*?(```|$)/g, "").replace(/<[^>]+>/g, " ");
  for (const block of text.split(/\n\s*\n/)) {
    const b = block.split("\n").filter((l) => !/^\s*(#|=+\s*$|-+\s*$|>|\||[-*+] |\d+\. |\[!\[|!\[)/.test(l)).join(" ").replace(/\[?!\[[^\]]*\]\([^)]*\)(\]\([^)]*\))?/g, "").replace(/\[([^\]]+)\]\([^)]*\)/g, "$1").replace(/[*_`]{1,3}/g, "").replace(/\s+/g, " ").trim();
    if (b.length < 25 || !/\p{L}{3}/u.test(b)) continue;
    if (b.length <= 260) return b.replace(/\.$/, "");
    const cut = b.slice(0, 260), end = Math.max(cut.lastIndexOf(". "), cut.lastIndexOf("! "));
    return end > 40 ? cut.slice(0, end) : cut.slice(0, cut.lastIndexOf(" ")) + "…";
  }
  return "";
}
export async function readGithub(name) {
  const who = login(name);
  if (!who) throw new Error("Type your GitHub name, or the address of your GitHub page");
  const me = await ask("users/" + who, who);
  if (me.type === "Organization") throw new Error(`${me.login} is an organisation. Use your own GitHub name`);
  const [all, sent] = await Promise.all([ask(`users/${who}/repos?per_page=100&sort=pushed&type=owner`, who),
    ask(`search/issues?per_page=50&q=${encodeURIComponent(`author:${who} type:pr is:merged is:public -user:${who}`)}`, who).catch(() => ({ items: [] }))]); // a CV without these is still a CV
  const mine = all.filter((r) => !r.fork && !r.private && r.size > 0 && r.name.toLowerCase() !== who.toLowerCase() && !/\.github\.io$/i.test(r.name));
  mine.sort((a, b) => Math.min(b.stargazers_count, 1e6) - Math.min(a.stargazers_count, 1e6) || b.pushed_at.localeCompare(a.pushed_at));
  const show = mine.slice(0, 12);
  await Promise.all(show.filter((r) => !r.description).slice(0, 8).map(async (r) => {
    try { const res = await fetch(`${RAW}${me.login}/${encodeURIComponent(r.name)}/HEAD/README.md`, { credentials: "omit", referrerPolicy: "no-referrer" }); if (res.ok) r.description = opening((await res.text()).slice(0, 60000)); } catch { /* it stays without a description */ }
  }));
  const used = {};
  for (const r of mine) if (r.language && !NOT_SKILLS.has(r.language)) used[r.language] = (used[r.language] || 0) + 1;
  const out = { github: "https://github.com/" + me.login, ...(me.name && /\s/.test(me.name.trim()) ? split(me.name.trim().replace(/\s+/g, " ")) : {}), ...(place(me.location || "") || {}) };
  if (me.bio) out.headline = me.bio.replace(/\s+/g, " ").trim().slice(0, 160);
  if (me.email) out.email = me.email;
  if (me.blog && !/github\.com|linkedin\.com/i.test(me.blog)) out.website = web(me.blog);
  if (/linkedin\.com\/in\//i.test(me.blog || "")) out.linkedin = web(me.blog);
  out.skills = Object.keys(used).sort((a, b) => used[b] - used[a]).slice(0, 12);
  out.projects = show.map((r) => ({ name: r.name, summary: (r.description || "").replace(/:[a-z\d_+-]+:/g, "").replace(/\s+/g, " ").trim().replace(/\.$/, "").slice(0, 400), link: r.html_url, skills: [...new Set([...(r.language && !NOT_SKILLS.has(r.language) ? [r.language] : []), ...(r.topics || []).map((t) => t.replace(/-/g, " "))])].slice(0, 6) }));
  const others = {};
  for (const p of sent.items || []) { const repo = /repos\/([^/]+\/[^/]+)$/.exec(p.repository_url)?.[1]; if (repo) (others[repo] ||= []).push(p); }
  for (const [repo, list] of Object.entries(others).sort((a, b) => b[1].length - a[1].length).slice(0, 5)) {
    const titles = list.slice(0, 3).map((p) => `“${p.title.trim().slice(0, 110)}”`).join(", ");
    out.projects.push({ name: `Contributions to ${repo.split("/")[1]}`, summary: `${list.length} merged pull request${list.length > 1 ? "s" : ""}${list.length > 3 ? ", such as" : ":"} ${titles}`, link: list.length === 1 ? list[0].html_url : `https://github.com/${repo}/pulls?q=${encodeURIComponent(`is:pr is:merged author:${me.login}`)}`, skills: [] });
  }
  return out;
}
