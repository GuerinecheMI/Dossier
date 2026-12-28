/* Runs before the first paint, so a chosen theme never flashes. */
try { const t = localStorage.getItem("dossier.theme"); if (t) document.documentElement.dataset.theme = t; } catch { /* private window */ }
