/* The text of a Word file, one line for each paragraph. */
const plain = (s) => s.replace(/&(?:#x([0-9a-f]+)|#(\d+)|(amp|lt|gt|quot|apos));/gi, (_, x, d, n) => (n ? { amp: "&", lt: "<", gt: ">", quot: '"', apos: "'" }[n] : String.fromCodePoint(Math.min(x ? parseInt(x, 16) : +d, 0x10ffff))));

export async function readDocx(files) {
  const read = async (name) => (await files.find((f) => f.name === name)?.read()) || "";
  const body = await read("word/document.xml"), lines = [], links = [];
  if (!body) throw new Error("That Word file is damaged");
  const heads = files.filter((f) => /^word\/header\d*\.xml$/.test(f.name));
  for (const xml of [...(await Promise.all(heads.map((f) => f.read()))), body]) {
    // Shapes are stored twice, the second time for old versions of Word.
    for (const part of xml.replace(/<mc:Fallback[\s\S]*?<\/mc:Fallback>/g, "").split(/<w:p(?=[ >])/).slice(1)) {
      let text = "", heavy = 0, all = 0, size = 0;
      const list = /<w:numPr\b/.test(part) && !/<w:numId w:val="0"/.test(part);
      for (const [run] of part.matchAll(/<w:r(?=[ >])[\s\S]*?<\/w:r>/g)) {
        let t = "";
        for (const m of run.matchAll(/<w:t(?: [^>]*)?>([^<]*)<\/w:t>|<w:(tab|br|cr|noBreakHyphen)\b(?![^>]*w:pos)/g)) t += m[1] !== undefined ? plain(m[1]) : m[2] === "tab" ? "\t" : m[2] === "noBreakHyphen" ? "-" : "\n";
        text += t; all += t.length;
        if (/<w:b(?: w:val="(?:1|true|on)")?\s*\/>/.test(run)) heavy += t.length;
        size = Math.max(size, +(/<w:sz w:val="(\d+)"/.exec(run)?.[1] || 0) / 2);
      }
      const title = /<w:pStyle w:val="[^"]*(heading|title|titre)/i.test(part);
      for (const t of text.split("\n")) if (t.trim()) lines.push({ text: (list ? "• " : "") + t.replace(/\t+/g, "\t").trim(), bold: title || heavy > 0.6 * all, size });
    }
  }
  for (const f of files) if (/^word\/_rels\/.*\.rels$/.test(f.name)) for (const m of (await f.read()).matchAll(/Target="((?:https?|mailto):[^"]+)"/g)) links.push(plain(m[1]));
  return { blocks: [lines], links };
}
