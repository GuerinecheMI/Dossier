/* From the lines of a CV to the parts of a profile, in English or French. Everything it returns is text from the CV.
   What it isn't sure about is left out, and the person checks the rest. */

/* ---------- words to know ---------- */
const HEADS = Object.entries({
  summary: "(professional |career |executive |personal )?(summary|profile|statement|objective)|about( me)?|profil( professionnel)?|résumé( professionnel)?|[àa] propos( de moi)?|objectif( professionnel)?|présentation|summary of qualifications",
  experience: "((professional|work|working|relevant|industry|job|employment|other) )?experiences?( professionnelles?)?|(employment|work|career|professional)( history| background)|employment|internships?( experience)?|expériences?( professionnelles?)?|parcours professionnel|stages?( et expériences)?|volunteer(ing)?( (work|experience))?|bénévolat|leadership( experience)?",
  projects: "((personal|academic|selected|key|side|technical|relevant|notable|school|university) )?projects?( experience)?|projets?( (personnels?|académiques?|réalisés|universitaires|scolaires))?|open source( (contributions|projects))?|réalisations",
  education: "education( and training)?|academic (background|history|qualifications)|studies|formations?( académiques?)?|études|diplômes?( et formations?)?|formations? et diplômes?|parcours (académique|scolaire|universitaire)|cursus( scolaire| universitaire)?|qualifications",
  skills: "((technical|key|core|soft|hard|professional|computer|top|main|relevant|it|other) )?skills( (and|&) .+)?|technologies|(tech|technical|technology) stack|core competenc(ies|e)|compétences( .+)?|principales compétences|expertise|areas of expertise|tools( (and|&) .+)?|programming languages|savoir-faire|logiciels|informatique",
  languages: "((spoken|foreign) )?languages?( skills)?|langues?( parlées)?",
  certificates: "(certifications?|certificates?|licen[sc]es?)( (and|&|et) .+)?|courses|certificats?",
  contact: "contacts?( (info|information|details|me))?|personal (info|information|details|data)|coordonnées|informations? personnelles?",
  other: "references?|références?|(interests?|hobbies|loisirs|centres? d.intérêts?)( .+)?|(awards?|honou?rs?|distinctions?|prix)([ -].+)?|publications?|patents?|(key )?achievements|(extracurricular )?activit(ies|és?)( .+)?|memberships?|divers|additional information",
}).map(([k, v]) => [k, new RegExp(`^(?:${v})$`, "iu")]);
const MONTH = "(?:jan(?:uary|vier|v)?|feb(?:ruary)?|f[ée]v(?:rier|r)?|mar(?:ch|s)?|apr(?:il)?|avr(?:il)?|may|mai|june?|juin|july?|juil(?:let)?|aug(?:ust)?|ao[uû]t|sept?(?:ember|embre)?|oct(?:ober|obre)?|nov(?:ember|embre)?|d[ée]c(?:ember|embre)?|spring|summer|autumn|fall|winter|printemps|été|automne|hiver)\\.?";
const ONE = `(?:${MONTH},? ?)?(?:19|20)\\d\\d(?!\\d)|(?:0?[1-9]|1[0-2]) ?[/.] ?(?:19|20)\\d\\d`, NOW = "present|current(?:ly)?|now|today|ongoing|pr[ée]sent|aujourd.hui|actuel(?:lement)?|en cours|to date|ce jour";
const DATES = new RegExp(`(?<![\\p{L}\\d/])(?:(${ONE}|${MONTH}) ?(?:-|–|—|→|to|until|au|à) ?(${ONE}|${NOW})|(?:since|depuis|from) (${ONE})|(${ONE}))(?![\\p{L}\\d])(?: ?\\(\\d+ (?:yr|year|mo|an|mois)[^)]*\\))?`, "iu");
const ROLE = /\b(engineer|developer|developper|intern(ship)?|trainee|apprentice|manager|assistant|technician|analyst|designer|architect|administrator|consultant|lead|director|officer|specialist|teacher|tutor|instructor|translator|writer|editor|researcher|scientist|programmer|support|sales|agent|representative|coordinator|freelancer?|founder|president|volunteer|member|operator|supervisor|head|chief|student|nurse|accountant|driver|cashier|waiter|waitress|receptionist|secretary|ing[ée]nieure?|d[ée]veloppeu(r|se)|stagiaire|stage|technicien(ne)?|responsable|charg[ée]e?|chef|enseignante?|professeure?|traduct(eur|rice)|assistante?|g[ée]rante?|vendeu(r|se)|b[ée]n[ée]vole|conseill[eè]re?|apprentie?|cto|ceo|devops|sre|qa)\b/iu;
const DEGREE = /\b(bachelor|master|licen[cs]e|ph\.?d|doctora(te|t)|b\.? ?sc|m\.? ?sc|b\.?eng|m\.?eng|mba|degree|diploma|dipl[ôo]me|ing[ée]niorat|ing[ée]nieur|engineering|baccalaur[ée]at|bac|bts|dut|certificate|associate|high school diploma|b\.?a|m\.?a|cycle)\b/iu;
const SCHOOL = /(universit|\bschool\b|institut|\bcollege\b|école|\becole\b|lycée|\blycee\b|facult|academy|académie|polytech|\bENS|\bESI\b|\bUSTHB\b)/iu;
const USED = /^(?:key |main )?(?:technologies|tech(?:nical)? stack|tools?|stack|skills|built with|environnement(?: technique)?|outils)(?: used| utilisée?s)? ?: ?/iu;
const TONGUES = { arabic: "Arabic|arabe|العربية", english: "English|anglais", french: "French|français|francais", spanish: "Spanish|espagnol|español", german: "German|allemand|deutsch", italian: "Italian|italien", portuguese: "Portuguese|portugais", russian: "Russian|russe", chinese: "Chinese|chinois", mandarin: "Mandarin", cantonese: "Cantonese",
  japanese: "Japanese|japonais", korean: "Korean|coréen", turkish: "Turkish|turc", dutch: "Dutch|néerlandais", polish: "Polish|polonais", ukrainian: "Ukrainian|ukrainien", hindi: "Hindi", urdu: "Urdu|ourdou", bengali: "Bengali", persian: "Persian|farsi|persan", hebrew: "Hebrew|hébreu", greek: "Greek|grec", swedish: "Swedish|suédois",
  norwegian: "Norwegian|norvégien", danish: "Danish|danois", finnish: "Finnish|finnois", czech: "Czech|tchèque", romanian: "Romanian|roumain", hungarian: "Hungarian|hongrois", bulgarian: "Bulgarian|bulgare", indonesian: "Indonesian|indonésien", malay: "Malay", vietnamese: "Vietnamese|vietnamien", thai: "Thai", swahili: "Swahili",
  amazigh: "Amazigh|Tamazight|Berber|berbère", kabyle: "Kabyle", catalan: "Catalan", serbian: "Serbian|serbe", croatian: "Croatian|croate", tamil: "Tamil", telugu: "Telugu", punjabi: "Punjabi", tagalog: "Tagalog|Filipino" };
