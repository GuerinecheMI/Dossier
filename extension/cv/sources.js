/* One file in, facts out. */
import { readDocx } from "./docx.js";
import { fromExport, fromPdf, isExport, isLinkedin } from "./linkedin.js";
import { readPdf } from "./pdf.js";
import { readCv, textBlocks } from "./read.js";
import { unzip } from "./zip.js";

const some = (f) => ["full_name", "email", "skills", "experience", "projects", "education"].some((k) => f[k]?.length > 0);
/* {from, facts}. Throws an Error whose message can be shown. */
export async function readFile(name, bytes) {
  if (bytes.length > 60_000_000) throw new Error("That file is too big");
  const starts = String.fromCharCode(...bytes.subarray(0, 1024));
  let from = "your old CV", facts;
  if (starts.includes("%PDF-")) {
    const doc = await readPdf(bytes);
    if (isLinkedin(doc)) { from = "LinkedIn"; facts = fromPdf(doc); } else facts = readCv(doc);
  } else if (starts.startsWith("PK")) {
    const files = unzip(bytes);
    if (isExport(files)) { from = "LinkedIn"; facts = await fromExport(files); }
    else if (files.some((f) => f.name === "word/document.xml")) facts = readCv(await readDocx(files));
    else throw new Error("That zip isn't a LinkedIn export or a Word file");
  } else if (starts.startsWith("\xd0\xcf\x11\xe0")) throw new Error("That's an old Word file. Save it as .docx or PDF first");
  else if (/\.(txt|md)$/i.test(name) && !starts.includes("\0")) facts = readCv(textBlocks(new TextDecoder().decode(bytes)));
  else throw new Error("Use a PDF, a Word file, a text file or LinkedIn's zip");
  if (!some(facts)) throw new Error("Nothing in that file looks like a CV");
  return { from, facts };
}
export function readText(text) {
  const facts = readCv(textBlocks(text));
  if (!some(facts)) throw new Error("Nothing in that text looks like a CV");
  return { from: "your text", facts };
}
