/* A job post as readable blocks, with the words that made its score marked. The post stays plain text all the way. */
import { h } from "./dom.js";

const BULLET = /^(?:[-*•·▪◦‣●–]|\d{1,2}[.)])\s+/;
const FACT = /^([\p{L}][\p{L}\p{N} /&'’()-]{1,34}):\s+(\S.{0,110})$/u;

export function blocks(text) {
  const lines = (text || "").replace(/\r/g, "").split("\n").map((x) => x.trim());
  const out = [];
  const last = () => out.at(-1);
  lines.forEach((line, i) => {
    if (!line || /^[-_=*•]+$/.test(line)) return;
    if (BULLET.test(line)) {
      if (last()?.type !== "list") out.push({ type: "list", items: [] });
      return last().items.push(line.replace(BULLET, ""));
    }
    const next = lines.slice(i + 1).find(Boolean) || "", fact = FACT.exec(line);
    if (fact && !/https?$/i.test(fact[1]) && line.length < 130) {
      if (last()?.type !== "facts") out.push({ type: "facts", rows: [] });
      return last().rows.push([fact[1], fact[2]]);
    }
    const bare = line.replace(/\s*:$/, ""), caps = bare.length > 3 && bare === bare.toUpperCase() && bare !== bare.toLowerCase();
    if (bare.length <= 75 && next && !/[.!;,]$/.test(bare) && (line.endsWith(":") || caps || BULLET.test(next) || next.length > bare.length + 25)) return out.push({ type: "head", text: caps ? bare[0] + bare.slice(1).toLowerCase() : bare });
    out.push(...split(line).map((x) => ({ type: "text", text: x })));
  });
  return out;
}
/* Some feeds send the whole post as one paragraph. Every few sentences it gets a break. */
function split(line) {
  if (line.length < 900) return [line];
  const parts = [""];
  for (const s of line.match(/[^.!?]+(?:[.!?]+(?=\s|$)|[.!?]+|$)\s*/g) || [line]) { if (parts.at(-1).length > 420) parts.push(""); parts[parts.length - 1] += s; }
  return parts.map((x) => x.trim()).filter(Boolean);
}

const esc = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const term = (s) => `(?<![A-Za-z0-9])${esc(s)}(?![A-Za-z0-9+#])`;
const CHECK = [
  String.raw`\b\d{1,2}\s*(?:\+|plus)?\s*(?:(?:-|–|to)\s*\d{1,2}\s*\+?\s*)?(?:years|yrs)\b(?=[^.\n]{0,40}\bexperience)`,
  String.raw`must (?:be|live|reside)[^.\n]{0,30}\b(?:in|within) (?:the )?(?:us|u\.s\.|usa|united states|uk|united kingdom|canada|eu|european union)\b`,
  String.raw`(?:authori[sz]ed|eligible) to work in (?:the )?(?:us|u\.s\.|usa|united states|uk|united kingdom|canada|eu|european union)\b`,
  String.raw`\b(?:include|mention|write|add) (?:the )?(?:word|phrase|code)\b[^.\n]{0,60}`,
];
/* kinds: {title: [...], skill: [...], kind: [...], lack: [...]}. Returns a function that turns text into nodes. */
export function marker(kinds) {
  const known = new Map(), parts = [];
  for (const [k, list] of Object.entries(kinds)) for (const t of list || []) if (t && t.trim().length > 1 && !known.has(t.toLowerCase())) known.set(t.toLowerCase(), k);
  parts.push(...[...known.keys()].sort((a, b) => b.length - a.length).map(term), ...CHECK);
  const re = new RegExp(parts.join("|"), "gi");
  return (text) => {
    const out = [];
    let at = 0;
    for (const m of text.matchAll(re)) {
      if (!m[0]) continue;
      out.push(text.slice(at, m.index), h("mark", { class: known.get(m[0].toLowerCase()) || "check" }, m[0]));
      at = m.index + m[0].length;
    }
    return [...out, text.slice(at)];
  };
}
export function drawPost(text, paint) {
  const list = blocks(text);
  return list.map((b) => b.type === "head" ? h("h3", { dir: "auto" }, paint(b.text)) : b.type === "list" ? h("ul", { dir: "auto" }, b.items.map((x) => h("li", { dir: "auto" }, paint(x))))
    : b.type === "facts" ? h("dl", { dir: "auto" }, b.rows.map(([k, v]) => h("div", {}, h("dt", {}, k), h("dd", {}, paint(v))))) : h("p", { dir: "auto" }, paint(b.text)));
}
