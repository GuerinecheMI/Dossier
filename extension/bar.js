"use strict";
/* The bar at the bottom of a form that the person checks and submits. It lives in its own shadow root, so the page's look
   and the bar's stay apart. It never presses the page's buttons. */
globalThis.DossierBar ||= (() => {
  const host = document.createElement("div");
  host.style.cssText = "all: initial; position: fixed; left: 0; right: 0; bottom: 0; z-index: 2147483647;";
  host.dossier = true; // form.js looks inside such parts of a page, but not here
  const root = host.attachShadow({ mode: "open" });
  const el = (tag, cls, ...kids) => { const e = document.createElement(tag); if (cls) e.className = cls; e.append(...kids); return e; };
  const css = el("style", "", `
    .bar { display: flex; flex-wrap: wrap; align-items: center; gap: 10px 18px; padding: 12px 20px; background: #0b0d0e; color: #fff; font: 15px/1.4 Bahnschrift, "DIN Alternate", "Segoe UI", sans-serif; }
    .who { font-weight: 600; } .say { flex: 1 1 260px; color: #d5dadd; }
    button { font: inherit; font-weight: 600; border: 0; border-radius: 6px; padding: 9px 16px; cursor: pointer; background: #2a2f33; color: #fff; }
    button.key { background: #ffc800; color: #000; } button:focus-visible { outline: 3px solid #fff; outline-offset: 2px; } button[disabled] { opacity: .6; }
    .list { flex-basis: 100%; display: flex; flex-wrap: wrap; gap: 6px; } .list button { font-weight: 400; padding: 5px 10px; max-width: 34ch; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .guesses { position: absolute; right: 20px; bottom: calc(100% + 14px); box-sizing: border-box; width: 400px; max-width: calc(100vw - 40px); max-height: min(62vh, 560px); overflow: auto; padding: 14px 18px; border-radius: 10px; background: #0b0d0e; color: #fff; font: 15px/1.4 Bahnschrift, "DIN Alternate", "Segoe UI", sans-serif; box-shadow: 0 8px 28px rgb(0 0 0 / .35); }
    .guesses summary { font-weight: 600; cursor: pointer; } .guess { margin-top: 12px; padding: 0 0 0 12px; border-left: 3px solid #ffc800; overflow-wrap: anywhere; }
    .q { color: #d5dadd; } .a { margin: 4px 0 8px; font-weight: 600; white-space: pre-line; } .acts { display: flex; gap: 8px; } .acts button { padding: 6px 12px; }
    .open { box-shadow: inset 0 0 0 2px #ff7a50; }`);
  const ask = (what, id) => chrome.runtime.sendMessage({ type: "bar", what, id }).catch(() => {});
  const button = (label, cls, act) => { const b = el("button", cls, label); b.type = "button"; b.addEventListener("click", async (e) => { if (!e.isTrusted) return; b.disabled = true; await act(); b.disabled = false; }); return b; };
  const count = (n, one, many) => (n === 1 ? `1 ${one}` : `${n} ${many}`);
  // Hovers over the form: each guess with its whole question and its whole answer.
  let folded = false;
  function guesses(list) {
    const box = el("details", "guesses", el("summary", "", count(list.length, "guess to check", "guesses to check")), ...list.map((g) => el("div", "guess",
      el("div", "q", g.label + (g.ai ? " (written by the AI)" : "")), el("div", "a", g.value || ""), el("div", "acts", button("Looks right", "key", () => ask("keep", g.id)), button("Change it", "", () => ask("change", g.id))))));
    box.open = !folded;
    box.addEventListener("toggle", () => { folded = !box.open; });
    return box;
  }
  return (s) => {
    const next = button(s.more ? "Next form" : "Back to Dossier", s.sent ? "key" : "", () => ask("next"));
    const say = s.sent ? "Sent. The site confirmed it." : s.note || [s.open.length && `${count(s.open.length, "field needs", "fields need")} you.`, s.guess.length && `Check the ${s.guess.length === 1 ? "guess" : `${s.guess.length} guesses`} above.`,
      !s.open.length && !s.guess.length && "All filled in."].filter(Boolean).join(" ") + " Then press the page's own submit button.";
    const bar = el("div", "bar", el("span", "who", `${s.title}${s.company ? `, ${s.company}` : ""}`), el("span", "say", say));
    bar.setAttribute("role", "region"); bar.setAttribute("aria-label", "Dossier");
    if (!s.sent) bar.append(button("Fill this page", "", () => ask("fill")));
    bar.append(next);
    if (!s.sent && s.open.length) bar.append(el("div", "list", ...s.open.slice(0, 12).map((f) => button(f.label.slice(0, 80) || "A field without a name", "open", () => ask("reveal", f.id)))));
    root.replaceChildren(css, bar);
    if (!s.sent && s.guess.length) root.append(guesses(s.guess));
    globalThis.DossierSpot?.draw(null); // the card of spot.js would lie on top of it
    globalThis.DossierPointer?.();
    if (!host.isConnected) document.documentElement.append(host);
    document.documentElement.style.scrollPaddingBottom = "140px";
    document.documentElement.style.paddingBottom = `${host.offsetHeight || 140}px`; // so that the end of the page can be scrolled clear of the bar
  };
})();
