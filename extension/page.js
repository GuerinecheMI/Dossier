/* These three functions run inside the job page. None of them submits, clicks a button or ticks a consent box. */

function collectFields() {
  const text = (el) => (el ? el.innerText || el.textContent || "" : "").replace(/\s+/g, " ").trim();
  const byIds = (ids) => (ids || "").split(/\s+/).map((i) => text(i && document.getElementById(i))).join(" ").trim();
  const labelOf = (el) => {
    const own = el.labels && el.labels.length ? text(el.labels[0]) : "";
    return own || byIds(el.getAttribute("aria-labelledby")) || el.getAttribute("aria-label") || el.placeholder || (el.name || "").replace(/[_\-[\]]+/g, " ").trim();
  };
  const groupOf = (el) => {
    const box = el.closest("fieldset, [role=radiogroup], [role=group]");
    return box ? text(box.querySelector("legend")) || byIds(box.getAttribute("aria-labelledby")) || box.getAttribute("aria-label") || "" : "";
  };
  const seen = (window.__dossier = {});
  const out = [], radios = {};
  let n = 0;
  for (const el of document.querySelectorAll("input, select, textarea")) {
    const type = el.tagName === "INPUT" ? el.type : el.tagName.toLowerCase();
    if (["hidden", "submit", "button", "reset", "image", "file", "password", "checkbox", "search"].includes(type)) continue;
    if (el.disabled || el.readOnly || !el.getClientRects().length) continue;
    if (type === "radio") {
      const key = (el.form ? [...document.forms].indexOf(el.form) : "") + "|" + el.name;
      if (!radios[key]) {
        const id = "d" + n++;
        radios[key] = { id, label: groupOf(el), type: "radio", options: [] };
        seen[id] = [];
        out.push(radios[key]);
      }
      radios[key].options.push(labelOf(el));
      seen[radios[key].id].push(el);
      continue;
    }
    if (el.tagName !== "SELECT" && el.value) continue; // never overwrite what's already typed
    if (el.tagName === "SELECT" && el.selectedIndex > 0) continue;
    const id = "d" + n++;
    seen[id] = el;
    const field = { id, label: labelOf(el).slice(0, 400), type };
    if (el.tagName === "SELECT") field.options = [...el.options].filter((o) => o.value !== "").map((o) => text(o) || o.value).slice(0, 400);
    out.push(field);
  }
  return out.filter((f) => f.type !== "radio" || !seen[f.id].some((r) => r.checked));
}

function fillFields(values) {
  const seen = window.__dossier || {};
  const text = (el) => (el ? el.innerText || el.textContent || "" : "").replace(/\s+/g, " ").trim();
  let filled = 0;
  for (const [id, value] of Object.entries(values)) {
    const el = seen[id];
    if (!el) continue;
    if (Array.isArray(el)) {
      const pick = el.find((r) => ((r.labels && r.labels.length ? text(r.labels[0]) : "") || r.getAttribute("aria-label") || (r.name || "").replace(/[_\-[\]]+/g, " ").trim()) === value);
      if (pick) { pick.click(); pick.style.outline = "2px solid #0a246a"; filled++; }
      continue;
    }
    if (el.tagName === "SELECT") {
      const option = [...el.options].find((o) => (text(o) || o.value) === value);
      if (!option) continue;
      el.value = option.value;
    } else {
      // Frameworks like React only notice a change made through the native setter.
      const proto = el.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
      Object.getOwnPropertyDescriptor(proto, "value").set.call(el, value);
    }
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
    el.style.outline = "2px solid #0a246a";
    filled++;
  }
  return filled;
}

function readJob() {
  const text = (el) => (el ? el.innerText || el.textContent || "" : "").trim();
  const meta = (p) => document.querySelector(`meta[property="${p}"]`)?.content || "";
  let post = null;
  for (const s of document.querySelectorAll('script[type="application/ld+json"]')) {
    try {
      const walk = (x) => { if (!x || typeof x !== "object") return; if ([].concat(x["@type"]).includes("JobPosting")) post = post || x; Object.values(x).forEach(walk); };
      walk(JSON.parse(s.textContent));
    } catch { /* not valid JSON, ignore it */ }
  }
  const picked = String(getSelection()).trim();
  const url = document.querySelector('link[rel="canonical"]')?.href;
  const site = location.hostname.replace(/^www\./, "");
  const out = { url: url && new URL(url).hostname === location.hostname && new URL(url).pathname.length > 1 ? url : location.href, source: `Saved by you from ${site}` };
  if (post) {
    const place = [].concat(post.applicantLocationRequirements || post.jobLocation || []).map((p) => p.name || p.address?.addressLocality || p.address?.addressCountry?.name || p.address?.addressCountry || "").filter((x) => typeof x === "string" && x);
    Object.assign(out, { title: post.title, company: post.hiringOrganization?.name || "", location: place.join(", "), job_type: [].concat(post.employmentType || []).join(", ").replace(/_/g, "-").toLowerCase(), posted: post.datePosted || "", description: post.description || "" });
  }
  out.title = out.title || text(document.querySelector("h1")) || meta("og:title") || document.title;
  out.company = out.company || meta("og:site_name");
  if (picked.length > 80) out.description = picked;
  out.description = (out.description || text(document.querySelector("main, [role=main], article") || document.body)).slice(0, 40000);
  return out;
}
if (typeof module !== "undefined") module.exports = { collectFields, fillFields, readJob };
