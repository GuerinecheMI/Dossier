/* Prints the invented CVs to PDF with Chromium. node tests/cv/make.cjs. The results are kept in tests/cv/files. */
const { chromium } = require(process.env.PLAYWRIGHT || "playwright"), path = require("path"), fs = require("fs");
(async () => {
  const { linkedinHtml, cvHtml, sideHtml } = await import("./samples.mjs"), b = await chromium.launch(), p = await b.newPage(), to = path.join(__dirname, "files");
  fs.mkdirSync(to, { recursive: true });
  for (const [name, html] of Object.entries({ linkedin: linkedinHtml, cv: cvHtml, columns: sideHtml })) { await p.setContent(html); await p.pdf({ path: path.join(to, name + ".pdf"), preferCSSPageSize: true }); }
  await b.close();
})();