const SPOKEN = Object.values(TONGUES).map((v) => [v.split("|")[0], new RegExp(`(?<!\\p{L})(?:${v})(?!\\p{L})`, "iu")]);

let lands;
/* The English name of a country, from its English or French name. "" when it isn't one. */
export function country(text) {
  if (!lands) {
    lands = new Map([["usa", "United States"], ["us", "United States"], ["u.s.", "United States"], ["united states of america", "United States"], ["uk", "United Kingdom"], ["england", "United Kingdom"], ["scotland", "United Kingdom"], ["wales", "United Kingdom"], ["uae", "United Arab Emirates"], ["turkey", "Turkey"], ["czech republic", "Czechia"]]);
    const names = ["en", "fr"].map((l) => new Intl.DisplayNames([l], { type: "region", fallback: "none" })), AZ = "ABCDEFGHIJKLMNOPQRSTUVWXYZ";
    for (const a of AZ) for (const b of AZ) if (!["EU", "UN", "EZ", "ZZ", "XA", "XB", "QO"].includes(a + b)) { const [en, fr] = names.map((n) => n.of(a + b)); if (en) for (const x of [en, fr]) if (x && !lands.has(x.toLowerCase())) lands.set(x.toLowerCase(), en === "Türkiye" ? "Turkey" : en); }
  }
  return lands.get(text.trim().toLowerCase().replace(/\.$/, "")) || "";
}
/* {city, country} from "Algiers, Algeria", or null when no country is named. */
export function place(text) {
  const parts = text.split(/\s*[,،]\s*| - | – /).map((x) => x.trim()).filter(Boolean), land = country(parts.at(-1) || "");
  return land && parts.length <= 4 && parts.every((x) => x.length < 40 && !/\d/.test(x)) ? { city: parts.length > 1 ? parts[0] : "", country: land } : null;
}

