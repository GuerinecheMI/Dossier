"use strict";
/* The pointer that goes from field to field while Dossier fills in a form in front of the person. It is only a drawing: it can't be
   clicked, and it presses nothing. Called with a place it moves there, called with nothing it goes away. */
globalThis.DossierPointer ||= (() => {
  const host = document.createElement("div");
  host.style.cssText = "all: initial; position: fixed; left: 0; top: 0; z-index: 2147483646; pointer-events: none;";
  host.dossier = true;
  host.setAttribute("aria-hidden", "true");
  const root = host.attachShadow({ mode: "open" });
  root.innerHTML = `<style>
    .at { position: fixed; left: 0; top: 0; transition: transform .28s cubic-bezier(.3, .7, .2, 1); }
    svg { display: block; filter: drop-shadow(0 2px 3px rgb(0 0 0 / .45)); }
    .ring { position: absolute; left: -15px; top: -15px; width: 30px; height: 30px; border-radius: 50%; border: 3px solid #ffc800; opacity: 0; }
    .ring.go { animation: go .38s .24s ease-out; }
    @keyframes go { from { transform: scale(.3); opacity: 1; } to { transform: scale(1.3); opacity: 0; } }
    @media (prefers-reduced-motion: reduce) { .at { transition: none; } .ring.go { animation: none; } }
  </style><div class="at"><div class="ring"></div><svg width="26" height="30" viewBox="0 0 26 30"><path d="M2 2v22l6-5.500 4 9 4.500-2-4-8.800H21z" fill="#ffc800" stroke="#000" stroke-width="2" stroke-linejoin="round"/></svg></div>`;
  const at = root.querySelector(".at"), ring = root.querySelector(".ring");
  at.style.transform = `translate(${innerWidth / 2}px, ${innerHeight / 2}px)`;
  return (to) => {
    if (!to) return host.remove();
    if (!host.isConnected) { document.documentElement.append(host); at.getBoundingClientRect(); } // drawn once where it was, so that it moves from there
    at.style.transform = `translate(${to.x}px, ${to.y}px)`;
    ring.classList.remove("go"); ring.getBoundingClientRect(); ring.classList.add("go");
  };
})();
