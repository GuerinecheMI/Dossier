"use strict";
/* On the page of a job: sees that there is a way to apply, and draws the card that offers to do it. background.js puts it there after
   form.js and page.js. The card presses nothing on the page, and only a real click on it counts. */
globalThis.DossierSpot ||= (() => {
  // ---------- is this one job, with an Apply button or a form? ----------
  function postings() {
    const out = new Set();
    const walk = (x) => { if (!x || typeof x !== "object") return; if ([].concat(x["@type"]).includes("JobPosting") && x.title) out.add(String(x.title).trim()); Object.values(x).forEach(walk); };
    for (const s of document.querySelectorAll('script[type="application/ld+json"]')) try { walk(JSON.parse(s.textContent)); } catch { /* not valid JSON */ }
    return out.size;
  }
  // known: one of the application sites, where the address already says that this is a job.
  function find(known) {
    const s = DossierForm.status();
    if (!s.ready || s.closed || s.already) return null;
    const form = (s.submit || s.next) && s.resume, jobs = postings();
    if (!form && !s.way) return null;
    if (!known) {
      if (jobs > 1 || location.pathname === "/") return null;
      // "Apply now" is also what banks and schools write, so without the mark that search engines read, more has to point at a job.
      if (!jobs && !form && (!/job|career|vacanc|position|opening|recruit|hiring|karriere|stelle|emploi|carri[eè]re|offre|empleo|vacante/i.test(location.href) || DossierForm.way()?.many || !document.querySelector("h1"))) return null;
    }
    const post = readJob();
    post.company ||= document.title.match(/^Job Application for .+ at (.+)$/)?.[1].trim() || ""; // Greenhouse names it nowhere else
    return post.title ? { ...post, at: location.href, form: !!form } : null;
  }

  // ---------- the card ----------
  const host = document.createElement("div");
  host.style.cssText = "all: initial; position: fixed; right: 20px; bottom: 20px; z-index: 2147483647;";
  host.dossier = true; // form.js doesn't look in here
  const root = host.attachShadow({ mode: "open" });
  const el = (tag, cls, ...kids) => { const e = document.createElement(tag); if (cls) e.className = cls; e.append(...kids); return e; };
  const css = el("style", "", `
    .card { box-sizing: border-box; width: 360px; max-width: calc(100vw - 40px); padding: 16px 18px; border-radius: 10px; background: #0b0d0e; color: #fff; font: 15px/1.4 Bahnschrift, "DIN Alternate", "Segoe UI", sans-serif; box-shadow: 0 8px 28px rgb(0 0 0 / .35); }
    .title { font-weight: 600; overflow-wrap: anywhere; } p { margin: 6px 0 0; color: #d5dadd; }
    .acts { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px; }
    button { font: inherit; font-weight: 600; border: 0; border-radius: 6px; padding: 8px 14px; cursor: pointer; background: #2a2f33; color: #fff; }
    button.key { background: #ffc800; color: #000; } button:focus-visible { outline: 3px solid #fff; outline-offset: 2px; } button[disabled] { opacity: .6; }`);
  const ask = (what) => chrome.runtime.sendMessage({ type: "spot", what }).catch(() => null);
  const button = (label, cls, act) => { const b = el("button", cls, label); b.type = "button"; b.addEventListener("click", async (e) => { if (!e.isTrusted) return; clearInterval(timer); b.disabled = true; await act(); b.disabled = false; }); return b; };
  let timer = null;

  function draw(s) {
    clearInterval(timer);
    if (!s) return host.remove();
    const card = el("div", "card"), acts = el("div", "acts"), say = el("p", "", s.text || "");
    card.setAttribute("role", "region"); card.setAttribute("aria-label", "Dossier");
    say.setAttribute("role", "status");
    card.append(el("div", "title", s.title + (s.company ? `, ${s.company}` : "")), say, acts);
    const away = button(s.offer ? "Not now" : "Close", "", async () => { await ask("dismiss"); draw(null); });
    if (s.working) acts.append(button("Stop", "", () => ask("stop")));
    else if (!s.offer) acts.append(...(s.open ? [button("Open Dossier", "key", () => ask("open"))] : []), away);
    else if (!s.ready) { say.textContent = "Dossier can apply here for you, once your profile is finished."; acts.append(button("Finish my profile", "key", () => ask("open")), away); }
    else {
      const how = s.send ? "Dossier fills in the form and sends it." : "Dossier fills in the form. You check it and press submit.";
      say.textContent = `${s.maybe ? "You had a form for this job open before, so you may have applied already." : `${s.form ? "Application form" : "Apply button"} found. Match ${s.score} of 100.`} ${how}`;
      acts.append(button(s.maybe ? "Apply anyway" : "Apply for me", "key", () => ask("apply")), button("Save job", "", async () => { say.textContent = (await ask("save")) || "It couldn't be saved. Is Dossier running?"; }), away);
      if (s.auto) { // counts only while the person has the page in front of them
        let left = 5;
        const tell = () => { say.textContent = `${s.form ? "Application form" : "Apply button"} found. Match ${s.score} of 100. Starting in ${left} seconds. ${how}`; };
        tell();
        timer = setInterval(() => { if (document.visibilityState !== "visible") return; left -= 1; if (left > 0) return tell(); clearInterval(timer); ask("auto"); }, 1000);
      }
    }
    root.replaceChildren(css, card);
    if (!host.isConnected) document.documentElement.append(host);
  }
  return { find, draw };
})();
