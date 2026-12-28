/* Copies wllama (llama.cpp for the browser, MIT) into extension/ai/llama, changed so that an extension can run it.

     npm pack @wllama/wllama@4.1.0 && tar xzf wllama-wllama-4.1.0.tgz
     node tools/vendor_llama.mjs package

   wllama builds the code of its workers while it runs and starts them from blob: addresses. An extension may only run code from its own
   files, so the same code is written to files here: worker.js is the main worker, thread.js its helpers. Nothing else is changed. */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const from = process.argv[2], to = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "extension", "ai", "llama");
if (!from) throw new Error("Which folder? node tools/vendor_llama.mjs package");
const { version } = JSON.parse(fs.readFileSync(path.join(from, "package.json"), "utf8"));
let main = fs.readFileSync(path.join(from, "esm", "index.js"), "utf8");
const wasm = fs.readFileSync(path.join(from, "esm", "wasm", "wllama.wasm"));

// The value of a top-level `var NAME = <one string>;`
const constant = (name) => {
  const start = main.indexOf(`var ${name} = `) + `var ${name} = `.length, quote = main[start];
  let end = start + 1;
  while (main[end] !== quote) end += main[end] === "\\" ? 2 : 1;
  return (0, eval)(main.slice(start, end + 1));
};
const swap = (old, now) => { if (main.split(old).length !== 2) throw new Error("wllama changed, look at: " + old.slice(0, 60)); main = main.replace(old, () => now); };

const glue = new TextDecoder().decode(WebAssembly.Module.customSections(await WebAssembly.compile(wasm), "wllama_js")[0]);
const moduleCode = constant("JSPI_STUB") + glue, rpc = constant("RPC_TRANSPORT_WORKER_CODE");
const noGpu = 'try{Object.defineProperty(WorkerNavigator.prototype,"gpu",{get:()=>({requestAdapter:async()=>null})});}catch(e){}';
const note = `/* Made by tools/vendor_llama.mjs from wllama ${version}. Don't edit. MIT licence, see LICENSE in this folder. */\n`;

const worker = [note + "const RUN_OPTIONS = JSON.parse(decodeURIComponent(location.search.slice(1)));", `if (RUN_OPTIONS.noGpu) { ${noGpu} }`, constant("WEBGPU_POLL_PATCH_CODE"),
  `function wModuleInit() { ${moduleCode.replace("var Module", "var ___Module")}; return Module; }`, rpc, constant("LLAMA_CPP_WORKER_CODE")].join(";\n\n");

swap("this.worker = createWorker(completeCode);",
  'this.worker = new Worker(new URL("worker.js?" + encodeURIComponent(JSON.stringify({ ...runOptions, noGpu: !!this.resources.noWebGPU })), import.meta.url), { type: "module" });');
swap('new Blob([RPC_TRANSPORT_WORKER_CODE, ";\\n", moduleCode], {\n            type: "text/javascript"\n          })', 'new URL("thread.js", import.meta.url).href');

fs.mkdirSync(to, { recursive: true });
fs.writeFileSync(path.join(to, "wllama.js"), note + main);
fs.writeFileSync(path.join(to, "worker.js"), worker);
fs.writeFileSync(path.join(to, "thread.js"), [note + rpc, moduleCode].join(";\n"));
fs.writeFileSync(path.join(to, "wllama.wasm"), wasm);
console.log(`wllama ${version} is in ${to}`);
