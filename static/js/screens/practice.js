/* #/practice opens an empty copy of Dossier, the way a new user meets it. */
import { h } from "../lib/dom.js";
import { post } from "../lib/api.js";
import { state } from "../lib/store.js";
import { go } from "../lib/router.js";
import { empty } from "../lib/ui.js";

export default {
  title: "Practice copy",
  async open(root) {
    if (state.practice) return go("welcome");
    root.append(h("div", { class: "page" }, empty("Opening a practice copy", "An empty Dossier, from the very first step.")));
    location.href = (await post("/api/practice")).url;
  },
};
