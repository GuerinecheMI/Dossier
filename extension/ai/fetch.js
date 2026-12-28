/* Downloads a model to the extension's storage. A worker of its own, because only a worker can write a file piece by piece.
   A download that stopped halfway carries on where it was. */
"use strict";
importScripts("models.js");

onmessage = async ({ data: which }) => {
  let out;
  try {
    const { url, size } = DossierModels.MODELS[which];
    await DossierModels.remove(which);
    out = await (await (await DossierModels.folder()).getFileHandle(which + ".gguf", { create: true })).createSyncAccessHandle();
    let have = out.getSize();
    if (have > size) { out.truncate(0); have = 0; }
    if (have < size) {
      const res = await fetch(url, { headers: have ? { Range: `bytes=${have}-` } : {}, credentials: "omit", referrerPolicy: "no-referrer" });
      if (!res.ok) throw new Error(`The download was refused (${res.status}). Try again later`);
      if (have && res.status !== 206) { out.truncate(0); have = 0; }
      let told = 0;
      for (const reader = res.body.getReader(); ;) {
        const { done, value } = await reader.read();
        if (done) break;
        if (have + value.length > size) throw new Error("The file isn't the size it should be");
        out.write(value, { at: have });
        have += value.length;
        if (Date.now() - told > 500) { told = Date.now(); out.flush(); postMessage({ have }); }
      }
      if (have !== size) throw new Error("The download stopped halfway. Press Download to carry on");
    }
    out.flush(); out.close();
    postMessage({ have, done: true });
  } catch (e) {
    try { out?.flush(); out?.close(); } catch { /* the disk is full */ }
    postMessage({ error: e.name === "QuotaExceededError" ? "There isn't enough free space on this drive" : e instanceof TypeError ? "The download stopped. Check the connection and press Download to carry on" : e.message });
  }
};
