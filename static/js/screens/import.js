/* "Make my CV" inside the app. The page itself is shared with the browser extension: extension/cv/maker.js. */
import { h } from "../lib/dom.js";
import { again, go } from "../lib/router.js";
import { poll, profile, saveProfile } from "../lib/store.js";
import { ask, toast } from "../lib/ui.js";
import { mount } from "/cv/maker.js";

export default {
  title: "Make my CV", cls: "fixed",
  async open(root) {
    const box = h("div", {}), first = !(await profile(true)).full_name;
    let done = false;
    root.append(box);
    const page = await mount(box, {
      load: async () => ({ profile: await profile(true) }),
      async save(next, was) {
        await saveProfile(next);
        poll();
        done = true;
        go(first ? "welcome/1" : "profile");
        toast("Saved to your profile", first ? {} : { action: "Undo", onaction: async () => { await saveProfile(was); poll(); again(); toast("Your profile is as it was"); } });
      },
    });
    return {
      dirty: () => !done && page.dirty(),
      async close(force) {
        if (!done && !force && page.dirty() && !(await ask({ title: "Leave without saving?", text: "What was read isn't in your profile yet.", ok: "Leave", cancel: "Stay" }))) return false;
        page.stop();
        return true;
      },
    };
  },
};
