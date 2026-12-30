/* Reads what is on a LinkedIn page the person is looking at. The side panel runs it in the tab, so it has to stand on its own.
   It only reads: nothing is clicked, scrolled, typed or asked of LinkedIn. It goes by headings and links, which change less often than class names.
   Returns {kind: "job"}, {kind: "posts"}, {kind: "person"}, {kind: "company"} or null. */
function readLinkedIn() {
  const text = (el) => (el ? el.innerText || "" : "").replace(/[ \t\u00a0]+/g, " ").replace(/ ?\n\s*/g, "\n").trim();
  const lines = (el) => text(el).split("\n").map((l) => l.trim()).filter(Boolean);
  const visible = (el) => { const r = el.getBoundingClientRect(); return !!(r.width && r.height && r.bottom > 0 && r.top < innerHeight); };
  const profile = (a) => {
    const m = /^\/in\/([^/]+)/.exec(new URL(a.getAttribute("href") || "", location.href).pathname);
    return m ? `https://www.linkedin.com/in/${m[1]}/` : "";
  };
  const emails = (t) => [...new Set((t.match(/[A-Za-z0-9._+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+/g) || []).filter((e) => !/@linkedin\.com$/i.test(e)))].slice(0, 5);
  const heading = (re) => [...document.querySelectorAll("h1, h2, h3")].find((h) => re.test(text(h)));
  // The nearest box around a heading that holds more than the heading.
  const around = (h) => {
    let box = h && h.parentElement;
    while (box && box !== document.body && text(box).length < text(h).length + 40) box = box.parentElement;
    return box === document.body ? null : box;
  };
  const NOISE = /^(•|·)?\s*(1st|2nd|3rd\+?|\d(er|e)|message|connect|follow|job poster|verified)$|degree connection|mutual connection|is verified|^view /i;
  const tidyName = (s) => s.replace(/\s*[•·].*$/, "").replace(/\s+(1st|2nd|3rd\+?)$/, "").trim();
  const path = location.pathname;

  if (/^\/in\/[^/]+\/?$/.test(path)) {
    const h = document.querySelector("main h1") || document.querySelector("h1");
    if (!h) return null;
    let box = h.parentElement, role = "";
    for (let up = 0; box && up < 5 && !role; up++, box = box.parentElement) {
      const all = lines(box), at = all.findIndex((l) => l.startsWith(text(h)));
      role = all.slice(at + 1).find((l) => l.length > 8 && !NOISE.test(l) && !/^\(.*\)$/.test(l)) || "";
    }
    return { kind: "person", url: profile({ getAttribute: () => path }), name: tidyName(text(h)), role: role.slice(0, 160) };
  }

  // A company's About page names its website, which is where a careers address can be looked up.
  if (/^\/company\/[^/]+\/about\/?$/.test(path)) {
    const h = document.querySelector("main h1") || document.querySelector("h1");
    const label = [...document.querySelectorAll("dt, h3")].find((el) => /^(website|site web|الموقع الإلكتروني)$/i.test(text(el)));
    const site = label?.nextElementSibling?.querySelector("a[href]") || (label?.nextElementSibling?.matches("a[href]") ? label.nextElementSibling : null);
    // LinkedIn may send outside links through itself. The words of the link are then the address.
    const address = site && /(^|\.)linkedin\.com$/.test(new URL(site.href).hostname) ? text(site).split(/\s/)[0].replace(/^(?!https?:)/, "https://") : site?.href;
    return h && site ? { kind: "company", name: text(h), website: address } : null;
  }

  const id = (/^\/jobs\/view\/(?:[^/]*-)?(\d+)/.exec(path) || [])[1] || (path.startsWith("/jobs") ? new URLSearchParams(location.search).get("currentJobId") : "");
  if (id && /^\d+$/.test(id)) {
    const about = heading(/^(about the job|à propos de l.offre d.emploi|description du poste)/i);
    const body = document.querySelector("#job-details") || around(about);
    if (!body) return null;
    const description = text(body).replace(about ? text(about) : "", "").trim();
    // The title: the link to this very posting, or else the page's main heading.
    const link = [...document.querySelectorAll(`a[href*="/jobs/view/${id}"]`)].find((a) => text(a));
    const h = document.querySelector("main h1") || document.querySelector("h1");
    const title = lines(link || h)[0] || "";
    let top = (link || h)?.parentElement, company = "", place = "";
    for (let up = 0; top && up < 6 && !(company && place); up++, top = top.parentElement) {
      if (top.contains(body)) break;
      company ||= [...top.querySelectorAll('a[href*="/company/"]')].map((a) => lines(a)[0]).find(Boolean) || "";
      place ||= (lines(top).find((l) => l.includes(" · ") && !l.startsWith(title)) || "").split(" · ")[0];
    }
    const team = around(heading(/meet the hiring team|hiring team|équipe de recrutement|job poster/i));
    const people = {};
    for (const a of team ? team.querySelectorAll('a[href*="/in/"]') : []) {
      const url = profile(a);
      if (!url || people[url] || !lines(a).length) continue;
      const name = tidyName(lines(a)[0]);
      let card = a, role = "";
      for (let up = 0; card && card !== team && up < 4 && !role; up++, card = card.parentElement) {
        role = lines(card).find((l) => !l.startsWith(name) && l.length > 8 && !NOISE.test(l) && !/hiring team/i.test(l)) || "";
      }
      people[url] = { name, role: role.slice(0, 160), url };
    }
    if (!title || description.length < 80) return null;
    return { kind: "job", url: `https://www.linkedin.com/jobs/view/${id}/`, title, company, location: place, description: description.slice(0, 40000),
      people: Object.values(people).slice(0, 6), emails: emails(description) };
  }

  if (!/^\/($|feed|posts\/|search\/results\/(content|all)|company\/[^/]+\/posts)/.test(path)) return null;
  // Said outright, or in the ordinary words people use in a post. Somebody looking for work is not an opening.
  const HIRING = new RegExp([
    "we('|’)?re hiring", "we are hiring", "is hiring", "i('|’)m hiring", "i am hiring", "now hiring", "hiring an? ", "join (our|my|the) team", "#hiring",
    "(we('|’)?re|we are|i('|’)m|my team is) looking for an? [^.!?\\n]{0,60}(developer|engineer|designer|intern|manager|analyst|technician|specialist|consultant|assistant|writer|teacher|accountant|nurse|chef)",
    "(open|new) (position|role|opening|vacancy)", "(position|role|vacancy) (is )?(now )?open", "send (me |us )?your (cv|resume|résumé)",
    "on recrute", "nous recrutons", "nous (re)?cherchons (un|une|des) ", "offre d('|’)emploi", "poste à pourvoir", "مطلوب", "نوظف"].join("|"), "i");
  const SEEKING = /#opentowork|i('|’)?m (currently |actively )?(looking|searching) for (a |an |my )?(new )?(job|role|position|opportunit|internship)|je (re)?cherche (un |une )?(emploi|stage|poste|alternance)/i;
  const found = [...document.querySelectorAll('[data-urn*="urn:li:activity"], [data-id*="urn:li:activity"], [role="article"]')];
  const posts = [];
  for (const el of found) {
    if (!visible(el) || found.some((o) => o !== el && el.contains(o))) continue;
    const all = text(el);
    const hit = lines(el).find((l) => HIRING.test(l));
    if (!hit || SEEKING.test(all)) continue;
    const who = [...el.querySelectorAll('a[href*="/in/"]')].find((a) => lines(a).length);
    const firm = [...el.querySelectorAll('a[href*="/company/"]')].find((a) => lines(a).length);
    const urn = /urn:li:activity:\d+/.exec(`${el.dataset.urn || ""} ${el.dataset.id || ""} ${el.closest("[data-urn], [data-id]")?.outerHTML.slice(0, 500) || ""}`);
    // With no permanent address, the text itself tells posts apart.
    let hash = 0;
    for (const c of all.slice(0, 600)) hash = (hash * 31 + c.charCodeAt(0)) >>> 0;
    // The job's own name out of the sentence, without what follows about it.
    const named = /(?:hiring(?: for)?|looking for|cherchons|recrutons)(?: an?| our next| une?)? ([^.!?:\n,(|]{4,70}?)(?= who | to | with | that | qui | pour |[.!?:\n,(|]|$)/i.exec(hit);
    // Who is hiring: the company that posted, else the one named in the line or in the author's headline.
    const headline = who ? lines(el).find((l) => / (at|chez|@) /i.test(l) && l !== hit) || "" : "";
    const employer = firm ? lines(firm)[0] : (/\b(?:at|chez)\s+([A-Z][\w&.' -]{1,40}?)\s+is hiring/.exec(hit) || / (?:at|chez|@) ([^|•·,\n(]{2,40})/i.exec(headline) || [])[1] || "";
    const site = firm && /^\/company\/[^/]+/.exec(new URL(firm.getAttribute("href"), location.href).pathname);
    // Where the post points: a job on LinkedIn, or a page elsewhere.
    const links = [...el.querySelectorAll("a[href]")].map((a) => a.href).filter((h) => {
      const u = new URL(h, location.href);
      return /^https?:$/.test(u.protocol) && (!/(^|\.)linkedin\.com$/.test(u.hostname) || /^\/jobs\/view\//.test(u.pathname));
    });
    posts.push({ kind: "post", links: [...new Set(links)].slice(0, 5), companyPage: site ? `https://www.linkedin.com${site[0]}/about/` : "", url: urn ? `https://www.linkedin.com/feed/update/${urn[0]}/` : `https://www.linkedin.com/feed/?post=${hash}`,
      title: (named ? named[1] : hit).replace(/#/g, "").trim().slice(0, 120), company: employer.trim(), location: "", description: all.slice(0, 6000),
      people: who ? [{ name: tidyName(lines(who)[0]), role: (lines(who)[1] || "").slice(0, 160), url: profile(who) }] : [], emails: emails(all) });
  }
  return posts.length ? { kind: "posts", posts } : null;
}
if (typeof module !== "undefined") module.exports = { readLinkedIn };
