/* Every application by stage, as folders side by side or as one table. */
import { $, $$, h, icon, later, memory, swap, typing } from "../lib/dom.js";
import { age, company, count, day, daysAgo, num, STAGES, title } from "../lib/format.js";
import { state } from "../lib/store.js";
import { choice, empty, guard, menuButton, waiting } from "../lib/ui.js";
import { logo, score } from "../parts/job-bits.js";
import { approve, move } from "../parts/moves.js";
import { auto, itemOf, loadAuto, needs, onAuto, short } from "../parts/dock.js";

const FLOW = ["shortlist", "ready", "applied", "interview", "offer", "rejected"];
const SENT = ["applied", "interview", "offer", "rejected"], QUIET = 10;
const HINTS = {
  shortlist: ["Jobs you shortlist wait here until you've read the letter.", "Choose jobs", "#/jobs"],
  ready: ["Approve a letter and the job comes here, ready to send."],
  applied: ["Applications you've sent come here."],
  interview: ["When a company invites you, move the job here."],
  offer: ["The one you're doing this for goes here."],
  rejected: ["Nobody has said no."],
};
const by = (f) => (a, b) => f(a).localeCompare(f(b), undefined, { sensitivity: "base" });
const COLUMNS = [["job", "Job", by(title), 1], ["company", "Company", by(company), 1], ["stage", "Stage", (a, b) => FLOW.indexOf(a.status) - FLOW.indexOf(b.status), 1], ["match", "Match", (a, b) => a.score - b.score, -1], ["moved", "Last move", (a, b) => (a.moved_at || "").localeCompare(b.moved_at || ""), -1]];
const canGo = (from, to) => from !== to && !(to === "ready" && SENT.includes(from)); // something already sent can't be sent again
const quietDays = (j) => (j.status === "applied" && daysAgo(j.moved_at) >= QUIET ? daysAgo(j.moved_at) : 0);
/* "Today" goes small inside a sentence, "12 Nov" keeps its capital. */
const low = (iso) => age(iso).replace(/^[TY]/, (c) => c.toLowerCase());
const calm = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

/* The one line that matters at this stage: [text, icon, does it need the person, address]. */
function news(j) {
  const item = itemOf(j.id), on = auto.data?.settings.on;
  if (needs(item) && !SENT.includes(j.status)) return [short(item), "chat", true, "#/auto/" + j.id];
  const sent = "Sent " + low(j.applied_at);
  if (j.status === "shortlist") return ["Letter to approve", "letter"];
  if (j.status === "ready") return [item?.state === "filling" ? "Filling the form now" : item?.state === "submitting" ? "Sending now" : item?.state === "queued" ? (on ? "Queued" : "Queued, auto-apply is off") : "Open the form and send it", item ? "bolt" : "out"];
  if (j.status === "applied") return quietDays(j) ? [`No news for ${count(quietDays(j), "day")}, follow up?`, "clock", true, `#/job/${j.id}/notes`] : [sent, "send"];
  if (j.status === "interview") return ["Get ready for it", "chat", false, `#/job/${j.id}/interview`];
  return ["Updated " + low(j.moved_at), "clock"];
}

