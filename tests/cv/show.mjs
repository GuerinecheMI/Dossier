/* Shows what is read from a file: node tests/cv/show.mjs file [lines] */
import fs from "node:fs";
import { readPdf } from "../../extension/cv/pdf.js";
import { readFile } from "../../extension/cv/sources.js";
const [, , file, lines] = process.argv, bytes = new Uint8Array(fs.readFileSync(file));
if (lines) for (const b of (await readPdf(bytes)).blocks) { console.log("-----"); for (const l of b) console.log(Math.round(l.x), l.size, l.bold ? "B" : " ", JSON.stringify(l.text)); }
else console.log(JSON.stringify(await readFile(file, bytes), null, 1));
