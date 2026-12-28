/* The text of a PDF with its place, size and weight, then put back into lines and columns. Reads what Word, LaTeX,
   browsers, design tools and LinkedIn write. Doesn't read locked files, or scans, which are pictures of text. */
import { inflate } from "./zip.js";

const latin = (bytes) => { let s = ""; for (let i = 0; i < bytes.length; i += 32768) s += String.fromCharCode.apply(null, bytes.subarray(i, i + 32768)); return s; };
const raw = (s) => Uint8Array.from(s, (c) => c.charCodeAt(0));

/* ---------- the objects in the file ---------- */
class Name { constructor(v) { this.v = v; } }
class Ref { constructor(n) { this.n = n; } }
class Op { constructor(v) { this.v = v; } }
const SPACE = new Set([0, 9, 10, 12, 13, 32]), MARK = new Set([..."()<>[]{}/%"].map((c) => c.charCodeAt(0)));
const ESC = { n: "\n", r: "\r", t: "\t", b: "\b", f: "\f" };

class Reader {
  constructor(s, at = 0) { this.s = s; this.i = at; }
  skip() {
    for (const { s } = this; this.i < s.length; this.i++) {
      const c = s.charCodeAt(this.i);
      if (c === 37) while (this.i < s.length && s[this.i] !== "\n" && s[this.i] !== "\r") this.i++;
      else if (!SPACE.has(c)) return;
    }
  }
  word() { const from = this.i; while (this.i < this.s.length && !SPACE.has(this.s.charCodeAt(this.i)) && !MARK.has(this.s.charCodeAt(this.i))) this.i++; return this.s.slice(from, this.i); }
  text() {
    let out = "", deep = 1;
    for (this.i++; this.i < this.s.length; this.i++) {
      let c = this.s[this.i];
      if (c === "(") deep++;
      else if (c === ")" && --deep === 0) { this.i++; break; }
      else if (c === "\\") {
        c = this.s[++this.i];
        const octal = /^[0-7]{1,3}/.exec(this.s.slice(this.i, this.i + 3));
        if (octal) { out += String.fromCharCode(parseInt(octal[0], 8) & 255); this.i += octal[0].length - 1; continue; }
        if (c === "\r" || c === "\n") { if (c === "\r" && this.s[this.i + 1] === "\n") this.i++; continue; }
        c = ESC[c] ?? c;
      }
      out += c;
    }
    return out;
  }
  next() {
    this.skip();
    const { s } = this, c = s[this.i];
    if (c === undefined) return undefined;
    if (c === "/") { this.i++; return new Name(this.word().replace(/#([0-9a-f]{2})/gi, (_, x) => String.fromCharCode(parseInt(x, 16)))); }
    if (c === "(") return this.text();
    if (c === "<" && s[this.i + 1] === "<") {
      this.i += 2;
      const list = this.until(">>"), out = {};
      for (let k = 0; k + 1 < list.length; k += 2) if (list[k] instanceof Name) out[list[k].v] = list[k + 1];
      return out;
    }
    if (c === "<") { const end = s.indexOf(">", this.i), hex = s.slice(this.i + 1, end < 0 ? s.length : end).replace(/[^0-9a-f]/gi, ""); this.i = end < 0 ? s.length : end + 1; return (hex.length % 2 ? hex + "0" : hex).replace(/../g, (x) => String.fromCharCode(parseInt(x, 16))); }
    if (c === "[") { this.i++; return this.until("]"); }
    if (c === ">" && s[this.i + 1] === ">") { this.i += 2; return new Op(">>"); }
    if (MARK.has(c.charCodeAt(0))) { this.i++; return new Op(c); }
    const w = this.word();
    return /^[+-]*(\d+\.?\d*|\.\d+)/.test(w) ? parseFloat(w.replace(/^[+-]*(?=[+-])/, "")) || 0 : new Op(w);
  }
  until(...ends) {
    const out = [];
    this.deep = (this.deep || 0) + 1;
    if (this.deep > 60) throw new Error("That PDF is damaged");
    for (let x; (x = this.next()) !== undefined;) {
      if (x instanceof Op) {
        if (ends.includes(x.v)) { this.end = x.v; break; }
        if (x.v === "R" && out.length > 1) { out.pop(); out.push(new Ref(out.pop())); continue; }
        if (x.v === "true" || x.v === "false") x = x.v === "true";
        else if (x.v === "null") x = null;
      }
      out.push(x);
    }
    this.deep--;
    return out;
  }
}

class File_ {
  async open(bytes) {
    const s = latin(bytes), found = [], re = /(\d+)\s+\d+\s+obj\b/g;
    this.all = new Map();
    this.root = null;
    for (let m; (m = re.exec(s));) {
      const r = new Reader(s, re.lastIndex), item = { n: +m[1], v: r.until("endobj", "stream", "obj")[0] };
      if (r.end === "stream" && item.v && typeof item.v === "object") {
        let from = r.i;
        if (s[from] === "\r") from++;
        if (s[from] === "\n") from++;
        const long = item.v.Length;
        let to = typeof long === "number" && /^\s*endstream/.test(s.slice(from + long, from + long + 20)) ? from + long : s.indexOf("endstream", from);
        if (to < 0) to = s.length;
        item.from = from; item.to = to; r.i = to;
      }
      found.push(item);
      re.lastIndex = Math.max(r.i, re.lastIndex);
    }
    for (const m of s.matchAll(/trailer\s*(?=<<)/g)) this.trailer(new Reader(s, m.index + m[0].length).next());
    for (const x of found) if (x.v?.Type?.v === "XRef") this.trailer(x.v);
    if (this.locked) throw new Error("That PDF is locked. Save an unlocked copy, or use the Word file");
    for (const x of found) { // later copies of an object replace earlier ones
      this.all.set(x.n, x.from === undefined ? { v: x.v } : { v: x.v, data: bytes.subarray(x.from, x.to) });
      if (x.v?.Type?.v !== "ObjStm") continue;
      const text = latin(await this.data(new Ref(x.n))), head = new Reader(text), first = this.get(x.v.First), spots = [];
      for (let k = this.get(x.v.N); k > 0; k--) spots.push([head.next(), head.next()]);
      for (const [n, at] of spots) if (typeof n === "number") this.all.set(n, { v: new Reader(text, first + at).next() });
    }
    return this;
  }
  trailer(d) { if (d?.Encrypt) this.locked = true; if (d?.Root) this.root = d.Root; }
  get(x) { for (let k = 0; x instanceof Ref && k < 20; k++) x = this.all.get(x.n)?.v; return x instanceof Ref ? null : x; }
  async data(ref) {
    let x = ref;
    for (let k = 0; k < 20 && this.all.get(x?.n)?.v instanceof Ref; k++) x = this.all.get(x.n).v;
    const o = this.all.get(x?.n);
    if (!o?.data) return new Uint8Array();
    let out = o.data;
    const how = [].concat(this.get(o.v.Filter) ?? []).map((f) => this.get(f)?.v), extra = [].concat(this.get(o.v.DecodeParms) ?? []).map((p) => this.get(p));
    for (const [k, f] of how.entries()) {
      if (f === "FlateDecode" || f === "Fl") { const done = await inflate(out, "deflate"); out = straighten(done.length ? done : await inflate(out.subarray(2), "deflate-raw"), extra[k], this); }
      else if (f === "ASCII85Decode" || f === "A85") out = from85(latin(out));
      else if (f === "ASCIIHexDecode" || f === "AHx") out = raw(new Reader("<" + latin(out).replace(/>.*/s, "") + ">").next());
      else return new Uint8Array(); // a picture, or a way of packing that text hardly ever uses
    }
    return out;
  }
}
function from85(s) {
  const out = [];
  let group = [];
  const put = (n) => { while (group.length < 5) group.push(84); let v = group.reduce((a, b) => a * 85 + b, 0); const four = []; for (let k = 0; k < 4; k++) { four.unshift(v % 256); v = Math.floor(v / 256); } out.push(...four.slice(0, n)); group = []; };
  for (const c of s.replace(/^\s*<~/, "")) {
    if (c === "~") break;
    if (c === "z" && !group.length) { out.push(0, 0, 0, 0); continue; }
    if (c < "!" || c > "u") continue;
    group.push(c.charCodeAt(0) - 33);
    if (group.length === 5) put(4);
  }
  if (group.length > 1) put(group.length - 1);
  return Uint8Array.from(out);
}
/* Undoes the row filters that make tables of numbers pack better. */
function straighten(data, p, file) {
  if (!(file.get(p?.Predictor) >= 10)) return data;
  const size = Math.max(1, ((file.get(p.Colors) || 1) * (file.get(p.BitsPerComponent) || 8)) >> 3), wide = (file.get(p.Columns) || 1) * size, rows = Math.floor((data.length + wide) / (wide + 1)), out = new Uint8Array(rows * wide);
  for (let y = 0; y < rows; y++) for (let x = 0; x < wide; x++) {
    const kind = data[y * (wide + 1)], v = data[y * (wide + 1) + 1 + x] || 0, a = x >= size ? out[y * wide + x - size] : 0, b = y ? out[(y - 1) * wide + x] : 0, c = y && x >= size ? out[(y - 1) * wide + x - size] : 0;
    const q = a + b - c, pa = Math.abs(q - a), pb = Math.abs(q - b), pc = Math.abs(q - c);
    out[y * wide + x] = v + [0, a, b, (a + b) >> 1, pa <= pb && pa <= pc ? a : pb <= pc ? b : c][kind];
  }
  return out;
}

/* ---------- letters ---------- */
const NAMES = { space: " ", exclam: "!", quotedbl: '"', numbersign: "#", dollar: "$", percent: "%", ampersand: "&", quotesingle: "'", quoteright: "’", quoteleft: "‘", parenleft: "(", parenright: ")", asterisk: "*", plus: "+", comma: ",", hyphen: "-", minus: "-", period: ".", slash: "/",
  colon: ":", semicolon: ";", less: "<", equal: "=", greater: ">", question: "?", at: "@", bracketleft: "[", backslash: "\\", bracketright: "]", underscore: "_", braceleft: "{", bar: "|", braceright: "}", asciitilde: "~", asciicircum: "^", grave: "`", bullet: "•", periodcentered: "·", openbullet: "◦",
  endash: "–", emdash: "—", ellipsis: "…", quotedblleft: "“", quotedblright: "”", quotedblbase: "„", quotesinglbase: "‚", guillemotleft: "«", guillemotright: "»", fi: "fi", fl: "fl", ff: "ff", ffi: "ffi", ffl: "ffl", ae: "æ", AE: "Æ", oe: "œ", OE: "Œ", oslash: "ø", Oslash: "Ø", germandbls: "ß",
  dotlessi: "ı", degree: "°", copyright: "©", registered: "®", trademark: "™", Euro: "€", sterling: "£", multiply: "×", nbspace: " ", section: "§", eth: "ð", thorn: "þ", lslash: "ł", Lslash: "Ł",
  ...Object.fromEntries("zero one two three four five six seven eight nine".split(" ").map((n, i) => [n, String(i)])) };
const ACCENTS = { grave: "\u0300", acute: "\u0301", circumflex: "\u0302", tilde: "\u0303", dieresis: "\u0308", ring: "\u030a", cedilla: "\u0327", caron: "\u030c", breve: "\u0306", macron: "\u0304", ogonek: "\u0328", dotaccent: "\u0307", hungarumlaut: "\u030b" };
function letter(name) {
  const base = name.replace(/\..*/, "");
  if (NAMES[base]) return NAMES[base];
  if (/^[A-Za-z]$/.test(base)) return base;
  const m = /^([A-Za-z])([a-z]+)$/.exec(base), code = /^(?:uni([0-9A-F]{4})|u([0-9A-F]{4,6}))$/.exec(base);
  if (m && ACCENTS[m[2]]) return (m[1] + ACCENTS[m[2]]).normalize("NFC");
  return code ? String.fromCodePoint(Math.min(parseInt(code[1] || code[2], 16), 0x10ffff)) : "";
}
const wide = (s) => { let out = ""; for (let i = 0; i + 1 < s.length; i += 2) out += String.fromCharCode(s.charCodeAt(i) * 256 + s.charCodeAt(i + 1)); return out; };
const code = (s) => { let n = 0; for (const c of s) n = n * 256 + c.charCodeAt(0); return n; };
function table(text) {
  const map = new Map(), r = new Reader(text);
  let size = 0, list = [];
  for (let x; (x = r.next()) !== undefined;) {
    if (!(x instanceof Op)) { list.push(x); continue; }
    if (x.v === "endcodespacerange") size = list.at(-1)?.length || size;
    if (x.v === "endbfchar") for (let k = 0; k + 1 < list.length; k += 2) if (typeof list[k + 1] === "string") map.set(code(list[k]), wide(list[k + 1]));
    if (x.v === "endbfrange") for (let k = 0; k + 2 < list.length; k += 3) {
      const [a, b, to] = [code(list[k]), code(list[k + 1]), list[k + 2]];
      for (let c = a; c <= b && c - a < 65536; c++) {
        if (Array.isArray(to)) { if (typeof to[c - a] === "string") map.set(c, wide(to[c - a])); }
        else { const t = wide(to); map.set(c, t.slice(0, -1) + String.fromCharCode(t.charCodeAt(t.length - 1) + c - a)); }
      }
    }
    list = [];
  }
  return { map, size };
}
const ONE = { WinAnsiEncoding: new TextDecoder("windows-1252"), MacRomanEncoding: new TextDecoder("macintosh") };
async function font(file, ref) {
  const f = file.get(ref) || {}, get = (x) => file.get(x), type = get(f.Subtype)?.v, inner = type === "Type0" ? get([].concat(get(f.DescendantFonts))[0]) || {} : f;
  const about = get(inner.FontDescriptor) || {}, name = get(f.BaseFont)?.v || "", { map, size } = f.ToUnicode instanceof Ref ? table(latin(await file.data(f.ToUnicode))) : { map: new Map(), size: 0 };
  const out = { bold: /bold|black|heavy|demi|semib|CMBX|SFBX/i.test(name) || get(about.FontWeight) >= 600 || !!(get(about.Flags) & 262144), widths: new Map(), usual: 500, step: 1, scale: 0.001, map: (c) => map.get(c) };
  if (type === "Type0") {
    out.step = size || 2;
    out.usual = get(inner.DW) ?? 1000;
    const w = get(inner.W) || [];
    for (let k = 0; k < w.length;) {
      const a = get(w[k]), b = get(w[k + 1]);
      if (Array.isArray(b)) { b.forEach((x, n) => out.widths.set(a + n, get(x))); k += 2; }
      else { for (let c = a; c <= b && c - a < 65536; c++) out.widths.set(c, get(w[k + 2])); k += 3; }
    }
    return out;
  }
  const enc = get(f.Encoding), base = ONE[(enc instanceof Name ? enc : get(enc?.BaseEncoding))?.v] || ONE.WinAnsiEncoding, names = new Map();
  let at = 0;
  for (const x of get(enc?.Differences) || []) if (typeof x === "number") at = x; else if (x instanceof Name) names.set(at++, letter(x.v));
  const symbols = /symbol|wingdings|dingbat/i.test(name);
  out.map = (c) => map.get(c) ?? names.get(c) ?? (symbols ? "•" : base.decode(Uint8Array.of(c)));
  out.usual = get(about.MissingWidth) || 500;
  if (type === "Type3") out.scale = Math.abs(get(f.FontMatrix)?.[0] || 0.001);
  (get(f.Widths) || []).forEach((w, n) => out.widths.set((get(f.FirstChar) || 0) + n, get(w)));
  return out;
}

/* ---------- a page ---------- */
const times = (a, b) => [a[0] * b[0] + a[1] * b[2], a[0] * b[1] + a[1] * b[3], a[2] * b[0] + a[3] * b[2], a[2] * b[1] + a[3] * b[3], a[4] * b[0] + a[5] * b[2] + b[4], a[4] * b[1] + a[5] * b[3] + b[5]];
async function draw(file, text, res, start, out, fonts, deep = 0) {
  const r = new Reader(text), kept = [];
  let g = { m: start, font: null, size: 0, gap: 0, word: 0, stretch: 1, lead: 0, rise: 0 }, t = [1, 0, 0, 1, 0, 0], line = t, args = [];
  const show = (s) => {
    const f = g.font;
    if (!f || typeof s !== "string") return;
    for (let i = 0; i + f.step <= s.length; i += f.step) {
      const c = code(s.slice(i, i + f.step)), w = (f.widths.get(c) ?? f.usual) * f.scale, at = times([g.size * g.stretch, 0, 0, g.size, 0, g.rise], times(t, g.m)), found = f.map(c), size = Math.hypot(at[2], at[3]);
      if (found === undefined) out.unknown++;
      else if (Math.abs(at[1]) <= 0.2 * Math.abs(at[0]) && out.length < 200000) out.push({ x: at[4], x1: at[4] + w * at[0], y: at[5], size, t: found.replace(/[\ufb00-\ufb06]/g, (l) => l.normalize("NFKC")).replace(/[\uf000-\uf8ff]/g, "•"), bold: f.bold });
      t = times([1, 0, 0, 1, (w * g.size + g.gap + (f.step === 1 && c === 32 ? g.word : 0)) * g.stretch, 0], t);
    }
  };
  const down = (x, y) => { line = times([1, 0, 0, 1, x, y], line); t = line; };
  const num = (k) => (typeof args.at(k) === "number" ? args.at(k) : 0);
  for (let x; (x = r.next()) !== undefined;) {
    if (!(x instanceof Op)) { args.push(x); if (args.length > 200) args.shift(); continue; }
    switch (x.v) {
      case "q": kept.push({ ...g }); break;
      case "Q": g = kept.pop() || g; break;
      case "cm": g.m = times([-6, -5, -4, -3, -2, -1].map(num), g.m); break;
      case "BT": t = line = [1, 0, 0, 1, 0, 0]; break;
      case "Tf": { const ref = file.get(res.Font)?.[args.at(-2)?.v], key = ref instanceof Ref ? ref.n : ref; if (!fonts.has(key)) fonts.set(key, await font(file, ref)); g.font = fonts.get(key); g.size = num(-1); break; }
      case "Td": down(num(-2), num(-1)); break;
      case "TD": g.lead = -num(-1); down(num(-2), num(-1)); break;
      case "Tm": t = line = [-6, -5, -4, -3, -2, -1].map(num); break;
      case "T*": down(0, -g.lead); break;
      case "Tc": g.gap = num(-1); break;
      case "Tw": g.word = num(-1); break;
      case "Tz": g.stretch = num(-1) / 100; break;
      case "TL": g.lead = num(-1); break;
      case "Ts": g.rise = num(-1); break;
      case "Tj": show(args.at(-1)); break;
      case "'": down(0, -g.lead); show(args.at(-1)); break;
      case '"': g.word = num(-3); g.gap = num(-2); down(0, -g.lead); show(args.at(-1)); break;
      case "TJ": for (const p of [].concat(args.at(-1) ?? [])) if (typeof p === "number") t = times([1, 0, 0, 1, (-p / 1000) * g.size * g.stretch, 0], t); else show(p); break;
      case "Do": {
        const ref = file.get(res.XObject)?.[args.at(-1)?.v], form = file.get(ref);
        if (file.get(form?.Subtype)?.v === "Form" && deep < 6) await draw(file, latin(await file.data(ref)), file.get(form.Resources) || res, times((file.get(form.Matrix) || [1, 0, 0, 1, 0, 0]).map((v) => file.get(v)), g.m), out, fonts, deep + 1);
        break;
      }
      case "BI": { const end = /\sEI(?=\s)/g; end.lastIndex = r.i; r.i = end.exec(r.s) ? end.lastIndex : r.s.length; break; }
    }
    args = [];
  }
}
function pages(file) {
  const out = [], seen = new Set();
  const walk = (ref, from) => {
    const p = file.get(ref);
    if (!p || seen.has(p) || out.length >= 15) return;
    seen.add(p);
    const own = { Resources: file.get(p.Resources) || from.Resources, MediaBox: file.get(p.MediaBox) || from.MediaBox };
    if (p.Kids) for (const k of file.get(p.Kids) || []) walk(k, own); else out.push({ ...p, ...own });
  };
  walk(file.get(file.root)?.Pages, {});
  if (!out.length) for (const o of file.all.values()) if (o.v?.Type?.v === "Page") walk(o.v, {});
  return out;
}

/* ---------- from letters to lines ---------- */
const BULLET = /^[•●▪■◦‣∙○◆➢➤✓✔►–*·-]$/;
const ARABIC = /[\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufeff]/;
/* Pieces of text that stand together. A wide gap starts a new piece. */
export function pieces(glyphs) {
  const rows = [], out = [];
  for (const g of glyphs.filter((x) => x.t && x.size > 1).sort((a, b) => b.y - a.y)) {
    const row = rows.at(-1);
    if (row && row.y - g.y < 0.35 * Math.min(row.size, g.size)) row.list.push(g); else rows.push({ y: g.y, size: g.size, list: [g] });
  }
  for (const [n, row] of rows.entries()) {
    let p = null, last = null, blank = false;
    for (const g of row.list.sort((a, b) => a.x - b.x)) {
      if (!g.t.trim()) { blank = true; continue; }
      if (last && last.t === g.t && Math.abs(last.x - g.x) < 0.12 * g.size) continue; // drawn twice to look bold
      const gap = last ? g.x - last.x1 : 0, far = gap > 1.6 * g.size && !(p && BULLET.test(p.text));
      if (!p || far) out.push((p = { text: "", x: g.x, y: row.y, size: 0, heavy: 0, row: n, n: 0 }));
      else if (blank || gap > 0.17 * g.size) p.text += " ";
      p.text += g.t; p.x1 = g.x1; p.size = Math.max(p.size, g.size); p.heavy += g.bold ? 1 : 0; p.n++;
      last = g; blank = false;
    }
  }
  for (const p of out) {
    p.bold = p.heavy > 0.6 * p.n;
    p.size = Math.round(p.size * 10) / 10;
    p.text = p.text.normalize("NFC").replace(/\s+/g, " ").trim();
    if ((p.text.match(new RegExp(ARABIC, "g")) || []).length > p.text.length / 3) p.text = p.text.split(" ").reverse().map((w) => (ARABIC.test(w) ? [...w].reverse().join("").normalize("NFKC") : w)).join(" "); // drawn from the left, read from the right
  }
  return out;
}
const YEARS = /\b(19|20)\d\d\b/;
/* Where a second column starts, or 0. Dates or labels beside the text they belong to aren't a column. */
export function gutter(list, width) {
  let best = 0, most = 0;
  for (const g of new Set(list.map((p) => Math.round(p.x)))) {
    if (g < 0.2 * width || g > 0.75 * width) continue;
    const right = list.filter((p) => p.x >= g - 2), left = list.filter((p) => p.x < g - 2 && p.x1 < g + 1), at = right.filter((p) => Math.abs(p.x - g) < 3).length;
    if (left.length < 5 || right.length < 5 || at < 5 || at < 0.35 * right.length || list.length - left.length - right.length > 0.15 * list.length) continue;
    const beside = left.filter((p) => right.some((q) => q.row === p.row)).length / left.length;
    if (left.filter((p) => YEARS.test(p.text)).length > 0.4 * left.length || right.filter((p) => YEARS.test(p.text)).length > 0.6 * right.length || (beside > 0.9 && left.length * 2.5 < right.length)) continue;
    if (at > most) { most = at; best = g; }
  }
  return best;
}
const FOOT = /^(page )?\d+( ?(of|\/|sur) ?\d+)?$/i;
/* {blocks: lists of lines in reading order, links}. A line is {text, x, x1, size, bold, right}; a tab stands for a wide gap. */
export async function readPdf(bytes) {
  const file = await new File_().open(bytes), fonts = new Map(), blocks = [[], [], []], links = [];
  let seen = 0, unknown = 0, footed = false;
  for (const [page, p] of pages(file).entries()) {
    const glyphs = Object.assign([], { unknown: 0 }), parts = [], inside = file.get(p.Contents);
    for (const c of Array.isArray(inside) ? inside : [p.Contents]) if (c instanceof Ref) parts.push(latin(await file.data(c)));
    await draw(file, parts.join("\n"), p.Resources || {}, [1, 0, 0, 1, 0, 0], glyphs, fonts);
    for (const a of file.get(p.Annots) || []) { const url = file.get(file.get(file.get(a)?.A)?.URI); if (typeof url === "string") links.push(url); }
    seen += glyphs.length; unknown += glyphs.unknown;
    const box = (p.MediaBox || [0, 0, 612, 792]).map((x) => file.get(x)), width = box[2] - box[0];
    const list = pieces(glyphs.map((g) => ({ ...g, x: g.x - box[0], x1: g.x1 - box[0] }))).filter((x) => { const foot = FOOT.test(x.text) && x.y < box[1] + 0.1 * (box[3] - box[1]); if (foot && /page/i.test(x.text)) footed = true; return !foot; });
    const g = gutter(list, width), low = Math.max(...list.filter((x) => g && (x.x >= g - 2 || x.x1 < g + 1)).map((x) => x.y), -Infinity);
    const narrow = g > width / 2 ? (x) => x.x >= g - 2 : (x) => x.x1 < g + 1;
    const flows = g ? [list.filter((x) => x.y > low), list.filter((x) => x.y <= low && narrow(x)), list.filter((x) => x.y <= low && !narrow(x))] : [[], [], list];
    for (const [k, flow] of flows.entries()) {
      const right = Math.max(...flow.map((x) => x.x1), 0), rows = new Map();
      for (const x of flow) rows.set(x.row, [...(rows.get(x.row) || []), x]);
      for (const row of rows.values()) blocks[k].push({ text: row.map((x) => x.text).join("\t"), x: row[0].x, x1: row.at(-1).x1, y: row[0].y, size: Math.max(...row.map((x) => x.size)), bold: row[0].bold, right, page });
    }
  }
  if (seen < 40) throw new Error(unknown > seen ? "The letters in that PDF can't be read. Use the Word file, or save it as a PDF again" : "That PDF is a picture, so there's no text to read. Use the Word file, or a PDF saved from it");
  if (unknown > seen) throw new Error("The letters in that PDF can't be read. Use the Word file, or save it as a PDF again");
  return { blocks: blocks.filter((b) => b.length), links: [...new Set(links)], footed };
}