/* ---------- small helpers ---------- */
const tight = (s) => s.replace(/\s+/g, " ").trim();
const DOT = /^[\s]*(?:[•●▪■◦‣∙○◆➢➤✓✔►·*]|[-–](?=\s))\s*/u;
const isDot = (l) => DOT.test(l.text);
const bare = (s) => tight(s.replace(DOT, ""));
/* "E D U C A T I O N" is one word. */
const joined = (s) => (/^(\p{L} ){3,}\p{L}$/u.test(s) ? s.replace(/ /g, "") : s);
export function heading(text) {
  const t = joined(tight(text)).replace(/^[^\p{L}]+|[\s:.\-–—_|]+$/gu, "").replace(/ & /g, " and ").replace(/’/g, "'");
  return t.length > 48 || t.split(" ").length > 6 ? "" : HEADS.find(([, re]) => re.test(t))?.[0] || "";
}
/* True when a line only ended because the page did: its next word wouldn't have fitted. */
function wrapped(a, b) {
  if (a.right === undefined || a.text.includes("\t") || a.page !== b.page || Math.abs(a.size - b.size) > 0.6) return a.right === undefined && isDot(a) && !isDot(b) && /^\p{Ll}/u.test(b.text) && !b.bold;
  if (isDot(b) || (a.bold !== b.bold && !isDot(a)) || a.y - b.y > 2.1 * a.size) return false;
  if (/^\p{Ll}/u.test(b.text) && !/[.;:!?]$/.test(a.text) && !EMAIL.test(b.text) && !URL_.test(b.text)) return true;
  const letter = (a.x1 - a.x) / Math.max(1, a.text.length);
  return a.x1 + (b.text.split(" ")[0].length + 0.5) * letter > a.right;
}
/* Lines joined back into the paragraphs they were. */
export function flow(lines) {
  const out = [];
  let last = null;
  for (const l of lines) {
    const p = out.at(-1);
    if (p && wrapped(last, l)) p.text = /\p{L}-$/u.test(p.text) && /^\p{Ll}/u.test(l.text) ? p.text + l.text : p.text + " " + l.text;
    else out.push({ ...l, dot: isDot(l) });
    last = l;
  }
  return out;
}
/* Short things under each other, such as skills. Only a line that is clearly unfinished goes on in the next one. */
export function listed(lines) {
  const out = [];
  for (const l of lines) {
    const p = out.at(-1), t = p?.text || "", open = t.split("(").length > t.split(")").length;
    if (p && !isDot(l) && (open || (/[,;]/.test(t + l.text) && wrapped(out.last, l)) || /(,| (of|in|and|for|the|with|to|et|de|des|en|du|la)|[&/-])$/i.test(t))) p.text = tight(p.text + " " + l.text); else out.push({ ...l });
    out.last = l;
  }
  return out;
}
export const when = (text) => {
  const m = DATES.exec(text);
  if (!m) return null;
  const end = (x) => (new RegExp(`^(?:${NOW})$`, "i").test(x) ? "Present" : x), tidy = (x) => tight(x).replace(/ ?([/.]) ?(?=\d)/g, "$1");
  return { at: m.index, long: m[0].length, dates: m[1] ? `${tidy(m[1])} to ${end(tidy(m[2]))}` : m[3] ? `${tidy(m[3])} to Present` : tidy(m[4]) };
};
const EMAIL = /[\w.+-]+@[\w-]+(?:\.[\w-]+)+/, URL_ = /(?:https?:\/\/|www\.)[^\s|,;()<>]+|\b[\w-]+(?:\.[\w-]+)*\.(?:com|org|net|io|dev|me|app|tech|co|dz|fr|eu|info|ai|xyz|github\.io)\b(?:\/[^\s|,;()<>]*)?/i;
const trim = (u) => u.replace(/^https?:\/\/(www\.)?|^www\./i, "").replace(/[/.]+$/, "");
export const web = (u) => "https://" + trim(u);
const names = (s) => s.split(/\t| \| | [•·] | [—–-] | @ | at (?=\p{Lu})| chez /u).map((x) => tight(x).replace(/^[,;:|–—-]+|[,;:|–—-]+$/g, "").trim()).filter(Boolean);

