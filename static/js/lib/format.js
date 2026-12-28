/* Dates, places and kinds of work in plain English. */
const DAY = 864e5;
const toDate = (iso) => new Date(iso?.length === 10 ? iso + "T12:00:00" : iso || NaN);
const midnight = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
export const day = (iso) => { const d = toDate(iso); return isNaN(d) ? "" : d.toLocaleDateString("en-GB", { day: "numeric", month: "short", ...(d.getFullYear() !== new Date().getFullYear() && { year: "numeric" }) }); };
export const time = (iso) => { const d = toDate(iso); return isNaN(d) ? "" : d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" }); };
export function daysAgo(iso) { const d = toDate(iso); return isNaN(d) ? null : Math.round((midnight(new Date()) - midnight(d)) / DAY); }
export function age(iso) {
  const n = daysAgo(iso);
  if (n == null) return "";
  return n <= 0 ? "Today" : n === 1 ? "Yesterday" : n < 14 ? `${n} days ago` : n < 60 ? `${Math.round(n / 7)} weeks ago` : day(iso);
}
export const shortAge = (iso) => { const n = daysAgo(iso); return n == null ? "" : n <= 0 ? "Today" : n < 30 ? `${n} d` : n < 365 ? `${Math.round(n / 30)} mo` : `${Math.floor(n / 365)} y`; };
export function since(iso) {
  const s = (Date.now() - toDate(iso)) / 1000;
  return isNaN(s) ? "" : s < 60 ? "just now" : s < 3600 ? `${Math.round(s / 60)} min ago` : s < 86400 ? `${Math.round(s / 3600)} h ago` : age(iso).toLowerCase();
}
export const count = (n, one, many = one + "s") => `${n.toLocaleString("en-GB")} ${n === 1 ? one : many}`;
export const num = (n) => (n ?? 0).toLocaleString("en-GB");
export const words = (list) => (list.length < 2 ? list.join("") : list.slice(0, -1).join(", ") + " and " + list.at(-1));

/* "Albania, Algeria, Angola, Argentina and 103 more" says little. "Algeria and 106 other countries" does. */
export function place(location, country) {
  const m = /^(.+?) and (\d+) more$/.exec(location || "");
  const names = (m ? m[1] : location || "").split(", ");
  const total = names.length + (m ? +m[2] : 0);
  if (!location) return "Place not stated";
  if (!m && (total < 4 || location.length < 40)) return location;
  if (country && names.includes(country)) return `${country} and ${total - 1} other countries`;
  return m ? `${total} countries` : location;
}
const KINDS = [[/part/i, "Part-time"], [/intern|trainee|stage/i, "Internship"], [/contract|freelance|temp|gig/i, "Contract"], [/full|regular|permanent/i, "Full-time"]];
export const kind = (type) => (type ? KINDS.find(([re]) => re.test(type))?.[1] || type.split(",")[0] : "");

export const STAGES = { inbox: "New", shortlist: "Shortlist", ready: "Ready to send", applied: "Applied", interview: "Interview", offer: "Offer", rejected: "Rejected", skipped: "Skipped" };
export const title = (j) => j.title || "Untitled job";
export const company = (j) => j.company || "Company not named";