export default {
  title: "Applications", cls: "fixed",
  async open(root) {
    let jobs = [], q = "", view = memory.get("apps.view", "board"), stage = memory.get("apps.stage", "shortlist"), sort = memory.get("apps.sort", ["moved", -1]), openRejected = memory.get("apps.rejected", false), drag = null, dirty = false, dead = false;
    if (!FLOW.includes(stage)) stage = "shortlist";
    if (!COLUMNS.some(([k]) => k === sort[0])) sort = ["moved", -1];
    const cards = new Map(), narrow = matchMedia("(max-width: 900px)");
    const search = h("input", { type: "search", placeholder: "Filter by job or company", "aria-label": "Filter by job or company", autocomplete: "off" });
    const next = h("div", { class: "next" }), body = h("div", { class: "appsbody" });
    const views = choice("Show as", [{ value: "board", label: "Board", icon: "board" }, { value: "table", label: "Table", icon: "list" }], view === "table" ? "table" : "board", (v) => { view = v; memory.set("apps.view", v); draw(); });
    const head = h("header", { class: "appshead" }, h("h1", {}, "Applications"), h("label", { class: "inline" }, icon("search", 18), search), views, h("span", { class: "grow" }), h("a", { class: "btn replylink", href: "#/replies" }, icon("letter", 18), "Replies", state.replies > 0 && h("b", { class: "tag key" }, num(state.replies))), next);
    root.append(head, body);
    swap(body, h("div", { class: "board loading" }, FLOW.slice(0, 5).map(() => h("section", { class: "folder" }, h("div", { class: "fbody" }, waiting(4))))));

    const found = () => { const parts = q.toLowerCase().split(/\s+/).filter(Boolean); return parts.length ? jobs.filter((j) => { const text = `${j.title} ${j.company} ${j.location}`.toLowerCase(); return parts.every((p) => text.includes(p)); }) : jobs; };
    const of = (list, s) => list.filter((j) => j.status === s);
    const address = (j) => `#/job/${j.id}${j.status === "shortlist" ? "/letter" : ""}`;

    /* ---------- moving ---------- */
    const place = async (id, to, from) => {
      const j = jobs.find((x) => x.id === id);
      if (!j || !canGo(j.status, to)) return;
      const old = { status: j.status, moved_at: j.moved_at }, focus = root.contains(document.activeElement);
      Object.assign(j, { status: to, moved_at: new Date().toISOString() });
      jobs.sort((a, b) => (b.moved_at || "").localeCompare(a.moved_at || ""));
      draw(from ? id : null);
      if (focus && !from) focusCard(id);
      let done = null;
      try { done = to === "ready" ? await approve(id) : await move(id, to); }
      finally { if (!done && !dead) { Object.assign(j, old); jobs.sort((a, b) => (b.moved_at || "").localeCompare(a.moved_at || "")); draw(); } }
    };
    const send = guard(place);
    const approveIt = guard((e, id) => place(id, "ready"));
    const moveItems = (j) => [...FLOW, "skipped"].filter((s) => canGo(j.status, s)).map((s) => ({ label: s === "ready" ? "Approve, move to Ready to send" : `Move to ${STAGES[s]}`, onclick: () => (s === "skipped" ? guard(move)(j.id, s) : send(j.id, s)) }));
    const focusCard = (id) => ($(`[data-id="${id}"] .more`, body) || $("[role=tab][aria-selected=true]", body))?.focus({ preventScroll: true });
    const more = (j) => menuButton({ class: "tool more", "aria-label": `Move ${title(j)}`, title: "Move" }, icon("more", 18), () => moveItems(j), { align: "end" });

    /* ---------- one card ---------- */
    const card = (j) => {
      const [text, pic, call, href] = news(j), sig = JSON.stringify([j.title, j.company, j.logo, j.status, j.noted, text, href]), had = cards.get(j.id);
      if (had?.sig === sig) return had.el;
      const el = h("li", { class: "appcard", "data-id": j.id },
        logo(j, 38),
        h("div", { class: "what" }, h("a", { class: "t", href: address(j), draggable: "false", dir: "auto" }, title(j)), h("p", { class: "s" }, h("span", { class: "cut", dir: "auto" }, company(j)), j.noted && h("span", { class: "noted", title: "Has notes" }, icon("note", 15), h("span", { class: "sr" }, "Has notes")))),
        more(j),
        h("div", { class: "line" }, h(href ? "a" : "p", { class: "news" + (call ? " call" : ""), href, draggable: href ? "false" : null }, icon(pic, 16), h("span", {}, text)),
          j.status === "shortlist" && h("button", { class: "btn small", onclick: (e) => approveIt(e, j.id), "aria-label": `Approve ${title(j)}` }, "Approve")));
      cards.set(j.id, { sig, el });
      return el;
    };

    /* ---------- the board ---------- */
    const flabel = (s, n) => [h("span", {}, STAGES[s]), h("span", { class: "n" }, num(n))];
    const pile = (s, list, some) => {
      const [text, label, href] = HINTS[s];
      return [h("div", { class: "slot", "aria-hidden": "true" }, s === "ready" ? "Approve it" : `Move to ${STAGES[s]}`),
        list.length ? h("ul", { class: "cards" }, list.map(card)) : h("div", { class: "none" }, h("p", {}, some ? "Nothing here matches the filter." : text), !some && label && h("a", { class: "btn small", href }, label))];
    };
    const scrolls = () => Object.fromEntries($$(".fbody", body).map((x) => [x.closest(".folder").dataset.stage, x.scrollTop]));
    const drawBoard = (list) => {
      const top = scrolls(), left = $(".board", body)?.scrollLeft || 0, strip = $(".strip", body)?.scrollLeft;
      if (narrow.matches) {
        const tabs = h("div", { class: "strip", role: "tablist", "aria-label": "Stage" }, FLOW.map((s) => h("button", { class: "ftab", role: "tab", id: "stage-" + s, "aria-controls": "stage-body", "aria-selected": String(s === stage), tabindex: s === stage ? "0" : "-1", "data-stage": s, onclick: () => pickStage(s) }, flabel(s, of(list, s).length))));
        tabs.addEventListener("keydown", (e) => { const by = { ArrowRight: 1, ArrowLeft: -1 }[e.key]; if (by) { e.preventDefault(); pickStage(FLOW[(FLOW.indexOf(stage) + by + FLOW.length) % FLOW.length]); } });
        swap(body, h("div", { class: "board one" }, tabs, h("section", { class: "folder", "data-stage": stage }, h("div", { class: "fbody scroll", id: "stage-body", role: "tabpanel", "aria-labelledby": "stage-" + stage }, pile(stage, of(list, stage), of(jobs, stage).length)))));
        if (strip != null) tabs.scrollLeft = strip;
        const on = $("[aria-selected=true]", tabs);
        if (on.offsetLeft < tabs.scrollLeft + 16 || on.offsetLeft + on.offsetWidth > tabs.scrollLeft + tabs.clientWidth - 16) tabs.scrollLeft = on.offsetLeft - 40;
      } else {
        const fold = (v) => { openRejected = v; memory.set("apps.rejected", v); draw(); $(".folder.rejected .ftab, .folder.rejected.shut", body)?.focus(); if (v) $(".board", body).scrollLeft = 1e5; };
        const board = h("div", { class: "board" }, FLOW.map((s) => {
          const mine = of(list, s), id = "stage-" + s;
          if (s === "rejected" && !openRejected) return h("button", { class: "folder rejected shut", "data-stage": s, "aria-expanded": "false", "aria-label": `Open Rejected, ${count(mine.length, "job")}`, onclick: () => fold(true) }, h("span", { class: "ftab" }, h("span", { class: "n" }, num(mine.length))), h("span", { class: "fbody" }, h("span", { class: "spine" }, STAGES[s])));
          return h("section", { class: "folder " + s, "data-stage": s, "aria-labelledby": id }, s === "rejected" ? h("h2", { id }, h("button", { class: "ftab", "aria-expanded": "true", title: "Fold it shut", onclick: () => fold(false) }, flabel(s, mine.length), icon("minus", 15))) : h("h2", { class: "ftab", id }, flabel(s, mine.length)),
            h("div", { class: "fbody scroll" }, pile(s, mine, of(jobs, s).length)));
        }));
        swap(body, board);
        board.scrollLeft = left;
      }
      for (const x of $$(".fbody", body)) x.scrollTop = top[x.closest(".folder").dataset.stage] || 0;
    };
    const pickStage = (s) => { stage = s; memory.set("apps.stage", s); draw(); $("#stage-" + s, body)?.focus({ preventScroll: true }); };

    /* ---------- the table ---------- */
    const drawTable = (list) => {
      const top = $(".tablebox", body)?.scrollTop || 0, [key, way] = sort, compare = COLUMNS.find(([k]) => k === key)[2];
      const rows = [...list].sort((a, b) => way * compare(a, b) || (b.moved_at || "").localeCompare(a.moved_at || ""));
      const sortBy = (k, first) => { sort = [k, sort[0] === k ? -sort[1] : first]; memory.set("apps.sort", sort); draw(); $(`[data-sort=${k}]`, body)?.focus(); };
      swap(body, h("div", { class: "tablebox scroll" }, h("table", {},
        h("thead", {}, h("tr", {}, COLUMNS.map(([k, name, , first]) => h("th", { scope: "col", class: k, "aria-sort": k === key ? (way > 0 ? "ascending" : "descending") : null }, h("button", { "data-sort": k, class: k === key ? "on" : null, onclick: () => sortBy(k, first) }, name, icon("down", 15, k !== key ? "off" : way > 0 ? "up" : "")))), h("th", { class: "do" }, h("span", { class: "sr" }, "Move")))),
        h("tbody", {}, rows.map((j) => { const [text, , call, href] = news(j); return h("tr", { "data-id": j.id, onclick: (e) => { if (!e.target.closest("a, button") && !String(getSelection())) location.hash = address(j); } },
          h("td", { class: "job" }, h("div", {}, logo(j, 36), h("div", {}, h("a", { class: "t", href: address(j), dir: "auto" }, title(j)), h("p", { class: "s under", dir: "auto" }, company(j))), j.noted && h("span", { class: "noted", title: "Has notes" }, icon("note", 16), h("span", { class: "sr" }, "Has notes")))),
          h("td", { class: "company", dir: "auto" }, company(j)), h("td", { class: "stage" }, h("b", {}, STAGES[j.status]), h(href ? "a" : "p", { class: "s" + (call ? " call" : ""), href }, text)), h("td", { class: "match" }, score(j.score)), h("td", { class: "moved", title: day(j.moved_at) }, age(j.moved_at)), h("td", { class: "do" }, more(j))); })))));
      $(".tablebox", body).scrollTop = top;
    };

    /* ---------- the next thing to do ---------- */
    const drawNext = () => {
      const letters = of(jobs, "shortlist"), ready = of(jobs, "ready").filter((j) => !itemOf(j.id)), silent = jobs.filter(quietDays).sort((a, b) => a.moved_at.localeCompare(b.moved_at)), fresh = state.counts.inbox;
      const key = (label, href) => h("a", { class: "btn key", href }, label);
      swap(next, !jobs.length ? null : letters.length ? key(letters.length === 1 ? "Review the letter" : `Review ${letters.length} letters`, address(letters[0]))
        : ready.length ? key(ready.length === 1 ? "Send the application" : `Send ${ready.length} applications`, address(ready[0]))
        : silent.length ? key(silent.length === 1 ? "Follow up on one" : `Follow up on ${silent.length}`, `#/job/${silent[0].id}/notes`)
        : fresh ? key("Choose new jobs", "#/jobs") : null);
    };
    const draw = (hide) => {
      if (dead) return;
      if (drag) { dirty = true; return; }
      const had = body.contains(document.activeElement) ? document.activeElement : null, holder = had?.closest("[data-id]")?.dataset.id, was = had && (["more", "t", "news", "btn"].find((c) => had.classList.contains(c)));
      const before = new Map($$(".appcard", body).map((x) => [x.dataset.id, x.getBoundingClientRect()]));
      const list = found();
      drawNext();
      body.classList.toggle("astable", view === "table");
      if (!jobs.length) swap(body, empty("No applications yet", "Shortlist a job you like. Dossier writes the letter, and you follow it from here to the answer.", h("a", { class: "btn key", href: "#/jobs" }, state.counts.inbox ? `Choose from ${count(state.counts.inbox, "new job")}` : "Go to Jobs")));
      else if (!list.length) swap(body, empty("Nothing matches", "No application has these words in its title, company or place.", h("button", { class: "btn", onclick: () => { search.value = q = ""; draw(); search.focus(); } }, "Clear the filter")));
      else if (view === "table") drawTable(list); else drawBoard(list);
      if (holder && !body.contains(document.activeElement)) ($(`[data-id="${holder}"] .${was || "more"}`, body) || $(`[data-id="${holder}"] .more`, body))?.focus({ preventScroll: true });
      if (before.size && !calm()) for (const el of $$(".appcard", body)) {
        const a = before.get(el.dataset.id), b = el.getBoundingClientRect();
        if (+el.dataset.id === hide) continue;
        if (!a || Math.abs(a.left - b.left) > 4) { if (a || before.size) el.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 180, easing: "ease-out" }); }
        else if (Math.abs(a.top - b.top) > 1) el.animate([{ transform: `translateY(${a.top - b.top}px)` }, { transform: "none" }], { duration: 220, easing: "cubic-bezier(.2,.8,.2,1)" });
      }
    };

    /* ---------- dragging. With a finger it starts after holding still for a moment, so the list still scrolls ---------- */
    let wait = null;
    const forget = () => { clearTimeout(wait?.timer); wait = null; };
    body.addEventListener("dragstart", (e) => e.preventDefault());
    body.addEventListener("contextmenu", (e) => { if (drag || wait?.touch) e.preventDefault(); });
    body.addEventListener("touchmove", (e) => { if (drag) e.preventDefault(); }, { passive: false });
    body.addEventListener("pointerdown", (e) => {
      const el = e.target.closest(".appcard");
      if (!el || drag || e.button || !e.isPrimary || e.target.closest("button")) return;
      forget();
      const touch = e.pointerType !== "mouse";
      wait = { el, x: e.clientX, y: e.clientY, touch, pointer: e.pointerId, timer: touch ? setTimeout(() => lift(wait.x, wait.y), 300) : 0 };
    });
    const lift = (x, y) => {
      const { el, pointer, x: sx, y: sy } = wait, r = el.getBoundingClientRect(), id = +el.dataset.id;
      forget();
      const ghost = el.cloneNode(true);
      ghost.classList.add("ghost");
      ghost.setAttribute("aria-hidden", "true"); ghost.inert = true;
      ghost.style.width = r.width + "px";
      document.body.append(ghost);
      drag = { id, el, ghost, pointer, from: jobs.find((j) => j.id === id).status, dx: sx - r.left, dy: sy - r.top, x, y, over: null };
      try { body.setPointerCapture(pointer); } catch { /* the finger is already gone */ }
      el.classList.add("from"); body.classList.add("dragging");
      for (const f of $$("[data-stage]", body)) f.classList.toggle("cannot", f.dataset.stage !== drag.from && !canGo(drag.from, f.dataset.stage));
      navigator.vibrate?.(12);
      follow(); requestAnimationFrame(creep);
    };
    const follow = () => {
      const { ghost, x, y, dx, dy, from } = drag;
      ghost.style.transform = `translate(${x - dx}px, ${y - dy}px) rotate(1.4deg)`;
      const f = document.elementFromPoint(x, y)?.closest("[data-stage]"), over = f && body.contains(f) && canGo(from, f.dataset.stage) ? f : null;
      if (over !== drag.over) { drag.over?.classList.remove("over"); over?.classList.add("over"); drag.over = over; }
    };
    /* Near an edge the board, or the row of stages, slides along. */
    const creep = () => {
      if (!drag) return;
      const box = $(".strip", body) || $(".board", body), r = box.getBoundingClientRect(), edge = 70, x = drag.x;
      const by = x < r.left + edge ? x - r.left - edge : x > r.right - edge ? x - r.right + edge : 0;
      if (by && (!box.matches(".strip") || drag.y < r.bottom + 30)) { const was = box.scrollLeft; box.scrollLeft += Math.max(-14, Math.min(14, by / 4)); if (box.scrollLeft !== was) follow(); }
      requestAnimationFrame(creep);
    };
    const drop = (go) => {
      const { id, el, ghost, over, pointer } = drag, to = go && over ? over.dataset.stage : null;
      drag = null;
      try { body.releasePointerCapture(pointer); } catch { /* gone already */ }
      over?.classList.remove("over"); body.classList.remove("dragging");
      for (const f of $$(".cannot", body)) f.classList.remove("cannot");
      if (to) { const f = $(`.folder[data-stage="${to}"] .fbody`, body); if (f) f.scrollTop = 0; send(id, to, true); } else if (dirty) draw(id);
      dirty = false;
      /* The card lands where it belongs. When that place is out of sight it goes to the folder or the tab. */
      const home = $(`.appcard[data-id="${id}"]`, body) || (to && $(`[data-stage="${to}"]`, body)) || el, r = home.getBoundingClientRect(), fly = !calm() && r.width > 0;
      const end = () => { ghost.remove(); el.classList.remove("from"); home.classList.remove("from"); };
      if (!fly) return end();
      if (home.matches(".appcard")) home.classList.add("from");
      ghost.animate([{ transform: ghost.style.transform }, { transform: `translate(${r.left}px, ${r.top}px)`, opacity: home.matches(".appcard") ? 1 : 0 }], { duration: 190, easing: "cubic-bezier(.2,.8,.2,1)" }).finished.then(end, end);
    };
    const onmove = (e) => {
      if (drag && e.pointerId === drag.pointer) { drag.x = e.clientX; drag.y = e.clientY; return follow(); }
      if (!wait || e.pointerId !== wait.pointer || Math.hypot(e.clientX - wait.x, e.clientY - wait.y) < (wait.touch ? 10 : 6)) return;
      if (wait.touch) forget(); else lift(e.clientX, e.clientY);
    };
    let justDropped = 0;
    const onup = (e) => { if (drag && e.pointerId === drag.pointer) { justDropped = Date.now(); drop(true); } else forget(); };
    const oncancel = () => { forget(); if (drag) drop(false); };
    body.addEventListener("click", (e) => { if (Date.now() - justDropped < 250) { e.preventDefault(); e.stopPropagation(); } }, true);

    /* ---------- keys ---------- */
    const keys = (e) => {
      if (drag) { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); justDropped = Date.now(); drop(false); } return; }
      if (e.ctrlKey || e.metaKey || e.altKey || e.defaultPrevented || typing(e) || document.querySelector("dialog[open], .menu")) return;
      if (e.key === "/") { e.preventDefault(); return search.focus(); }
      const el = e.target.closest?.(".appcard");
      if (!el || !/^Arrow/.test(e.key)) return;
      const lists = $$(".cards", body).map((u) => $$(".appcard", u)), c = lists.findIndex((l) => l.includes(el)), r = lists[c].indexOf(el);
      const to = { ArrowDown: () => lists[c][r + 1], ArrowUp: () => lists[c][r - 1], ArrowRight: () => lists[c + 1]?.[Math.min(r, lists[c + 1].length - 1)], ArrowLeft: () => lists[c - 1]?.[Math.min(r, lists[c - 1].length - 1)] }[e.key]();
      e.preventDefault();
      if (to) { $(".t", to).focus(); to.scrollIntoView({ block: "nearest", inline: "nearest" }); }
    };
    search.addEventListener("input", later(() => { q = search.value.trim(); draw(); }, 120));
    search.addEventListener("keydown", (e) => { if (e.key === "Escape" && search.value) { e.preventDefault(); search.value = q = ""; draw(); } });

    const take = () => { jobs = auto.jobs.map((j) => ({ ...j })); draw(); };
    const moved = () => { loadAuto().catch(() => {}); };
    const off = onAuto(take), resized = () => { if (drag) drop(false); draw(); };
    addEventListener("keydown", keys, true); addEventListener("pointermove", onmove); addEventListener("pointerup", onup); addEventListener("pointercancel", oncancel); addEventListener("blur", oncancel);
    addEventListener("dossier:moved", moved); narrow.addEventListener("change", resized);
    const close = () => {
      dead = true; forget(); drag?.ghost.remove(); drag = null; off();
      removeEventListener("keydown", keys, true); removeEventListener("pointermove", onmove); removeEventListener("pointerup", onup); removeEventListener("pointercancel", oncancel); removeEventListener("blur", oncancel);
      removeEventListener("dossier:moved", moved); narrow.removeEventListener("change", resized);
    };
    try { await loadAuto(); } catch (e) { close(); throw e; }
    if (!jobs.length && auto.jobs.length) take();
    return { close };
  },
};
