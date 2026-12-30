/* What a job pays by the hour, and how much of your day its team shares. The server reads the post (app/terms.py), the clock is the browser's. */
import { h } from "../lib/dom.js";
import { words } from "../lib/format.js";

const DAY = [540, 1020]; // 9 to 5, for whoever's hours aren't known
const PER = { hour: "an hour", day: "a day", week: "a week", month: "a month", year: "a year" };
const clock = (m) => { const t = ((Math.round(m) % 1440) + 1440) % 1440; return `${String(Math.floor(t / 60)).padStart(2, "0")}:${String(t % 60).padStart(2, "0")}`; };
const long = (n) => { const x = Math.round(n * 2) / 2; return `${x} ${x === 1 ? "hour" : "hours"}`; };

/* Minutes a time zone is ahead of UTC on this date: a name such as Europe/Paris, or hours as a number. null when the browser doesn't know it. */
export function ahead(zone, at = new Date()) {
  if (typeof zone === "number") return zone * 60;
  try {
    const p = Object.fromEntries(new Intl.DateTimeFormat("en-GB", { timeZone: zone, hourCycle: "h23", year: "numeric", month: "numeric", day: "numeric", hour: "numeric", minute: "numeric" }).formatToParts(at).map((x) => [x.type, +x.value]));
    return Math.round((Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute) - Math.floor(at / 6e4) * 6e4) / 6e4);
  } catch { return null; }
}
export const mine = (at = new Date()) => -at.getTimezoneOffset();

/* Their hours on your clock, and how many of them fall in your 9 to 5. */
export function meet(zone, window, here = mine()) {
  const there = ahead(zone);
  if (there == null) return null;
  const [from, to] = (window || DAY).map((m) => m - there + here);
  const shared = [-1440, 0, 1440].reduce((n, d) => n + Math.max(0, Math.min(to + d, DAY[1]) - Math.max(from + d, DAY[0])), 0);
  return { from, to, shared: shared / 60, of: (to - from) / 60, apart: (there - here) / 60 };
}

const money = (n, currency, cents) => { try { return new Intl.NumberFormat("en-GB", { style: "currency", currency, currencyDisplay: currency === "USD" ? "narrowSymbol" : "symbol", minimumFractionDigits: 0, maximumFractionDigits: cents ? 2 : 0 }).format(n); } catch { return `${n} ${currency}`; } };
const range = (a, b, currency, cents) => (a === b ? money(a, currency, cents) : `${money(a, currency, cents)} to ${money(b, currency, cents)}`);
export const hourly = (p) => range(...p.hour.map((x) => (x < 20 && p.period === "hour" ? x : Math.round(x))), p.currency, p.period === "hour");

function hoursLine(t) {
  if (t.band) {
    const here = mine() / 60, [a, b] = t.band, name = (n) => "UTC" + (n ? (n > 0 ? "+" : "-") + clock(Math.abs(n) * 60).replace(/^0|:00$/g, "") : ""), off = here < a ? a - here : here > b ? here - b : 0;
    return { good: !off, text: off ? `You're ${long(off)} outside the time zones it asks for` : "You're inside the time zones it asks for", more: `${name(a)} to ${name(b)}. You're at ${name(here)}.` };
  }
  return null;
}

/* For the line under the title: [icon, text, tip]. */
export function shortTerms(job) {
  const { pay, hours } = job.terms || {}, out = [];
  if (pay) out.push(["bolt", `${pay.period === "hour" ? "" : "About "}${hourly(pay)} an hour`, pay.quote]);
  const met = (hours?.zones || []).map((z) => meet(z.zone, hours.window)).filter(Boolean);
  if (met.length) { const best = Math.max(...met.map((x) => x.shared)); out.push(["clock", best ? `Up to ${long(best)} of your day shared`.replace(met.length > 1 ? "" : "Up to ", "") : "No shared working hours", hours.quote || "Going by where the job is"]); }
  return out;
}

/* The block next to the post. null when the post says nothing about either. */
export function hoursAndPay(job) {
  const { pay, hours } = job.terms || {};
  if (!pay && !hours) return null;
  const line = hours && hoursLine(hours);
  const zones = (hours?.zones || []).map((z) => ({ ...z, met: meet(z.zone, hours.window) })).filter((z) => z.met);
  const row = ({ name, met }) => {
    const start = ((met.from % 1440) + 1440) % 1440, len = met.to - met.from, parts = start + len > 1440 ? [[start, 1440], [0, start + len - 1440]] : [[start, start + len]];
    return h("li", {}, h("b", {}, name), h("span", {}, met.shared ? `${long(met.shared)} shared with your 9 to 5` : "No hours shared with your 9 to 5"),
      h("div", { class: "daybar", "aria-hidden": "true" }, h("i", { class: "you", vars: { a: DAY[0] / 14.4, n: (DAY[1] - DAY[0]) / 14.4 } }), parts.map(([a, b]) => h("i", { class: "they", vars: { a: a / 14.4, n: (b - a) / 14.4 } }))),
      h("small", {}, `Their ${clock((hours.window || DAY)[0])} to ${clock((hours.window || DAY)[1])} is ${clock(met.from)} to ${clock(met.to)} for you${Math.abs(met.apart) < 0.1 ? ", the same time zone" : ""}`));
  };
  const best = zones.length ? Math.max(...zones.map((z) => z.met.shared)) : 0;
  const asks = zones.length && (hours.needs ? best >= hours.needs ? `The post asks for ${long(hours.needs)} together. Your usual day covers that.` : `The post asks for ${long(hours.needs)} together, so you'd work about ${long(hours.needs - best)} outside 9 to 5.`
    : hours.give != null ? Math.min(...zones.map((z) => Math.abs(z.met.apart))) <= hours.give ? `The post accepts up to ${long(hours.give)} of difference, and you're within that.` : `The post accepts up to ${long(hours.give)} of difference. You're further away than that.` : null);
  return h("section", { class: "payhours", "aria-label": "Pay and hours" },
    pay && h("div", {}, h("h3", {}, "Pay"), h("p", { class: "big" }, pay.period === "hour" ? "" : "About ", hourly(pay), " an hour"),
      h("p", { class: "quiet" }, pay.period === "hour" ? "As the post says, before tax." : `From ${range(pay.low, pay.high, pay.currency)} ${PER[pay.period]} before tax, at ${pay.period === "day" ? "8 hours a day" : `${pay.week} hours a week`}.`)),
    hours && h("div", {}, h("h3", {}, "Working hours"), line && [h("p", { class: "big" }, line.text), h("p", { class: "quiet" }, line.more)], zones.length > 0 && h("ul", { class: "zones" }, zones.map(row)), asks && h("p", {}, asks),
      h("p", { class: "quiet" }, hours.from === "post" ? `The post: “${hours.quote}”` : `The post doesn't give hours. This goes by where the job is: ${words(zones.map((z) => z.name))}.`)));
}
