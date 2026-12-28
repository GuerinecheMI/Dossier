/* Puts what was found next to the profile. Nothing already in the profile changes unless the person ticks it. */
export const FACTS = [["full_name", "Full name"], ["first_name", "First name"], ["last_name", "Last name"], ["headline", "Headline"], ["email", "Email"], ["phone", "Phone"], ["city", "City"], ["country", "Country"], ["linkedin", "LinkedIn"], ["github", "GitHub"], ["website", "Website"], ["summary", "Summary"]];
export const LISTS = { experience: ["title", "place", "dates", "bullets", "skills"], projects: ["name", "summary", "link", "skills"], education: ["title", "place", "dates", "notes"], languages: ["name", "level"] };
const WORDS = new Set(["bullets", "skills"]);
const key = (s) => String(s || "").toLowerCase().normalize("NFKD").replace(/[^\p{L}\p{N}+#]/gu, "");
const link = (s) => key(String(s || "").replace(/^(https?:\/\/)?(www\.)?/i, ""));
const start = (s) => /(19|20)\d\d/.exec(s || "")?.[0] || "";
const has = (v) => (Array.isArray(v) ? v.length > 0 : !!v);
const near = (a, b) => !a || !b || a === b || (Math.min(a.length, b.length) > 3 && (a.includes(b) || b.includes(a)));

/* The same job, project, school or language, written down twice. */
export function same(kind, a, b) {
  if (kind === "languages") return key(a.name) === key(b.name);
  if (kind === "projects") return key(a.name) === key(b.name) || (!!a.link && link(a.link) === link(b.link));
  if (start(a.dates) && start(b.dates) && start(a.dates) !== start(b.dates)) return false;
  return kind === "experience" ? near(key(a.title), key(b.title)) && near(key(a.place), key(b.place)) : near(key(a.title), key(b.title)) && near(key(a.place), key(b.place)) && !!(a.title || b.title);
}
const fill = (kind, a, b) => Object.fromEntries(LISTS[kind].map((f) => [f, has(a[f]) ? a[f] : b[f] || (WORDS.has(f) ? [] : "")]));

/* found: [{from, facts}], the best source first. Gives the choices to show: {id, part, on, from, ...}. */
export function offer(profile, found) {
  const out = [], put = (x) => out.push({ id: [x.part, x.field, key(x.name), x.part === "facts" ? key(x.value) : key(x.value.dates)].join(":"), ...x });
  for (const [f, label] of FACTS) {
    const now = profile[f] || "", seen = new Set(), url = ["linkedin", "github", "website"].includes(f), k = url ? link : key;
    for (const { from, facts } of found) {
      const v = String(facts[f] || "").trim();
      if (!v || k(v) === k(now) || seen.has(k(v))) continue;
      put({ part: "facts", field: f, name: label, value: v, now, on: !now && !seen.size, from });
      seen.add(k(v));
    }
  }
  const skills = [];
  for (const { from, facts } of found) for (const s of facts.skills || []) if (![...(profile.skills || []), ...skills].some((x) => key(x) === key(s))) { skills.push(s); put({ part: "skills", name: s, value: s, on: true, from }); }
  for (const kind of Object.keys(LISTS)) {
    const rows = [];
    for (const { from, facts } of found) for (const v of facts[kind] || []) {
      const twin = rows.find((r) => same(kind, r.value, v));
      if (twin) twin.value = fill(kind, twin.value, v); else rows.push({ value: fill(kind, v, {}), from });
    }
    const usual = rows.filter((r) => r.value.summary).length;
    let shown = 0;
    for (const { value, from } of rows) {
      const at = (profile[kind] || []).findIndex((p) => same(kind, p, value)), name = value.name || value.title || value.place;
      if (at >= 0) { // already there: only offer what it lacks
        const mine = profile[kind][at], adds = LISTS[kind].filter((f) => !has(mine[f]) && has(value[f]));
        if (adds.length) put({ part: kind, name, value: Object.fromEntries(adds.map((f) => [f, value[f]])), at, adds, on: false, from });
        continue;
      }
      // Six projects fill a page. A project that nobody described waits for its description.
      const on = kind !== "projects" || ((!!value.summary || (!usual && shown < 3)) && shown < 6);
      if (on) shown++;
      put({ part: kind, name, value, on, from });
    }
  }
  return out;
}
/* The profile with the ticked choices in it. */
export function apply(profile, items) {
  const out = structuredClone(profile);
  for (const kind of ["skills", ...Object.keys(LISTS)]) out[kind] = out[kind] || [];
  for (const x of items.filter((i) => i.on)) {
    if (x.part === "facts") out[x.field] = x.value;
    else if (x.part === "skills") out.skills.push(x.value);
    else if (x.at !== undefined) Object.assign(out[x.part][x.at], x.value);
    else out[x.part].push(structuredClone(x.value));
  }
  return out;
}
