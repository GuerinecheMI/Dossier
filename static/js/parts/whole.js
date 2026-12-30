/* The profile has to be whole before anything is sent. What it needs is decided in app/complete.py. */
import { $, h, memory } from "../lib/dom.js";
import { go } from "../lib/router.js";
import { profile, refresh, saveProfile, state } from "../lib/store.js";
import { dialog, field, guard, read, toast } from "../lib/ui.js";
import { CONTACT, FACTS, picks, wrong } from "../screens/profile.js";

const NEEDS = { email: "Add an email address employers can reply to", work: "Add a job, a project or a school" };
const SKILLS = { key: "skills", label: "Your skills", list: true, placeholder: "Add a skill", hint: "Press Enter after each one" };

/* Asks for everything that's missing, in one box. Resolves to true when the profile can be sent with. */
export async function wholeProfile() {
  await refresh();
  const { needed, asked } = state.gaps;
  if (!needed.length && (!asked.length || memory.get("asked"))) return true;
  const p = await profile(true);
  return new Promise((done) => {
    let ok = false;
    const contact = CONTACT.filter((f) => needed.includes(f.key)).map((f) => field({ ...f, value: p[f.key] })), skills = needed.includes("skills") && field(SKILLS);
    const facts = h("div", { class: "grid" }, FACTS.filter((f) => asked.includes(f.key)).map((f) => {
      const el = field(f);
      if (f.key === "work_in" && p.country) { const add = h("div", { class: "suggest" }, "You live in", h("button", { type: "button", onclick: () => { const box = $("input", el); box.value = p.country + ","; box.dispatchEvent(new Event("input")); add.remove(); } }, p.country)); $(".chips", el).after(add); }
      return el;
    }), asked.includes("adult") && picks({ label: "Are you 18 or older?", key: "adult", options: ["Yes", "No"] }));
    const leave = (part) => { d.close(); go("profile"); toast(part); };
    const mine = h("div", { class: "grid" }, contact, skills);
    const work = needed.includes("work"), save = guard(async (e) => {
      e.preventDefault();
      const said = read(mine);
      for (const f of [...contact, skills].filter(Boolean)) { const box = $("[data-key]", f), v = said[box.dataset.key]; if (!v.length || (box.dataset.key === "email" && !/^\S+@\S+\.\S+$/.test(v))) return wrong(f, box.dataset.key === "email" ? NEEDS.email : "Forms ask for this, so it can't stay empty"); }
      const more = read(facts), fresh = await profile(true);
      await saveProfile({ ...fresh, ...said, facts: { ...fresh.facts, ...more } });
      memory.set("asked", true); // what was left blank here was left blank on purpose
      await refresh();
      if (state.gaps.needed.length) return leave(NEEDS.work);
      ok = true;
      d.close();
    });
    const d = dialog(needed.length ? "Finish your profile first" : "Questions nearly every form asks", h("form", { class: "whole", novalidate: true, onsubmit: save },
      h("p", {}, needed.length ? "Dossier fills in forms from your profile, and nothing is sent while these are missing." : "Answer them once and Dossier fills them in from now on. Leave out what you would rather answer each time."),
      needed.some((k) => k !== "work") && mine, work && h("p", {}, "Your profile also needs a job, a project or a school. That goes on the Profile page."),
      facts.childNodes.length > 0 && [needed.length > 0 && h("h3", {}, "Nearly every form also asks"), needed.length > 0 && h("p", { class: "quiet" }, "Leave out what you would rather answer each time."), facts],
      h("footer", {}, h("button", { type: "button", class: "btn", onclick: () => d.close() }, "Not now"), h("button", { class: "btn key" }, work ? "Save and open Profile" : "Save and carry on"))), { cls: "ask", onclose: () => done(ok) });
  });
}
