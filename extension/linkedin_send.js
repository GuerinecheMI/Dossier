/* Sends one message from a LinkedIn profile, when the person turned that on. The side panel runs it in a tab of its own, so it has to stand
   on its own. It goes by what buttons are called, and gives up at the first thing it doesn't expect, leaving the tab for the person.
   msg: {name, note, message}. Returns {state: "sent" | "failed" | "unsure", why, stop}. "failed" means nothing left. stop means LinkedIn
   objected, so no more should be tried. */
async function sendOnLinkedIn(msg) {
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const wait = async (find, ms = 8000) => { for (const end = Date.now() + ms; ; await sleep(250)) { const got = find(); if (got || Date.now() > end) return got; } };
  const shown = (el) => !!el && el.getClientRects().length > 0;
  const text = (el) => (el?.innerText || "").replace(/\s+/g, " ").trim();
  const flat = (s) => s.toLowerCase().replace(/\s+/g, " ").trim();
  const buttons = (root) => [...root.querySelectorAll('button, [role="button"], [role="menuitem"]')].filter(shown);
  const button = (root, re) => buttons(root).find((b) => !b.disabled && b.getAttribute("aria-disabled") !== "true" && (re.test(text(b)) || re.test(b.getAttribute("aria-label") || "")));
  const failed = (why, stop = false) => ({ state: "failed", why, stop });
  const objects = () => /weekly invitation limit|unusual activity|security verification|temporarily restricted|account has been restricted/i.test(document.body.innerText);
  const SEND = /^(send|send invitation|envoyer)$/i;

  if (/\/(checkpoint|authwall|login|uas)/.test(location.pathname)) return failed("LinkedIn wants you to sign in or confirm who you are", true);
  const heading = await wait(() => [...document.querySelectorAll("h1")].find(shown));
  if (!heading) return failed("The profile didn't load");
  if (objects()) return failed("LinkedIn is showing a warning or a limit", true);
  const name = flat(msg.name);
  if (!flat(text(heading)).startsWith(name)) return failed("The profile is somebody else's");
  let card = heading.closest("section");
  if (!card) return failed("The profile looks different from what was expected");

  const chat = () => [...document.querySelectorAll('[role="textbox"][contenteditable="true"]')].filter(shown).map((box) => {
    let around = box.parentElement;
    while (around && around !== document.body && !button(around, SEND) && !buttons(around).some((b) => SEND.test(text(b)))) around = around.parentElement;
    return around && around !== document.body && flat(around.innerText).includes(name) ? { box, around } : null; // never somebody else's open chat
  }).find(Boolean);

  if (/(^|[\s•·])(1st|1er)\b/.test(card.innerText)) { // already connected
    const open = button(card, /^message\b/i);
    if (!open) return failed("No Message button was found");
    open.click();
    const found = await wait(chat);
    if (!found) return failed("The message box didn't open");
    if (text(found.box)) return failed("Something is already typed in that chat");
    found.box.focus();
    document.execCommand("insertText", false, msg.message);
    await sleep(600);
    if (flat(found.box.innerText).replace(/\s/g, "") !== flat(msg.message).replace(/\s/g, "")) return failed("The message couldn't be typed");
    const send = button(found.around, SEND);
    if (!send) return failed("No Send button was found");
    send.click();
    return (await wait(() => !text(found.box))) ? { state: "sent" } : { state: "unsure", why: "The message box didn't empty" };
  }

  if (button(card, /^(pending|en attente)\b/i)) return failed("An invitation is already waiting");
  const CONNECT = /^(connect|se connecter)$|^invite .+ to connect$/i;
  let connect = button(card, CONNECT);
  if (!connect) {
    button(card, /^(more|more actions|plus)$/i)?.click();
    await sleep(600);
    connect = button(card, CONNECT) || [...document.querySelectorAll('[role="menu"]')].filter(shown).map((m) => button(m, CONNECT)).find(Boolean);
  }
  if (!connect) return failed("No Connect button was found");
  connect.click();
  const dialog = () => [...document.querySelectorAll('[role="dialog"]')].find(shown);
  if (!(await wait(dialog))) return failed("LinkedIn didn't ask about a note, so check whether an invitation went without one");
  button(dialog(), /^(add a note|add a free note|ajouter une note)$/i)?.click();
  const field = await wait(() => dialog()?.querySelector("textarea"), 5000);
  if (!field) return failed("LinkedIn didn't offer a place for a note");
  Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value").set.call(field, msg.note);
  field.dispatchEvent(new Event("input", { bubbles: true }));
  await sleep(600);
  if (field.value !== msg.note) return failed("The note didn't fit");
  const send = button(dialog(), SEND);
  if (!send) return failed("No Send button was found");
  send.click();
  const gone = await wait(() => !field.isConnected || !shown(field));
  if (objects()) return { state: "unsure", why: "LinkedIn showed a warning or a limit", stop: true };
  return gone ? { state: "sent" } : { state: "unsure", why: "The invitation window stayed open" };
}
