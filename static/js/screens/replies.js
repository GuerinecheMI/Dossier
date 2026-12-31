/* Employers' answers, read from the person's own mailbox. See docs/replies.md. */
import { h, icon, swap } from "../lib/dom.js";
import { get, post } from "../lib/api.js";
import { age, company, count, since, STAGES, title } from "../lib/format.js";
import { refresh } from "../lib/store.js";
import { ask, dialog, empty, field, guard, menuButton, read, toast } from "../lib/ui.js";
import { logo } from "../parts/job-bits.js";
import { move } from "../parts/moves.js";
import { wrong } from "./profile.js";

const KINDS = { interview: "Interview", offer: "Offer", rejected: "They said no", task: "Test or task", received: "They got it", other: "Message" };
const HELP = { gmail: "https://support.google.com/accounts/answer/185833" };

export default {
  title: "Replies",
  async open(root) {
    let d = await get("/api/replies"), dead = false, timer = 0;
    const box = h("div", { class: "page replies" }), open = new Set(), fresh = new Set(d.replies.filter((r) => !r.seen).map((r) => r.id));
    root.append(box);

    const connect = () => {
      const user = field({ key: "user", label: "Your email address", type: "email", value: d.user, required: true, wide: true, autocomplete: "off" });
      const password = field({ key: "password", label: "App password", type: "password", required: true, wide: true, autocomplete: "new-password", hint: "Not your usual password. Your provider makes one for a single program, and you can cancel it there at any time" });
      const host = field({ key: "host", label: "Incoming mail server (IMAP)", placeholder: "Found by itself for Gmail, Yahoo, iCloud and others", value: d.host, wide: true });
      const form = h("form", { onsubmit: guard(async (e) => {
        e.preventDefault();
        const go = form.querySelector(".key");
        if (go.getAttribute("aria-busy") === "true") return;
        go.setAttribute("aria-busy", "true");
        try { d = await post("/api/replies/mailbox", read(form)); box_.close(); toast("Mailbox connected. Looking for replies"); draw(); watch(); } catch (x) { if (x.code === 0) throw x; wrong(/server|IMAP|address and/.test(x.message) ? password : user, x.message); } finally { go.removeAttribute("aria-busy"); }
      }) }, h("p", {}, "Gmail needs 2-Step Verification for this. ", h("a", { href: HELP.gmail, target: "_blank", rel: "noopener noreferrer" }, "How to make an app password")), user, password, host,
      h("footer", {}, h("button", { class: "btn", type: "button", onclick: () => box_.close() }, "Cancel"), h("button", { class: "btn key" }, "Connect")));
      const box_ = dialog("Connect your mailbox", form, { cls: "ask" });
      user.querySelector("input").focus();
    };
    const forget = guard(async () => { if (!(await ask({ title: "Stop reading your mailbox?", text: "Dossier forgets the address and the app password. The replies you already have stay.", ok: "Stop reading" }))) return; d = await post("/api/replies/mailbox", { user: "" }); draw(); toast("Dossier no longer reads your mailbox"); });
    const look = guard(async () => { d = await post("/api/replies/look"); draw(); watch(); });

    const card = (r) => {
      const act = guard(async () => { if (await move(r.job.id, r.to)) await again(); });
      const change = (kind) => guard(async () => { await post("/api/replies/" + r.id, { kind }); await again(); })();
      const drop = guard(async () => { await post("/api/replies/" + r.id, { hidden: true }); await again(); toast("Taken out. It won't come back"); });
      const words = h("details", { class: "mail", open: open.has(r.id) }, h("summary", {}, h("span", { class: "cut", dir: "auto" }, r.subject), icon("down", 18)), h("p", { class: "body", dir: "auto" }, r.body || "This email has no text."), r.gmail && h("a", { class: "link", href: "https://mail.google.com/mail/#search/" + encodeURIComponent("rfc822msgid:" + r.gmail), target: "_blank", rel: "noopener noreferrer" }, "Open it in Gmail"));
      words.addEventListener("toggle", () => (words.open ? open.add(r.id) : open.delete(r.id)));
      return h("li", { class: "reply" + (fresh.has(r.id) ? " new" : ""), "data-id": r.id }, logo(r.job, 44),
        h("div", { class: "words" }, h("div", { class: "between" }, h("h2", {}, h("a", { href: `#/job/${r.job.id}/notes`, dir: "auto" }, `${company(r.job)}`), h("span", { class: "tag " + r.kind }, r.says), fresh.has(r.id) && h("span", { class: "tag" }, "New")), h("time", { class: "quiet", datetime: r.at }, age(r.at))),
          h("p", { class: "quiet", dir: "auto" }, `${title(r.job)}. From ${r.sender}. Now in ${STAGES[r.job.status]}`), words),
        h("div", { class: "acts" }, r.to && h("button", { class: "btn small", onclick: act }, `Move to ${STAGES[r.to]}`), r.job.status === "interview" && h("a", { class: "btn small", href: `#/job/${r.job.id}/interview` }, "Get ready"),
          menuButton({ class: "tool", "aria-label": `More for the reply from ${company(r.job)}` }, icon("more", 18), () => [...Object.entries(KINDS).filter(([k]) => k !== r.kind).map(([k, name]) => ({ label: `It's this: ${name}`, onclick: () => change(k) })), "-", { label: "Not about this job", icon: "close", onclick: () => drop() }], { align: "end" })));
    };
    function draw() {
      if (dead) return;
      const on = !!d.user;
      swap(box, h("header", { class: "pagehead" }, h("div", {}, h("h1", {}, "Replies"), h("p", {}, on ? "What employers answered, read from your inbox. Dossier keeps only emails about jobs you applied to, and changes nothing in your mailbox." : "See what employers answered next to each application.")),
        on && h("div", { class: "acts" }, h("span", { class: "quiet", role: "status" }, d.looking ? "Looking now" : d.at ? `${d.user}, checked ${since(d.at)}` : d.user), h("button", { class: "btn", onclick: look, disabled: d.looking }, icon("refresh", 18), "Look now"), menuButton({ class: "tool", "aria-label": "Mailbox" }, icon("sliders"), () => [{ label: "Use another mailbox", icon: "letter", onclick: connect }, { label: "Stop reading my mailbox", icon: "close", onclick: forget }], { align: "end" }))),
      d.error && h("div", { class: "notice" }, icon("warn"), h("p", {}, h("b", {}, d.error), " ", h("button", { class: "link", onclick: connect }, "Change the mailbox"))),
      !on && h("section", { class: "panel offer" }, h("h2", {}, d.possible ? "Connect your mailbox" : "This needs the Dossier app"),
        d.possible ? [h("ul", { class: "tips" }, h("li", {}, "Dossier looks in your inbox every half hour for answers to the applications you sent."), h("li", {}, "Emails about anything else are never kept, and none are sent to an AI or to anybody."), h("li", {}, "It only reads. It can't answer, delete or mark an email, and it asks you before it moves a job."), h("li", {}, "It works with Gmail, Yahoo, iCloud and most others. Outlook and Hotmail don't allow it.")), h("div", { class: "acts" }, h("button", { class: "btn key", onclick: connect }, "Connect my mailbox"))]
          : h("p", {}, "A browser extension can't open a mailbox, and the practice copy never does. The app for your computer can.")),
      d.replies.length ? h("ul", { class: "replylist" }, d.replies.map(card)) : on && !d.error && empty(d.looking ? "Looking through your inbox" : "No replies yet", d.sent ? `Dossier is watching for answers to ${count(d.sent, "application")}. They show up here.` : "Once you've sent an application, answers to it show up here."));
    }
    const again = async () => { const got = await get("/api/replies"); if (dead) return; for (const r of got.replies) if (!r.seen) fresh.add(r.id); d = got; draw(); if (d.unread) { await post("/api/replies/seen"); refresh().catch(() => {}); } };
    function watch() { clearTimeout(timer); timer = setTimeout(async () => { if (dead) return; try { await again(); } catch { /* the notice about a stopped server is already up */ } if (!dead && d.looking) watch(); }, 1500); }
    draw();
    if (d.unread) post("/api/replies/seen").then(refresh).catch(() => {});
    if (d.looking) watch();
    const slow = setInterval(() => { if (!document.hidden && !box.querySelector("details[open]")) again().catch(() => {}); }, 60000);
    return { close() { dead = true; clearTimeout(timer); clearInterval(slow); } };
  },
};
