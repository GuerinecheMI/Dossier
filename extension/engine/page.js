/* Runs first on Dossier's page in the full extension. The extension's worker answers what the page asks for, but it doesn't look after a
   page that was opened before it was ready, or that was reloaded with Ctrl+Shift+R. Such a page loads itself once more. */
(() => {
  "use strict";
  if (navigator.serviceWorker.controller) return;
  const tries = Number(sessionStorage.getItem("dossier.tries") || 0);
  if (tries > 20) return;
  sessionStorage.setItem("dossier.tries", tries + 1);
  window.stop();
  setTimeout(() => location.reload(), tries ? 250 : 50);
})();
addEventListener("load", () => sessionStorage.removeItem("dossier.tries"));
// The first page after a rest waits a few seconds for the program inside the extension, so it says so.
addEventListener("DOMContentLoaded", () => setTimeout(() => {
  const main = document.getElementById("main");
  if (!main || main.firstChild) return;
  const note = Object.assign(document.createElement("p"), { className: "quiet", role: "status", textContent: "Opening Dossier" });
  note.style.cssText = "margin: 22vh auto 0; text-align: center;";
  main.append(note);
  new MutationObserver((_, watch) => { if (main.children.length > 1) { note.remove(); watch.disconnect(); } }).observe(main, { childList: true });
}, 300));
