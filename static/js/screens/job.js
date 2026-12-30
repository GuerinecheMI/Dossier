/* One application as a page of its own: #/job/12/letter */
import { quietly } from "../lib/router.js";
import { jobView, READING } from "../parts/job-view.js";

export default {
  title: "Application", cls: "fixed",
  async open(root, [address, tab]) {
    const id = Number(address);
    const pane = root.appendChild(document.createElement("div"));
    pane.className = "sheet scroll alone";
    const view = jobView(pane, id, { tab, back: ["Applications", "#/applications"], ontab: (t) => quietly(`job/${id}${t === READING[0] ? "" : "/" + t}`) });
    view.ready.then(() => { if (view.job) document.title = `${view.job.title} | Dossier`; });
    const moved = (e) => { if (!e.detail.ids.length || e.detail.ids.includes(id)) view.reload(); };
    addEventListener("dossier:moved", moved);
    return { async close() { if ((await view.close()) === false) return false; removeEventListener("dossier:moved", moved); } };
  },
};
