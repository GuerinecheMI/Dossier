/* Where the extension brings people right after it's installed: #/connect */
import { h } from "../lib/dom.js";
import { go } from "../lib/router.js";
import { connector } from "../parts/connect.js";

export default {
  title: "Connect your browser",
  async open(root) {
    root.append(h("div", { class: "page narrowpage" }, h("h1", { tabindex: "-1" }, "Connect your browser"), h("p", { class: "lead" }, "Dossier fills in application forms through its browser extension."), connector(() => setTimeout(() => go("today"), 1200))));
  },
};