/* ---------- each part ---------- */
const JUNK = /[●○★☆█▓░▪■□]{2,}|\b\d{1,3} ?%|\d\/(5|10)\b/g;
export function skills(lines) {
  const out = [];
  for (const l of listed(lines)) for (let s of bare(l.text).replace(JUNK, "").replace(/^[^:,]{2,40}: /, "").split(/[,;|•·\t](?![^(]*\))/)) {
    s = tight(s).replace(/^(and|et|&) |\.$/g, "").trim();
    if (s && s.length <= 45 && s.split(" ").length <= 5 && /\p{L}/u.test(s) && !out.some((x) => x.toLowerCase() === s.toLowerCase())) out.push(s);
  }
  return out.slice(0, 60);
}
export function languages(lines) {
  const out = [];
  for (const l of listed(lines)) for (const s of l.text.split(/[,;|•\t](?![^(]*\))/)) {
    const [name, re] = SPOKEN.find(([, x]) => x.test(s)) || [];
    if (name && !out.some((x) => x.name === name)) out.push({ name, level: tight(s.replace(re, "").replace(JUNK, "").replace(/[():–—]|^\s*-| - /g, " ")).slice(0, 60) });
    else if (!name && out.length && !out.at(-1).level && /^(native|fluent|bilingual|professional|intermediate|beginner|basic|advanced|good|mother|[ABC][12]\b|courant|natif|langue maternelle|intermédiaire|débutant|avancé|bon)/i.test(tight(s))) out.at(-1).level = tight(s).slice(0, 60);
  }
  return out;
}
/* Items that each have a date: jobs and studies. */
function dated(lines, lead) {
  const items = flow(lines).filter((l) => l.text.trim()), marks = [];
  for (const [n, l] of items.entries()) {
    const d = when(l.text), rest = d ? tight(l.text.slice(0, d.at) + "\t" + l.text.slice(d.at + d.long)) : "";
    if (d && rest.length < 130 && (!l.dot || (lead.test(rest) && rest.length < 90)) && (d.at < 3 || d.at + d.long > l.text.length - 4 || /[\t|,(]\s*$/.test(l.text.slice(0, d.at)))) marks.push({ n, dates: d.dates, rest: bare(l.text.slice(0, d.at).replace(/[(\s]+$/, "") + "\t" + l.text.slice(d.at + d.long).replace(/^[)\s]+/, "")).trim() ? l.text.slice(0, d.at).replace(DOT, "").replace(/[(\s,|–—-]+$/, "") + "\t" + l.text.slice(d.at + d.long).replace(/^[)\s]+/, "") : "" });
  }
  const short = (l) => l && !l.dot && l.text.length < 110 && !/[.;:]$/.test(l.text), out = [];
  let from = 0;
  for (const m of marks) { // the lines above a date that belong to it
    m.top = m.n;
    const need = names(m.rest).length;
    for (let k = m.n - 1; k >= from && m.n - k <= 2 && short(items[k]) && !USED.test(items[k].text); k--) {
      const first = from === 0 && out.length === 0, stands = items[k].bold || items[k].size > (items[m.n + 1]?.size || 0) + 0.4;
      if (need + (m.n - k - 1) >= 2 || !(first || stands || (!need && m.n - k === 1) || items[k - 1]?.dot)) break;
      m.top = k;
    }
    out.push(m);
    from = m.n + 1;
  }
  return out.map((m, i) => {
    const stop = out[i + 1]?.top ?? items.length;
    let at = m.n + 1, head = [...items.slice(m.top, m.n).map((x) => x.text), m.rest].flatMap(names);
    if (head.length < 2 && at < stop && short(items[at]) && items[at].text.length < 90 && !USED.test(items[at].text)) head = head.concat(names(items[at++].text));
    if (head.length === 1 && /, /.test(head[0]) && lead.test(head[0])) { const c = head[0].indexOf(", "); head = [head[0].slice(0, c), head[0].slice(c + 2)]; }
    return { dates: m.dates, head, body: items.slice(at, stop) };
  });
}
/* Body lines, with "Technologies: a, b" taken out as skills. */
function body(items) {
  const text = [], used = [];
  for (const l of items) { const t = bare(l.text.replace(/\t/g, " ")); if (USED.test(t)) used.push(...skills([{ text: t.replace(USED, "") }])); else if (t) text.push(t); }
  return { text, used };
}
const sorted = (head, first) => { const n = Math.max(0, head.findIndex((x) => first.test(x))); return [head[n] || "", head.filter((_, k) => k !== n).join(", ")]; };
export function experience(lines) {
  return dated(lines, ROLE).map(({ dates, head, body: b }) => { const [title, where] = sorted(head, ROLE), { text, used } = body(b); return { title, place: where, dates, bullets: text.slice(0, 20), skills: used }; }).filter((x) => x.title);
}
export function education(lines) {
  let rows = dated(lines, DEGREE);
  if (!rows.length) { const items = flow(lines), head = items.slice(0, 2).flatMap((l) => names(l.text)); rows = head.length ? [{ dates: "", head, body: items.slice(2) }] : []; }
  return rows.map(({ dates, head, body: b }) => {
    let [title, where] = sorted(head, DEGREE);
    if (!DEGREE.test(title) && SCHOOL.test(title) && where && !SCHOOL.test(where)) [title, where] = [where, title];
    return { title, place: where, dates, notes: body(b).text.join("; ").slice(0, 600) };
  }).filter((x) => x.title || x.place);
}
export function projects(lines) {
  const items = flow(lines).filter((l) => l.text.trim()), out = [], split = (t) => { const m = /^(.{2,70}?)(?:: | [–—-] )(.+)$/.exec(t); return m ? [m[1], m[2]] : [t, ""]; };
  const starts = (l, n) => !l.dot && !USED.test(l.text) && l.text.length < 130 && (l.bold || items[n + 1]?.dot || l.size > (items[n + 1]?.size || l.size) + 0.4), grouped = items.some(starts);
  for (const [n, l] of items.entries()) {
    if (grouped ? starts(l, n) && !(n && items[n - 1] === out.at(-1)?.line && !items[n - 1].dot && !l.bold) : !USED.test(bare(l.text))) {
      const d = when(l.text), t = bare(d ? l.text.slice(0, d.at).replace(/[(\s]+$/, "") + "\t" + l.text.slice(d.at + d.long).replace(/^[)\s]+/, "") : l.text), url = URL_.exec(t)?.[0] || "", cells = t.replace(url, "").split(/\t| \| /).map((x) => tight(x).replace(/^[,|–—-]+|[,|–—-]+$/g, "").trim()).filter(Boolean), [name, summary] = split(cells[0] || "");
      const used = cells.slice(1).find((x) => /,/.test(x) && x.split(",").every((y) => y.trim().length < 26));
      if (name && name.length < 90) { out.push({ line: l, name, summary: summary ? [summary] : [], link: url ? web(url) : "", skills: used ? skills([{ text: used }]) : [] }); continue; }
    }
    const p = out.at(-1);
    if (!p) continue;
    const { text, used } = body([l]);
    p.summary.push(...text); p.skills.push(...used);
  }
  return out.map(({ line, summary, ...p }) => ({ ...p, summary: summary.map((x) => x.replace(/[.;]$/, "")).join(". ").slice(0, 700), skills: [...new Set(p.skills)] }));
}
export function certificates(lines) {
  return listed(lines).map((l) => { const d = when(l.text), head = names(bare(d ? l.text.slice(0, d.at).replace(/[(\s]+$/, "") + "\t" + l.text.slice(d.at + d.long).replace(/^[)\s]+/, "") : l.text)); return { title: head[0] || "", place: head.slice(1).join(", "), dates: d?.dates || "", notes: "" }; }).filter((x) => x.title && x.title.length < 140).slice(0, 20);
}
/* Email, phone, links and place, from the top of the page and the contact part. */
export function contact(lines, links = [], all = lines) {
  const out = {}, text = lines.map((l) => l.text).join("\n"), whole = all.map((l) => l.text).join("\n"), hrefs = links.filter((u) => /^https?:/i.test(u));
  out.email = EMAIL.exec(text)?.[0] || links.find((u) => /^mailto:/i.test(u))?.slice(7).split("?")[0] || EMAIL.exec(whole)?.[0] || "";
  for (const m of text.matchAll(/(?:\+|\b00|\()?\d[\d\s().\/-]{6,18}\d/g)) if (!out.phone && !/[\/\n]/.test(m[0].trim()) && !DATES.test(m[0])) { const n = m[0].replace(/\D/g, "").length; if (n >= 8 && n <= 15) out.phone = tight(m[0]); }
  const find = (re) => re.exec(text)?.[1] || hrefs.map((u) => re.exec(u)?.[1]).find(Boolean) || re.exec(whole)?.[1] || "";
  const li = find(/linkedin\.com\/in\/([\w%\p{L}-]+)/iu), gh = find(/github\.com\/([A-Za-z\d](?:[A-Za-z\d-]{0,38}))(?![\w.-]*\.)/i);
  if (li) out.linkedin = "https://www.linkedin.com/in/" + li;
  if (gh) out.github = "https://github.com/" + gh;
  const mail = (out.email || "").split("@")[1], site = [...text.replace(new RegExp(EMAIL, "g"), " ").matchAll(new RegExp(URL_, "gi"))].map((m) => m[0]).concat(hrefs.slice(0, 6)).find((u) => !/linkedin\.|github\.com|mailto|gitlab\.com|google\.com\/maps/i.test(u) && trim(u) !== mail);
  if (site) out.website = web(site);
  for (const l of lines) for (const c of l.text.split(/\t|[|•·]/)) { const p = !out.country && place(bare(c).replace(/^(address|adresse|location|lieu|based in)\s*:?\s*/i, "")); if (p) Object.assign(out, p); }
  return Object.fromEntries(Object.entries(out).filter(([, v]) => v));
}
const proper = (s) => (s === s.toUpperCase() ? s.toLowerCase().replace(/(^|[\s'-])(\p{L})/gu, (_, a, b) => a + b.toUpperCase()) : s);
export const split = (name) => { const w = name.split(" "); return { full_name: name, first_name: w[0], last_name: w.slice(1).join(" ") }; };
/* The name is the biggest thing on the page, and what they do is right under it. */
export function person(lines) {
  const ok = (l) => { const t = joined(l.text); return !/[\d@/:|\t]/.test(t) && /^[\p{L} .'’-]+$/u.test(t) && !heading(t) && !/^(curriculum vitae|resume|cv|résumé)$/i.test(t) && t.split(" ").length <= 5 && t.length < 50; };
  const able = lines.filter(ok), most = Math.max(...able.map((l) => l.size || 0), 0), big = able.filter((l) => (l.size || 0) >= most - 0.3);
  let name = big.find((l) => l.text.includes(" ")) || big[0], text = name ? joined(name.text) : "";
  const n = lines.indexOf(name), next = lines[n + 1];
  let after = n + 1;
  if (name && !text.includes(" ") && next && big.includes(next) && !next.text.includes(" ")) { text += " " + next.text; after++; }
  if (!text.includes(" ")) return {};
  const l = flow(lines.slice(after))[0], head = l && !l.dot && l.text.length < 200 && !EMAIL.test(l.text) && !URL_.test(l.text) && !/\d{5}/.test(l.text) && !heading(l.text) && !place(l.text.split("\t")[0]) ? tight(l.text) : "";
  return { ...split(proper(tight(text))), ...(head && { headline: head }) };
}

/* Lines sorted into the parts they stand under. What comes before the first heading is `top`. */
export function parts(blocks) {
  const out = { top: [] };
  for (const [b, lines] of blocks.entries()) {
    let now = b === 0 || !blocks.slice(0, b).some((x) => x.some((l) => l.name)) ? "top" : "loose";
    for (const l of lines) {
      const cells = l.text.split("\t"), kind = isDot(l) ? "" : heading(cells[0]);
      if (kind) { now = kind; l.name = true; if (cells.length < 2) continue; }
      (out[now] ||= []).push(kind ? { ...l, text: cells.slice(1).join("\t") } : l);
    }
  }
  return out;
}
/* A second column can start with a name after the first one had headings, so the whole CV is searched for the name. */
export function readCv({ blocks, links = [] }) {
  const p = parts(blocks), all = blocks.flat(), top = [...p.top, ...(p.loose || [])], about = p.contact || [];
  const out = { ...contact([...top, ...about], links, all), ...person(top) };
  const words = flow(p.summary || []).map((l) => bare(l.text)).join(" ");
  if (words) out.summary = words.slice(0, 1500);
  out.skills = skills(p.skills || []);
  out.languages = languages(p.languages || []);
  if (p.languages && !out.languages.length) out.skills.push(...skills(p.languages)); // "Languages: Python, C"
  out.experience = experience(p.experience || []);
  out.projects = projects(p.projects || []);
  out.education = [...education(p.education || []), ...certificates(p.certificates || [])];
  return out;
}
export const textBlocks = (text) => ({ blocks: [text.replace(/\r\n?/g, "\n").split("\n").map((t) => ({ text: t.replace(/ {4,}/g, "\t").trim() })).filter((l) => l.text)], links: [] });
