/* What LinkedIn itself gives people about their own profile: the PDF from "Save to PDF", and the data export. */
import { certificates, contact, flow, heading, languages, parts, place, skills, split, when } from "./read.js";

export const isLinkedin = ({ blocks, footed }) => { const all = blocks.flat().map((l) => l.text).join("\n"); return !!footed && /linkedin\.com\/in\//i.test(all) && /\(LinkedIn\)/i.test(all); };
/* LinkedIn adds these to tell two skills with one name apart. */
const plain = (list) => [...new Set(list.map((s) => s.replace(/ \((Programming Language|Software|Operating System|Framework)\)$/i, "")))];
const LONG = /^(less than a year|\d+ (years?|yrs?|months?|mos?|ans?|mois)( \d+ (months?|mos?|mois))?)$/i;
const isPlace = (t) => !!place(t) || /(Area|Region|Metropolitan.*|Région de .*|et périphérie)$/.test(t);

/* Company, then role, dates, place and text. Several roles at one company stand under its name once. */
function jobs(lines) {
  const rows = [], out = [];
  for (const l of lines) { // titles are never joined to what's under them
    const last = rows.at(-1);
    if (last && !when(l.text) && !when(last.text) && Math.abs(last.size - l.size) < 0.3 && last.size > 11.2) last.text += " " + l.text; else rows.push({ ...l });
  }
  const at = rows.map((l, n) => (n && /\(|\d/.test(l.text) && when(l.text)?.at === 0 && l.text.length < 75 ? n : -1)).filter((n) => n >= 0);
  let company = "";
  for (const [k, n] of at.entries()) {
    let above = n - 2;
    if (LONG.test(rows[above]?.text || "")) above--;
    const floor = k ? at[k - 1] : -1;
    if (above > floor && (k === 0 || rows[above].size > rows[n - 1].size + 0.2 || (rows[above].size === undefined && above > floor + 1))) company = rows[above].text;
    const next = at[k + 1], more = next === undefined ? rows.length : next - 1 - (rows[next - 2]?.size > rows[next - 1].size + 0.2 ? 1 : LONG.test(rows[next - 2]?.text || "") ? 2 : 0);
    const text = rows.slice(n + 1, more);
    if (text[0] && isPlace(text[0].text)) text.shift();
    out.push({ title: rows[n - 1].text, place: company, dates: when(rows[n].text).dates, bullets: flow(text).map((l) => l.text.replace(/^[\s•●▪*–-]+/, "").trim()).filter(Boolean).slice(0, 20), skills: [] });
  }
  return out;
}
function schools(lines) {
  const out = [];
  for (const l of lines) {
    const last = out.at(-1);
    if (!last || l.size > 11.2 && last.text || (l.size === undefined && /\)$/.test(last.text))) { if (last && !last.text && l.size > 11.2) last.place += " " + l.text; else out.push({ place: l.text, text: "" }); }
    else if (l.size > 11.2) last.place += " " + l.text;
    else last.text += " " + l.text;
  }
  return out.map(({ place: school, text }) => {
    const m = /^(.*?)[\s·]*\(([^()]*\d{4}[^()]*)\)\s*(.*)$/.exec(text.trim());
    return { title: (m ? m[1] : text).replace(/[\s·,]+$/, "").trim() || school, place: (m ? m[1] : text).trim() ? school : "", dates: m ? when(m[2])?.dates || m[2] : "", notes: m?.[3] || "" };
  });
}
export function fromPdf(doc) {
  const blocks = doc.blocks.map((b) => b.map((l) => ({ ...l, text: l.text.replace(/\u00a0/g, " ") }))), main = blocks.at(-1), side = blocks.slice(0, -1).flat();
  const s = parts([side]), m = parts([main]), top = m.top, most = Math.max(...top.map((l) => l.size)), out = {};
  Object.assign(out, split(top.filter((l) => l.size === most).map((l) => l.text).join(" ")));
  const rest = top.filter((l) => l.size !== most);
  if (rest.length && isPlace(rest.at(-1).text)) Object.assign(out, place(rest.pop().text) || {});
  if (rest.length) out.headline = rest.map((l) => l.text).join(" ");
  const lines = [...(s.contact || []), ...s.top], glued = lines.map((l) => l.text).join("\n").replace(/(linkedin\.com\/in\/[^\s(]*)\n(?=[^\s(]*\s*\(LinkedIn\))/i, "$1");
  Object.assign(out, contact(glued.split("\n").map((text) => ({ text: text.replace(/\((Mobile|Home|Work|LinkedIn|Personal|Company|Portfolio|Blog|Other)\)/i, "").trim() })), []));
  if (m.summary) out.summary = flow(m.summary).map((l) => l.text).join(" ").slice(0, 1500);
  out.skills = plain(skills(s.skills || []));
  out.languages = languages(s.languages || []);
  out.experience = jobs(m.experience || []);
  out.projects = [];
  out.education = [...schools(m.education || []), ...certificates(s.certificates || [])];
  return out;
}

/* ---------- the data export ---------- */
export function csv(text) {
  const rows = [[""]];
  let quoted = false;
  for (let i = text.charCodeAt(0) === 0xfeff ? 1 : 0; i < text.length; i++) {
    const c = text[i], row = rows.at(-1);
    if (quoted) { if (c !== '"') row[row.length - 1] += c; else if (text[i + 1] === '"') { row[row.length - 1] += '"'; i++; } else quoted = false; }
    else if (c === '"') quoted = true;
    else if (c === ",") row.push("");
    else if (c === "\n") rows.push([""]);
    else if (c !== "\r") row[row.length - 1] += c;
  }
  const [names, ...rest] = rows;
  return rest.filter((r) => r.some((x) => x.trim())).map((r) => Object.fromEntries(names.map((n, k) => [n.trim(), (r[k] || "").trim()])));
}
const FILES = ["Profile", "Positions", "Education", "Skills", "Languages", "Projects", "Certifications", "Email Addresses", "PhoneNumbers"];
export const isExport = (files) => files.some((f) => /(^|\/)(Profile|Positions)\.csv$/i.test(f.name));
/* Opens only the files about the CV. Messages, contacts and the rest of the export stay closed. */
export async function fromExport(files) {
  const t = {};
  for (const n of FILES) { const f = files.find((x) => x.name.split("/").pop().toLowerCase() === n.toLowerCase() + ".csv"); t[n] = f ? csv(await f.read()) : []; }
  const me = t.Profile[0] || {}, span = (r, a = "Started On", b = "Finished On") => (r[a] ? `${r[a]} to ${r[b] || "Present"}` : r[b] || ""), rows = (s) => s.split(/\n+|\s*[•●▪]\s*/).map((x) => x.replace(/^[\s*–-]+/, "").trim()).filter(Boolean);
  const years = (r) => (r["Start Date"] && r["End Date"] ? `${r["Start Date"]} to ${r["End Date"]}` : r["End Date"] || r["Start Date"] || "");
  const out = { first_name: me["First Name"] || "", last_name: me["Last Name"] || "", full_name: [me["First Name"], me["Last Name"]].filter(Boolean).join(" "), headline: me.Headline || "", summary: me.Summary || "", ...(place(me["Geo Location"] || "") || {}) };
  out.email = (t["Email Addresses"].find((x) => /yes/i.test(x.Primary)) || t["Email Addresses"][0])?.["Email Address"] || "";
  out.phone = t.PhoneNumbers[0]?.Number || "";
  const site = /https?:\/\/[^\s,\]]+/.exec(me.Websites || "");
  if (site) out.website = site[0];
  out.skills = plain(t.Skills.map((x) => x.Name).filter(Boolean)).slice(0, 60);
  out.languages = t.Languages.map((x) => ({ name: x.Name, level: x.Proficiency || "" })).filter((x) => x.name);
  out.experience = t.Positions.map((x) => ({ title: x.Title || "", place: x["Company Name"] || "", dates: span(x), bullets: rows(x.Description || ""), skills: [] })).filter((x) => x.title);
  out.projects = t.Projects.map((x) => ({ name: x.Title || "", summary: rows(x.Description || "").join(". ").replace(/\.\. /g, ". "), link: x.Url || "", skills: [] })).filter((x) => x.name);
  out.education = [...t.Education.map((x) => ({ title: x["Degree Name"] || x["School Name"], place: x["Degree Name"] ? x["School Name"] : "", dates: years(x), notes: x.Notes || "" })),
    ...t.Certifications.map((x) => ({ title: x.Name || "", place: x.Authority || "", dates: x["Started On"] || "", notes: "" }))].filter((x) => x.title);
  return out;
}
