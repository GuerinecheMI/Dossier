/* Runs inside the application page, put there by background.js. Every function is quick and returns at once: the
   waiting happens in the service worker, so a throttled background tab can't stall it. Nothing here presses submit
   except submit(), which background.js calls once, after the server has given permission. */
(() => {
  "use strict";
  if (globalThis.DossierForm) return;

  const clean = (s) => (s || "").replace(/\s+/g, " ").trim();
  // Words inside a drawing, such as "SVGs not supported by this browser", are nobody's label.
  const text = (el) => {
    let t = el ? clean(el.innerText || el.textContent) : "";
    if (t && el.querySelector("svg")) for (const s of el.querySelectorAll("svg")) { const words = clean(s.textContent); if (words) t = clean(t.split(words).join(" ")); }
    return t;
  };
  const bare = (s) => clean(s).replace(/\s*[*✱]+/g, "").replace(/\s*\(required\)\s*$/i, "").replace(/([^\s,.:]) Required$/, "$1").trim();
  const norm = (s) => bare(s).toLowerCase();

  // ---------- parts of a page that are closed off from the rest ----------
  // Sites such as SmartRecruiters build their forms from components with a shadow root, where a plain search finds nothing.
  // These helpers look inside the open ones. On an ordinary page they do what querySelectorAll, parentElement and closest do.
  let inside = null; // the shadow roots of the page, looked up once for each call from outside
  function shadows() {
    if (inside) return inside;
    inside = [];
    const look = (root) => { for (const el of root.querySelectorAll("*")) if (el.shadowRoot && !el.dossier) { inside.push(el.shadowRoot); look(el.shadowRoot); } };
    look(document);
    return inside;
  }
  const rootOf = (el) => { const r = el.getRootNode(); return r.host ? r : document; };
  const up = (el) => el.parentElement || rootOf(el).host || null;
  const holds = (root, el) => { for (let n = el; n; n = rootOf(n).host) if (root.contains(n)) return true; return false; };
  const all = (sel, root = document) => [root, ...shadows().filter((s) => s !== root && holds(root, s.host))].flatMap((r) => [...r.querySelectorAll(sel)]);
  const closest = (el, sel) => { for (let n = el; n; n = rootOf(n).host) { const hit = n.closest(sel); if (hit) return hit; } return null; };
  const get = (el, id) => (id ? rootOf(el).getElementById(id) || document.getElementById(id) : null);
  // The order a person reads two elements in, also when they are in different components.
  function order(a, b) {
    const path = (el) => { const out = [el]; while (rootOf(out[0]).host) out.unshift(rootOf(out[0]).host); return out; };
    const x = path(a), y = path(b);
    for (let i = 0; i < x.length && i < y.length; i++) if (x[i] !== y[i]) return x[i].compareDocumentPosition(y[i]) & 4 ? -1 : 1;
    return x.length - y.length;
  }
  const byIds = (el, ids) => clean((ids || "").split(/\s+/).map((i) => text(get(el, i))).join(" "));

  // ---------- what a person can see ----------
  // Anything a person can't see is treated as a trap: it is never filled and never reported.
  function shown(el) {
    if (!el || !el.isConnected) return false;
    for (let n = el; n && n !== document.body && n !== document.documentElement; n = up(n)) {
      const s = getComputedStyle(n);
      if (s.display === "none" || s.visibility === "hidden" || Number(s.opacity) === 0) return false;
      if (n.getAttribute("aria-hidden") === "true") return false;
      if (/^(inset\((50|100)%|circle\(0)/.test(s.clipPath) || /^rect\(0px,? 0px,? 0px,? 0px\)$/.test(s.clip)) return false;
      if (s.overflow !== "visible" && s.display !== "contents") {
        const r = n.getBoundingClientRect();
        if (r.width <= 1 || r.height <= 1) return false;
      }
    }
    const r = el.getBoundingClientRect();
    return r.width > 1 && r.height > 1 && r.right + scrollX > 0 && r.bottom + scrollY > 0 && r.left + scrollX < 5000;
  }
  // Radios, checkboxes and file inputs are often hidden behind a styled label or button.
  const present = (el) => {
    if (el.getAttribute("aria-hidden") === "true") return false;
    if (el.type === "file") { // also behind a box to drop a file on, which says what it is for
      if (shown(up(el))) return true;
      for (let n = up(el), i = 0; n && n !== document.body && i < 4; n = up(n), i++) if (shown(n)) return /r[eé]sum[eé]|\bcv\b|cover letter|upload|drop|drag|browse|attach/i.test(text(n).slice(0, 300));
      return false;
    }
    if (el.tagName === "SELECT" && dressed(el)) return shown(dressed(el));
    if (el.type === "radio" || el.type === "checkbox") return shown(el) || shown(el.labels && el.labels[0]);
    // A dropdown that holds a choice often makes its own input see-through. What the person sees is the box around it.
    const box = el.closest("[class*=select__control]");
    if (box) return shown(box);
    return shown(el);
  };
  // Libraries that hide the page's own list and draw another in its place. The list itself is what gets sent, so that one is filled in.
  const DRESS = ".select2-container, .chosen-container, .choices, .nice-select, .selectize-control, .ts-wrapper, .bootstrap-select";
  function dressed(el) {
    if (el.tagName !== "SELECT" || shown(el)) return null;
    return el.closest(".choices, .bootstrap-select") || (el.nextElementSibling?.matches(DRESS) ? el.nextElementSibling : null);
  }
  const ROBOTS = /(for|by) (ro)?bots only|only (for )?(ro)?bots|leave (this|it)( field| box)? (blank|empty)\W*$|do not (enter|fill)[^.]{0,40}\bhuman/i; // a trap that says so
  const ignored = (el) => (el.tagName !== "SELECT" && !!closest(el, DRESS)) || !!closest(el,
    "[data-automation-id=beecatcher], [class*=cookie i], [id*=cookie i], .cc-window, [class*=autofill i], .iti__dropdown-content, .iti__country-container, nav, header [role=search]");

  // ---------- labels ----------
  const HEADING = ".application-label, legend, [class*=question-title], .upload-label, [class*=ItemLabel], label";
  const CONTROL = "input:not([type=hidden]), select, textarea";
  const GENERIC = /^(attach|upload( (a )?file)?|choose (a )?file|browse|choose file|enter manually|dropbox|google drive|yes|no)$/i; // says what to do, not what it's for

  // The nearest heading above a control or group that isn't one of its own option labels.
  function headingFor(start, members) {
    let node = start;
    for (let depth = 0; node && node !== document.body && depth < 6; depth++, node = up(node)) {
      const others = all(CONTROL, node).filter((c) => !members.includes(c) && c.getAttribute("aria-hidden") !== "true" && shown(c));
      if (others.length) break;
      const named = node.getAttribute("aria-labelledby");
      if (named && /^(group|radiogroup)$/.test(node.getAttribute("role") || "")) {
        const el = get(node, named.split(/\s+/)[0]);
        if (el) return el;
      }
      const found = all(HEADING, node).find((h) => !h.querySelector(CONTROL) && !members.some((m) => m.labels && [...m.labels].includes(h)) && text(h) && !GENERIC.test(text(h)));
      if (found) return found;
    }
    return null;
  }

  function labelOf(el) {
    const own = el.labels && el.labels[0];
    if (own && el.type !== "file") {
      const inner = own.querySelector(".application-label");
      const value = inner || (!own.querySelector("select, textarea") && own);
      if (value && text(value)) return { text: text(value), node: value };
    }
    if (el.type === "file") { // Workable names the field first and its button after that
      const name = (el.getAttribute("aria-labelledby") || "").split(/\s+/).map((i) => get(el, i)).find((n) => n && text(n) && !GENERIC.test(text(n)));
      if (name) return { text: text(name), node: name.parentElement && !name.parentElement.querySelector(CONTROL) ? name.parentElement : name };
    }
    const source = el.type === "file" ? el.closest("[role=group][aria-labelledby]") : el;
    const named = source && byIds(source, source.getAttribute("aria-labelledby"));
    if (named) return { text: named, node: get(source, source.getAttribute("aria-labelledby").split(/\s+/)[0]) };
    if (own && el.type === "file" && !own.contains(el) && text(own) && !GENERIC.test(text(own))) return { text: text(own), node: own };
    const head = headingFor(up(el), [el]);
    if (head) return { text: text(head), node: head };
    const host = rootOf(el).host, said = host && clean(host.getAttribute("label") || host.getAttribute("aria-label") || (host.id && text(rootOf(host).querySelector(`label[for="${CSS.escape(host.id)}"]`))));
    if (said) return { text: said, node: host };
    return { text: clean(el.getAttribute("aria-label") || el.placeholder || (el.name || el.id || "").replace(/[_\-[\]]+/g, " ")), node: null };
  }

  function starred(node) {
    if (!node) return false;
    if (/[*✱]|\S\s+Required\s*$/.test(node.textContent) || /(^|[\s_-])required([\s_-]|$)/i.test(node.getAttribute("class") || "")) return true;
    if (node.querySelector(".required, [class*=required i]")) return true;
    // A star next to the label, with nothing else around the two.
    for (let up = node.parentElement, n = 0; up && n < 4 && bare(text(up)) === bare(text(node)); up = up.parentElement, n++) if (/[*✱]/.test(up.textContent)) return true;
    return /[*✱]/.test(getComputedStyle(node, "::after").content);
  }
  const optionLabel = (el) => (el.labels && el.labels[0] ? text(el.labels[0]) : "") || el.getAttribute("aria-label") || el.value || text(el);

  // A tick is the person's word, so the question has to hold what they agree to. "I agree" alone gets the text around
  // it, or the one just before it. Read once: an error message may turn up in there later.
  const agreed = new WeakMap();
  function boxLabel(el, label) {
    if (!agreed.has(el)) agreed.set(el, withContext(el, label));
    return agreed.get(el);
  }
  function withContext(el, label) {
    if (label.length > 80 && !/\b(above|below|following)\b/i.test(label)) return label;
    if (!/\b(agree|accept|consent|acknowledge|confirm|certify|understand|read|yes)\b/i.test(label)) return label;
    let node = el;
    for (let up = el.parentElement; up && up !== document.body && up.tagName !== "FORM"; node = up, up = up.parentElement) {
      if (all(CONTROL + ", button", up).some((c) => c !== el && shown(c))) break;
      const whole = bare(text(up));
      if (whole.length > bare(label).length + 3) return whole;
    }
    const before = node.previousElementSibling;
    return before && !before.matches(CONTROL) && !before.querySelector(CONTROL) && shown(before) && text(before) ? `${text(before)} ${label}` : label;
  }

  // An option drawn as a button may hold only a picture, with its words named by aria-labelledby after the group's own.
  function optionText(b) {
    if (text(b)) return text(b);
    const group = (b.closest("[role=radiogroup]")?.getAttribute("aria-labelledby") || "").split(/\s+/);
    return byIds(b, (b.getAttribute("aria-labelledby") || "").split(/\s+/).filter((i) => !group.includes(i)).join(" ")) || clean(b.getAttribute("aria-label"));
  }

  // ---------- finding the fields ----------
  let found = new Map(); // id -> {type, els, buttons}

  const isCombo = (el) => el.getAttribute("role") === "combobox" || el.getAttribute("aria-autocomplete") === "list" ||
    el.getAttribute("aria-haspopup") === "listbox" || el.matches(".location-input, #location-input");

  // One date in two or three boxes. Each is only called "Month" or "Year", so it needs the name of the date before it.
  const PARTS = [["month", /^(month|mm|mois|monat)$/i], ["day", /^(day|dd|jour|tag)$/i], ["year", /^(year|yyyy|ann[ée]e|jahr)$/i]];
  function datePart(el, label) {
    const own = PARTS.some(([, re]) => re.test(bare(label)));
    if (!own && /month|year|\bday\b/i.test(label)) return "";
    const words = own ? [label] : [el.getAttribute("aria-label"), el.getAttribute("placeholder"), el.tagName === "SELECT" && !el.options[0]?.value ? clean(el.options[0]?.textContent) : ""];
    const part = PARTS.find(([, re]) => words.some((w) => w && re.test(bare(w))))?.[0];
    if (!part) return "";
    for (let node = up(el), i = 0; node && node !== document.body && i < 6; node = up(node), i++) {
      const members = all(CONTROL, node).filter((c) => c.getAttribute("aria-hidden") !== "true" && shown(c));
      if (members.length > 3) return "";
      const head = members.length > 1 || own ? headingFor(node, members) : null, name = head ? bare(text(head)) : "";
      if (name && !PARTS.some(([, re]) => re.test(name))) return `${name} ${part}`;
    }
    return "";
  }
  // How a text box wants its date, such as DD/MM/YYYY.
  const layoutOf = (el) => (`${el.placeholder || ""} ${el.getAttribute("aria-label") || ""} ${el.title || ""}`.match(/\b(?:dd|mm|tt|jj|yyyy)(?:[-/. ](?:dd|mm|yyyy|yy|jjjj|aaaa)){1,2}\b/i) || [""])[0];

  function yesNoGroups() {
    const groups = [];
    for (const btn of all("button, [role=radio]")) {
      if (!/^yes$/i.test(text(btn)) || ignored(btn) || !shown(btn)) continue;
      const box = up(btn);
      const buttons = [...(btn.parentElement || rootOf(btn)).children].filter((b) => b.matches("button, [role=radio]"));
      if (buttons.length === 2 && /^no$/i.test(text(buttons[1]))) groups.push({ box, buttons });
    }
    for (const box of all("[role=radiogroup]")) {
      const buttons = all("[role=radio]:not(input)", box).filter(shown);
      if (buttons.length > 1 && !groups.some((g) => g.box === buttons[0].parentElement)) groups.push({ box, buttons });
    }
    return groups;
  }

  // Something that has turned since before the first file was attached, such as a "Sign in with LinkedIn" button that never loads, says
  // nothing about an upload or a list. Once it stops it counts again, because a page may use the same one for the upload.
  const SPINNER = "[role=progressbar], [aria-busy=true], [class*=uploading i], [class*=spinner i], [class*=loading i]";
  let turning = new Set(), sending = false;
  const stopped = () => { for (const el of turning) if (!el.matches(SPINNER) || !shown(el)) turning.delete(el); };
  const works = (el) => shown(el) && !turning.has(el) && !/scroll/i.test(el.getAttribute("aria-label") || ""); // Workable shows how far the page is scrolled as a progress bar

  function collect() {
    if (!sending) turning = new Set(all(SPINNER).filter(shown));
    stopped();
    found = new Map();
    const fields = [], used = new Set(), taken = new Set();
    const add = (key, spec, entry) => {
      let id = clean(key).slice(0, 200) || "field";
      for (let n = 2; found.has(id); n++) id = `${clean(key).slice(0, 195)}#${n}`;
      found.set(id, entry);
      fields.push({ id, type: spec.type, label: spec.label.slice(0, 20000), // Dossier shortens it and keeps a mark of the rest
        required: !!spec.required, multiple: !!spec.multiple,
        options: (spec.options || []).slice(0, 5000), accept: spec.accept || "", ...(spec.layout ? { format: spec.layout } : {}), ...(spec.hint && spec.hint !== "off" && spec.hint !== "on" ? { hint: spec.hint } : {}) });
    };
    const groups = yesNoGroups();
    for (const g of groups) all("input", g.box).forEach((i) => taken.add(i));

    const controls = all("input, select, textarea, button[aria-haspopup=listbox], [role=combobox]:not(input)");
    const items = [...controls, ...groups.map((g) => g.box)].sort(order);
    for (const el of items) {
      const group = groups.find((g) => g.box === el);
      if (group) {
        if (ignored(el)) continue;
        const own = get(el, (el.getAttribute("aria-labelledby") || "").split(/\s+/)[0]);
        const head = own && text(own) ? own : headingFor(up(el), all("input", el));
        const hidden = el.querySelector("input");
        add((hidden && hidden.name) || text(head), { type: "radio", label: bare(text(head)), options: group.buttons.map(optionText),
          required: starred(head) || el.getAttribute("aria-required") === "true" || group.buttons.some((b) => b.getAttribute("aria-required") === "true") }, { type: "buttons", els: [el], buttons: group.buttons });
        continue;
      }
      if (used.has(el) || taken.has(el) || ignored(el) || el.disabled) continue;
      const type = el.tagName === "INPUT" ? el.type : el.tagName.toLowerCase();
      if (["hidden", "submit", "button", "reset", "image", "password", "search"].includes(type) && !(type === "button" && isCombo(el))) continue;
      if (!present(el)) continue;
      if (el.readOnly && !isCombo(el)) continue;

      if (type === "radio" || type === "checkbox") {
        const box = el.closest("fieldset, [data-field-path], .application-question, [role=group], [role=radiogroup], .field-wrapper");
        let members = el.name ? all(`input[type=${type}]`).filter((i) => i.name === el.name && i.form === el.form) : [el];
        if (type === "checkbox" && members.length < 2 && box) members = all("input[type=checkbox]", box);
        members = members.filter((m) => !m.disabled && present(m) && !taken.has(m));
        members.forEach((m) => used.add(m));
        const required = members.some((m) => m.required || m.getAttribute("aria-required") === "true");
        const lca = members.reduce((a, m) => { while (a && !holds(a, m)) a = up(a); return a; }, up(el));
        if (!lca) continue;
        if (type === "checkbox" && members.length === 1) {
          const label = optionLabel(el) || labelOf(el).text;
          const head = headingFor(up(el), members);
          add(el.name || el.id || label, { type: "checkbox", label: bare(boxLabel(el, label)), required: required || starred(el.labels && el.labels[0]) || starred(head) },
            { type: "checkbox", els: [el] });
          continue;
        }
        const head = headingFor(lca, members);
        const label = bare(text(head)) || clean((el.name || "").replace(/[_\-[\]]+/g, " "));
        const kind = type === "radio" ? "radio" : "checkboxes";
        add(el.name || el.id || label, { type: kind, label, multiple: type === "checkbox", options: members.map(optionLabel),
          required: required || starred(head) || !!lca.closest("[aria-required=true]") }, { type: kind, els: members });
        continue;
      }

      const l = labelOf(el);
      if (ROBOTS.test(l.text)) continue;
      l.text = datePart(el, l.text) || l.text;
      let required = el.required || el.getAttribute("aria-required") === "true" || starred(l.node);
      const key = el.name || el.id || l.text;
      if (type === "file") {
        required = required || !!el.closest("[role=group][aria-required=true]");
        add(key, { type: "file", label: bare(l.text), required, accept: el.accept, multiple: el.multiple }, { type: "file", els: [el] });
      } else if (type === "select-one" || type === "select-multiple" || el.tagName === "SELECT") {
        add(key, { type: "select", label: bare(l.text), required, multiple: el.multiple,
          options: [...el.options].filter((o) => o.value !== "").map((o) => clean(o.textContent) || o.value) }, { type: "select", els: [el] });
      } else if (isCombo(el)) {
        const multi = !!el.closest("[class*=is-multi]");
        add(key, { type: "combobox", label: bare(l.text), required, multiple: multi }, { type: "combobox", els: [el], label: l.node });
      } else {
        const kind = ["email", "tel", "url", "number", "date", "month", "textarea"].includes(type) ? type : "text";
        add(key, { type: kind, label: bare(l.text), required, layout: kind === "text" ? layoutOf(el) : "", hint: (el.autocomplete || "").toLowerCase().split(/\s+/).pop() }, { type: kind, els: [el] });
      }
    }
    return fields;
  }

  // ---------- custom dropdowns ----------
  const comboBox = (el) => el.closest(".select__container, [class*=select-shell], [data-field-path], .application-question, .field-wrapper") || up(el);
  const control = (el) => el.closest("[class*=select__control]") || el;
  const mouse = (el, types) => types.forEach((t) => el.dispatchEvent(new (t.startsWith("pointer") ? PointerEvent : MouseEvent)(t, { bubbles: true, cancelable: true, composed: true, button: 0 })));
  const key = (el, k, type = "keydown") => el.dispatchEvent(new KeyboardEvent(type, { key: k, code: k, bubbles: true, cancelable: true, composed: true }));

  function changed(el) { for (const what of ["input", "change"]) el.dispatchEvent(new Event(what, { bubbles: true, composed: true })); }
  function setValue(el, value) {
    // Frameworks like React only notice a change made through the native setter.
    const proto = el.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
    Object.getOwnPropertyDescriptor(proto, "value").set.call(el, value);
    changed(el);
  }

  function openCombo(id, second) {
    const el = found.get(id)?.els[0];
    if (!el) return false;
    el.focus();
    el.dispatchEvent(new FocusEvent("focusin", { bubbles: true }));
    if (el.getAttribute("aria-expanded") === "true") return true;
    if (second) mouse(control(el), ["pointerdown", "mousedown", "pointerup", "mouseup", "click"]);
    else key(el, "ArrowDown");
    return true;
  }
  // Lists drawn at the end of the page by common libraries, which don't all say what they are.
  const LISTED = [".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option", ".el-select-dropdown__item", ".p-dropdown-item", ".p-select-option", ".n-base-select-option",
    ".MuiAutocomplete-option", ".autocomplete-suggestion", ".tt-suggestion", ".ui-menu-item", ".pac-item"].join(", ");
  const listOf = (el) => get(el, el.getAttribute("aria-controls") || el.getAttribute("aria-owns") || "");
  // Where to type for a dropdown that is a button: the search box that came up with its list.
  function searchBox(el) {
    if (el.tagName === "INPUT") return el;
    let at = document.activeElement;
    while (at?.shadowRoot?.activeElement) at = at.shadowRoot.activeElement;
    const list = listOf(el), open = el.getAttribute("aria-expanded") === "true";
    if (open && at && at !== el && at.matches("input:not([type]), input[type=text], input[type=search]") && ![...found.values()].some((f) => f.els.includes(at))) return at;
    return list && all("input:not([type=hidden])", list.parentElement || list).find((i) => shown(i) && /^(text|search)$/.test(i.type)) || null;
  }
  function typeCombo(id, query) {
    const combo = found.get(id)?.els[0], el = combo && searchBox(combo);
    if (combo && !el && combo.getAttribute("aria-expanded") !== "true") mouse(control(combo), ["pointerdown", "mousedown", "pointerup", "mouseup", "click"]);
    if (!el || el.readOnly) return false;
    el.focus();
    el.dispatchEvent(new FocusEvent("focusin", { bubbles: true }));
    key(el, query.slice(-1)); // Lever searches on keydown, a little later
    setValue(el, query);
    key(el, query.slice(-1), "keyup");
    return true;
  }
  function optionEls(el) {
    const named = listOf(el);
    const box = comboBox(el);
    let list = named || box.querySelector("[role=listbox], [class*=select__menu], .dropdown-results");
    if (!list && el.getAttribute("aria-expanded") === "true") list = all("[role=listbox]").find((l) => shown(l) && !ignored(l));
    if (!list || !shown(list)) return el.getAttribute("aria-expanded") === "true" ? all(LISTED).filter((o) => shown(o) && text(o)) : [];
    const options = all("[role=option]", list);
    return (options.length ? options : all(":scope > *", list)).filter((o) => shown(o) && text(o) && o.getAttribute("aria-disabled") !== "true");
  }
  const NOTHING = /^(no (matching )?(results?|options?|matches|items|data|records|schools)( (were )?(found|available))?|0 results|nothing found|loading|searching|(start )?typ(e|ing) to search|start typing)\W*$/i;
  function options(id) {
    const el = found.get(id)?.els[0];
    if (!el) return { options: [], loading: false };
    const loading = all("[class*=loading i]", up(comboBox(el)) || document.body).some((n) => works(n) && /loading/i.test(text(n)));
    const list = optionEls(el).map(text), nothing = list.length === 1 && NOTHING.test(list[0]); // some lists say "No results" or "Loading..." as if it were a choice
    return { options: nothing ? [] : list.slice(0, 500), loading: loading || (nothing && /^loading/i.test(list[0])) };
  }
  function pickOption(id, wanted) {
    const el = found.get(id)?.els[0];
    const option = el && optionEls(el).find((o) => text(o) === wanted);
    if (!option) return false;
    option.scrollIntoView({ block: "nearest" });
    mouse(option, ["pointerover", "mouseover", "pointerdown", "mousedown", "pointerup", "mouseup", "click"]);
    return true;
  }
  function closeCombo(id) {
    const el = found.get(id)?.els[0];
    if (!el) return;
    if (el.getAttribute("aria-expanded") === "true") key(el, "Escape");
    el.blur();
    el.dispatchEvent(new FocusEvent("focusout", { bubbles: true }));
  }

  // ---------- filling ----------
  function pressed(b) {
    const said = b.getAttribute("aria-pressed") || b.getAttribute("aria-checked") || b.getAttribute("aria-selected");
    return said ? said === "true" : /(^|[\s_-])(?<!\b(not|un|non|is-not)[_-])(active|selected|checked)([\s_-]|$)/i.test(b.className);
  }
  const yes = (v) => !/^(|no|false|0|off)$/i.test(clean(String([].concat(v)[0] ?? "")));
  const click = (el) => (el.labels && el.labels[0] && !shown(el) ? el.labels[0] : el).click();

  function fill(id, value) {
    const f = found.get(id);
    if (!f) return false;
    const el = f.els[0];
    const wanted = [].concat(value).map((v) => norm(String(v)));
    if (f.type === "buttons") {
      const b = f.buttons.find((x) => wanted.includes(norm(optionText(x))));
      if (b && !pressed(b)) (b.querySelector("input[type=radio]") || b).click();
      return !!b;
    }
    if (f.type === "radio") {
      const r = f.els.find((x) => wanted.includes(norm(optionLabel(x))));
      if (r && !r.checked) click(r);
      return !!r;
    }
    if (f.type === "checkboxes") {
      for (const c of f.els) if (c.checked !== wanted.includes(norm(optionLabel(c)))) click(c);
      return wanted.every((w) => f.els.some((c) => norm(optionLabel(c)) === w));
    }
    if (f.type === "checkbox") {
      if (el.checked !== yes(value)) click(el);
      return true;
    }
    if (f.type === "select") {
      const picks = [...el.options].filter((o) => wanted.includes(norm(o.textContent || o.value)));
      if (!picks.length) return false;
      if (el.multiple) [...el.options].forEach((o) => (o.selected = picks.includes(o)));
      else el.value = picks[0].value;
      changed(el);
      if (dressed(el)) for (const what of ["chosen:updated", "refreshed.bs.select"]) el.dispatchEvent(new Event(what, { bubbles: true })); // so that what is drawn follows
      return true;
    }
    if (f.type === "combobox" || f.type === "file") return false;
    el.focus();
    setValue(el, String([].concat(value)[0]));
    el.blur();
    el.dispatchEvent(new FocusEvent("focusout", { bubbles: true }));
    return true;
  }

  function attach(id, file) {
    const f = found.get(id);
    if (!f || f.type !== "file") return false;
    stopped();
    sending = true;
    const el = f.els[0];
    const bytes = Uint8Array.from(atob(file.data), (c) => c.charCodeAt(0));
    const dt = new DataTransfer();
    dt.items.add(new File([bytes], file.name, { type: file.type }));
    f.box = el.closest("[data-field-path], .application-question, [role=group], .field-wrapper, fieldset") || up(el);
    f.file = file.name;
    el.files = dt.files;
    changed(el);
    return true;
  }

  // What each field holds now. Read after filling, to check that the page really kept it.
  // `keep` carries the file fields across a new collect(), which can't see an input the page removed.
  function values(keep = {}) {
    const out = {};
    for (const [id, f] of found) {
      const el = f.els[0];
      let v = [];
      if (f.type === "buttons") v = f.buttons.filter(pressed).map(optionText);
      else if (f.type === "radio" || f.type === "checkboxes") v = f.els.filter((x) => x.checked && x.isConnected).map(optionLabel);
      else if (f.type === "checkbox") v = el.checked ? ["Yes"] : [];
      else if (f.type === "select") v = [...el.selectedOptions].filter((o) => o.value !== "").map((o) => clean(o.textContent) || o.value);
      else if (f.type === "file") v = el.isConnected && el.files.length ? [el.files[0].name] : [];
      else if (f.type === "combobox") {
        const box = comboBox(el);
        const chosen = all(".ant-select-selection-item, [class*=single-value], [class*=singleValue], [class*=multi-value__label], [class*=multiValue] [class*=label]", box);
        if (chosen.length) v = chosen.map((c) => text(c) || "(chosen)");
        else if (!el.closest("[class*=select__control]")) {
          const hidden = box.querySelector("input[type=hidden][name^=selected]");
          const value = el.tagName === "INPUT" ? el.value : /^select/i.test(text(el)) ? "" : text(el);
          v = value && (!hidden || hidden.value) ? [value] : [];
        }
      } else v = el.value ? [el.value] : [];
      out[id] = v;
    }
    for (const [id, name] of Object.entries(keep)) {
      if (!out[id]?.includes(name) && fileShown(name)) out[id] = [name];
    }
    return out;
  }
  const fileShown = (name) => all("input[type=file]").some((i) => i.files[0]?.name === name) || body().includes(clean(name));

  // ---------- for a form that the person checks ----------
  // Marks a field in the page: "guess" was filled in but may be wrong, until it's changed. "open" is still theirs to fill in, and stays marked,
  // with a tag above it, for as long as the field is empty.
  const LOOK = { "": ["", ""], guess: ["3px solid #ffc800", ""], open: ["3px solid #ff5a1f", "0 0 0 9px rgb(255 90 31 / .2)"] };
  const boxOf = (f) => (f.buttons ? f.els[0] : f.type === "radio" || f.type === "checkboxes" || f.type === "checkbox" ? f.els[0].closest("fieldset, [role=radiogroup], [role=group]") || up(f.els[0])
    : f.type === "combobox" ? control(f.els[0]) : f.type === "file" ? up(f.els[0]) : f.type === "select" ? dressed(f.els[0]) || f.els[0] : f.els[0]);
  const paint = (box, kind) => ["outline", "box-shadow", "outline-offset"].forEach((name, i) => box.style.setProperty(name, [...LOOK[kind], kind && "4px"][i], "important")); // some sites switch outlines off
  const needed = new Map(); // the ids marked "open", each with its box, its tag and whether it's empty now
  let layer = null, turn = 0, looked = 0;
  function mark(id, kind) {
    const f = found.get(id), box = f && boxOf(f);
    if (!box) return false;
    needed.get(id)?.tag.remove(); needed.delete(id);
    paint(box, kind);
    if (kind === "guess") for (const what of ["input", "change", "click"]) box.addEventListener(what, (e) => { if (e.isTrusted && !needed.has(id)) paint(box, ""); });
    if (kind !== "open") return true;
    if (!layer) { // over the page, so that nothing in the page itself is moved or changed
      const host = document.createElement("div");
      host.style.cssText = "all: initial; position: fixed; left: 0; top: 0; z-index: 2147483645; pointer-events: none;";
      host.dossier = true;
      host.setAttribute("aria-hidden", "true"); // the bar says it in words
      layer = host.attachShadow({ mode: "open" });
      layer.innerHTML = `<style>.tag { position: fixed; left: 0; top: 0; padding: 2px 9px; border-radius: 5px; background: #c93a05; color: #fff; font: 600 13px/1.5 Bahnschrift, "DIN Alternate", "Segoe UI", sans-serif; white-space: nowrap; }</style>`;
      document.documentElement.append(host);
    }
    const tag = document.createElement("div");
    tag.className = "tag"; tag.textContent = "Needs you";
    layer.append(tag);
    needed.set(id, { box, tag, empty: true });
    if (!turn) turn = requestAnimationFrame(follow);
    return true;
  }
  // Keeps the tags beside their fields while the page scrolls, and takes a mark off once the field holds something.
  function follow(now) {
    turn = 0;
    if (now - looked > 700) {
      looked = now; inside = null;
      const held = values();
      for (const [id, n] of needed) {
        const empty = n.box.isConnected && !held[id]?.length;
        if (empty !== n.empty) { n.empty = empty; paint(n.box, empty ? "open" : ""); }
      }
    }
    for (const n of needed.values()) {
      const r = n.box.getBoundingClientRect(), out = !n.empty || !r.width || r.bottom < 0 || r.top > innerHeight;
      n.tag.style.display = out ? "none" : "";
      if (out) continue;
      const beside = r.right + 14 + n.tag.offsetWidth < document.documentElement.clientWidth; // above it, the tag would lie on the question
      n.tag.style.transform = beside ? `translate(${r.right + 12}px, ${r.top - 4}px)` : `translate(${Math.max(4, r.right - n.tag.offsetWidth + 7)}px, ${r.top - 7 - n.tag.offsetHeight}px)`;
    }
    if (needed.size) turn = requestAnimationFrame(follow);
  }
  const left = () => [...needed].filter(([, n]) => n.empty).map(([id]) => id);
  function reveal(id) {
    const f = found.get(id), box = f && boxOf(f);
    if (!box) return;
    box.scrollIntoView({ block: "center", behavior: "smooth" });
    (f.buttons ? f.buttons[0] : f.els[0]).focus({ preventScroll: true });
  }

  // Brings a field, or the button that opens, continues or sends the form, into view and says where it is, for the pointer that
  // shows the person what Dossier does (pointer.js).
  function place(what) {
    const f = found.get(what);
    const el = f ? boxOf(f) : { apply: () => applies()[0], next: () => nextButtons()[0], submit: () => submitButtons()[0] }[what]?.();
    if (!el) return null;
    el.scrollIntoView({ block: "center", behavior: "instant" });
    const r = el.getBoundingClientRect();
    return r.width && r.height ? { x: r.left + Math.min(r.width / 2, 160), y: r.top + Math.min(r.height / 2, 60) } : null;
  }

  // ---------- state of the page ----------
  function busy() {
    stopped();
    if (all("[role=progressbar], [aria-busy=true], [class*=uploading i], [class*=spinner i]").some(works)) return true;
    return all("div, span, p, button").some((n) => !n.children.length && /^(uploading\b.{0,80}|(analy[sz]ing|parsing|processing)( (your )?(resume|cv|file|document))?\W*)$/i.test(text(n)) && shown(n));
  }

  // A challenge the person has to solve. The small badge of an invisible captcha is not one.
  function captcha() {
    for (const f of all("iframe")) {
      const src = f.src || "";
      if (!/recaptcha|hcaptcha|challenges\.cloudflare|turnstile|arkoselabs|funcaptcha/i.test(src + " " + f.title)) continue;
      if (f.closest(".grecaptcha-badge") || /size=invisible/.test(src) || !shown(f)) continue;
      const r = f.getBoundingClientRect();
      if (r.width >= 200 && r.height >= 60) return true;
    }
    return false;
  }

  const SEND = /^(submit|send)( (my |your |the )?application)?$|^(submit|send|complete|finish) (my |your )?application\b|^bewerbung (absenden|abschicken|senden)$|^(jetzt )?absenden$|^envoyer( (ma|votre) candidature)?$|^enviar( (mi |su )?(candidatura|solicitud))?$/i;
  // The words on a component's button are often put in from outside it.
  const slotted = (b) => clean([...b.querySelectorAll("slot")].flatMap((s) => s.assignedNodes({ flatten: true })).map((n) => n.textContent).join(" "));
  const buttonText = (b) => clean(b.tagName === "INPUT" ? b.value : b.innerText || b.textContent) || slotted(b);
  const buttons = () => all("button, input[type=submit], [role=button]").filter((b) => !ignored(b) && shown(b));
  function submitButtons() {
    const list = buttons().filter((b) => SEND.test(buttonText(b)));
    if (list.length) return list;
    return buttons().filter((b) => /^apply( now)?$/i.test(buttonText(b)) && b.type === "submit" && b.form);
  }
  const nextButtons = () => buttons().filter((b) => /^(next|continue|next step|save (and|&) continue|weiter|n[aä]chster schritt|suivant|continuer|siguiente|continuar)$/i.test(buttonText(b)));

  const CLOSED = /no longer (open|accepting|available)|job (posting )?(you're looking for )?(might have |may have |has )?(closed|been removed|been filled)|job not found|position has (been filled|closed)|we couldn't find anything here|page you requested (was not|could not be) found/i;
  const DONE = /thank(s| you) for (applying|your application|your interest in joining)|application (has been |was )?(successfully )?(submitted|received|sent)\b|we('ve| have) received your application|application complete\b|(vielen dank|danke) f[uü]r (ihre|deine) bewerbung|(ihre|deine) bewerbung (wurde|ist) (erfolgreich )?(gesendet|[uü]bermittelt|eingegangen)|votre candidature a (bien )?[eé]t[eé] (envoy[eé]e|re[cç]ue|transmise)|gracias por (tu|su) (solicitud|candidatura)/gi;
  const FAILED = /(couldn't|could not|can't|cannot|unable to|failed to|wasn't|was not|not been) (be )?(submit|sen[dt]|process|receiv)/gi;
  // The site broke: whether the application arrived is anyone's guess.
  const BROKE = /something went wrong|try again|unexpected|unknown error|server error|network|connection|timed? ?out|temporar/i;
  const CODE = /(security|verification|confirmation) code|enter the (\d[- ]character )?code|code (we )?(sent|emailed) (to )?/i;
  const ERRORS = "[aria-invalid=true], [role=alert], .error, .errors, .error-message, [class*=error-message], [class*=errorMessage], [class*=field-error], [class*=form-error], [id$=-error], [class*=failure]";
  const seen = (root) => [...root.children].filter((n) => !/^(STYLE|SCRIPT|TEMPLATE|LINK)$/.test(n.tagName)).map((n) => n.innerText || "").join(" ");
  const body = () => clean([document.body?.innerText || "", ...shadows().map(seen)].join(" ")).replace(/’/g, "'");
  const ALREADY = /(?<!\b(?:if|once|when|unless|that|whether) )you(('ve| have)( already)?|( already| previously)) applied (to|for) this|(?<!\b(?:if|once|when|unless|that|whether) )you(('ve| have) already|already) (applied\b|submitted an application)|application (for this (job|position|role) )?already (exists|submitted)/i;

  const count = (s, re) => (s.replace(/’/g, "'").match(re) || []).length;

  function errors() {
    const out = [];
    for (const el of all(ERRORS)) {
      if (!shown(el) || ignored(el)) continue;
      let message = text(el);
      if (el.getAttribute("aria-invalid") === "true") {
        const why = byIds(el, el.getAttribute("aria-errormessage"));
        message = `${bare(labelOf(el).text)}: ${why || "not accepted"}`;
      }
      if (/^(submitting|sending|uploading|loading|saving|processing|please wait)\b/i.test(message)) continue;
      if (count(message, DONE) && !count(message, FAILED)) continue; // good news in an alert box
      if (message && !out.includes(message.slice(0, 300))) out.push(message.slice(0, 300));
    }
    return out;
  }

  const off = (b) => b.disabled || b.getAttribute("aria-disabled") === "true";

  function status() {
    const page = body();
    const send = submitButtons();
    return {
      ready: document.readyState !== "loading" && !!document.body,
      closed: !send.length && (CLOSED.test(page) || /[?&]error=true\b/.test(location.search)),
      login: all("input[type=password]").some(shown) || (!send.length && /sign in to (apply|continue)|log in to (apply|continue)/i.test(page)),
      captcha: captcha(),
      already: !send.length && ALREADY.test(page),
      submit: send.length,
      disabled: send.length === 1 && off(send[0]),
      next: nextButtons().length,
      controls: all("input, select, textarea").filter((e) => e.type !== "hidden").length,
      resume: all("input[type=file]").some((e) => present(e) && !ignored(e) && RESUME.test(`${labelOf(e).text} ${e.name} ${e.id}`)),
      contact: all("input[type=email], input[name*=email i]").some(shown) && all(CONTROL).filter(shown).length >= 3,
      way: !!way(),
    };
  }

  // ---------- from a job's page to its form, on sites that aren't known ----------
  const RESUME = /r[eé]sum[eé]|\bcv\b|curr[ií]cul|lebenslauf|hoja de vida/i;
  const APPLY = /^((click )?(here )?to )?apply( now| here| online| today| directly)?( (for|to) (this |the )?(job|position|role|opening|vacancy))?( now| here)?( (on|at|via|through) .{2,40})?$|^(start|begin) (my |your )?application$|^i'?m interested$|^(jetzt |online |hier )?bewerben$|^postuler( maintenant| en ligne)?$|^(solicitar|inscribirse|aplicar)( ahora)?$/i;
  const EMBEDDED = /^https:\/\/((job-)?boards(\.eu)?\.greenhouse\.io\/embed\/job_app|jobs\.(lever\.co|ashbyhq\.com)\/)/;
  const clickable = () => all("a[href], button, [role=button], input[type=button], input[type=submit]").filter((b) => shown(b) && !ignored(b));

  const applies = () => clickable().filter((b) => !b.getAttributeNames().some((n) => /sitekey/.test(n)) && APPLY.test(buttonText(b).replace(/[^\p{L}\p{N} ']+/gu, " ").trim()));

  // {url} to go to, {text} of the one button to press, {many: true} when it isn't clear which job one is for, or null.
  function way() {
    const frame = all("iframe").find((f) => EMBEDDED.test(f.src));
    if (frame) return { url: frame.src };
    // A form of the site itself in a frame: it opens as well by itself.
    for (const f of all("iframe")) {
      let doc = null;
      try { doc = f.contentDocument; } catch { /* another site's */ }
      if (doc && shown(f) && /^https:/.test(f.src) && doc.querySelector("input[type=file]") && doc.querySelector("input[type=email], input[name*=email i]")) return { url: f.src };
    }
    // A site that checks for robots behind its Apply button wants a person to press it.
    const found = applies();
    const links = [...new Set(found.filter((b) => b.tagName === "A" && /^https?:/.test(b.href) && b.href.split("#")[0] !== location.href.split("#")[0]).map((b) => b.href))];
    if (links.length === 1) return { url: links[0].replace(/^http:/, "https:") };
    if (links.length) { // a listing repeats its own Apply link, and related jobs have one each
      const times = links.map((u) => found.filter((b) => b.href === u).length), top = Math.max(...times);
      const own = links.filter((u, i) => times[i] === top);
      return top > 1 && own.length === 1 ? { url: own[0].replace(/^http:/, "https:") } : { many: true };
    }
    const names = [...new Set(found.map(buttonText))];
    return names.length === 1 && found.length <= 2 ? { text: names[0] } : names.length ? { many: true } : null;
  }
  const texts = () => [...new Set(clickable().map(buttonText).filter((t) => t && t.length <= 60))].slice(0, 60);
  let pressedOnce = "";
  function press(name) {
    const hits = clickable().filter((b) => buttonText(b) === name);
    if (hits.some((b) => b.getAttributeNames().some((n) => /sitekey/.test(n)))) return false;
    if (!hits.length || hits.length > 2 || SEND.test(name) || pressedOnce === location.href + name) return false;
    pressedOnce = location.href + name;
    if (hits[0].target) hits[0].target = "_self";
    hits[0].click();
    return true;
  }
  // Whether the page is about this job: most of the title's words are on it.
  function about(title) {
    const list = [...new Set(title.toLowerCase().match(/[\p{L}\p{N}+#]{3,}/gu) || [])], page = `${document.title} ${body()}`.toLowerCase();
    return !list.length || list.filter((w) => page.includes(w)).length >= Math.ceil(list.length * 0.6);
  }

  const thanks = (page) => (page.match(DONE) || []).map((t) => t.toLowerCase());
  const times = (list, t) => list.filter((x) => x === t).length;

  // Taken just before submit, so that words already on the form don't count as an answer from the site.
  const baseline = () => ({ done: thanks(body()), failed: count(body(), FAILED), code: CODE.test(body()), errors: errors(), already: ALREADY.test(body()), url: location.href });

  function outcome(before) {
    const page = body();
    const moved = location.href !== before.url;
    if (moved && /\/(confirmation|thanks|thank-you|submitted)\/?$/i.test(location.pathname)) return { result: "applied" };
    if (all(".ashby-application-form-success-container").some(shown)) return { result: "applied" }; // the company chooses the words
    if (captcha()) return { result: "captcha" };
    if (!before.code && CODE.test(page) && all("input").some((i) => i.type !== "hidden" && shown(i))) return { result: "code" };
    const fresh = errors().filter((e) => !before.errors.includes(e));
    const s = status(), told = thanks(page);
    if (s.closed) return { result: "closed" };
    if (!before.already && ALREADY.test(page)) return { result: "error", detail: "The site says you already applied for this job" };
    // Words that were there before submit don't count, not even at a new address.
    const said = told.some((t) => times(told, t) > times(before.done, t));
    if (said && !fresh.length && count(page, FAILED) <= before.failed) return { result: "applied" };
    // "rejected" tells Dossier that nothing was sent, so the form must still be there or the site must say so.
    if (fresh.length) return { result: (s.submit || fresh.some((e) => count(e, FAILED))) && !fresh.every((e) => BROKE.test(e)) ? "rejected" : "error", detail: fresh.join("; ").slice(0, 1000) };
    if (moved && s.login) return { result: "login" };
    return null;
  }

  // Fields the browser's own checks would refuse, which stops a submit without a word.
  function invalid() {
    const [button] = submitButtons();
    const form = button && !button.formNoValidate && button.form; // Lever's is a plain button that presses a hidden submit
    if (!form || form.noValidate) return [];
    return [...new Set([...form.elements].filter((e) => e.willValidate && !e.validity.valid).map((e) => bare(labelOf(e).text) || e.name))];
  }

  let sent = false; // whatever happens, one press per page
  function submit() {
    const list = submitButtons();
    if (sent || list.length !== 1 || off(list[0])) return sent;
    sent = true;
    list[0].click();
    return true;
  }
  function next() {
    const list = nextButtons();
    if (list.length !== 1 || off(list[0])) return false;
    list[0].click();
    return true;
  }

  // Each call from outside starts with a new look at the page's components.
  const calls = { collect, openCombo, typeCombo, options, pickOption, closeCombo, fill, attach, values, busy, status, baseline, outcome, invalid, submit, next, way, texts, press, about, mark, reveal, place, left };
  globalThis.DossierForm = Object.fromEntries(Object.entries(calls).map(([name, run]) => [name, (...args) => { inside = null; return run(...args); }]));
})();
