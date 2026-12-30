/* The small pieces that stand for a job everywhere: logo, score, row. */
import { h } from "../lib/dom.js";
import { age, company, kind, place, shortAge, title } from "../lib/format.js";

const TILES = 8;
export function logo(j, size = 44) {
  const name = (j.company || j.title || "?").trim();
  const letter = () => h("span", { class: `logo t${[...name].reduce((n, c) => (n * 31 + c.codePointAt(0)) >>> 0, 7) % TILES}`, vars: { size: size + "px" }, "aria-hidden": "true" }, ([...name].find((c) => /[\p{L}\p{N}]/u.test(c)) || "?").toUpperCase());
  if (!j.logo) return letter();
  const box = h("span", { class: "logo real", vars: { size: size + "px" }, "aria-hidden": "true" });
  box.append(h("img", { src: j.logo, alt: "", loading: "lazy", decoding: "async", onerror: () => box.replaceWith(letter()) }));
  return box;
}
export const level = (n) => (n >= 75 ? 5 : n >= 60 ? 4 : n >= 45 ? 3 : n >= 30 ? 2 : n > 0 ? 1 : 0);
export const strong = (n) => n >= 70;
export const verdict = (n) => (n >= 70 ? "Strong match" : n >= 55 ? "Good match" : n >= 40 ? "Possible match" : "Weak match");
export const bars = (n, big) => h("span", { class: "bars" + (big ? " big" : ""), "aria-hidden": "true" }, [1, 2, 3, 4, 5].map((i) => h("i", { class: i <= level(n) ? "on" : null })));
export const score = (n) => h("span", { class: "score" + (strong(n) ? " hot" : ""), title: `Match ${n} out of 100` }, h("b", {}, h("span", { class: "sr" }, "Match "), n), bars(n));
export const line = (j, country) => [j.company, place(j.location, country), kind(j.job_type)].filter(Boolean).join(", ");
export const row = (j, { country, tag = "a", ...props } = {}, ...extra) => h(tag, { class: "row", ...props }, logo(j), h("span", { class: "what" }, h("span", { class: "t cut", dir: "auto" }, title(j)), h("span", { class: "s cut", dir: "auto" }, line(j, country) || company(j))), extra, h("span", { class: "end" }, score(j.score), h("span", { class: "age" }, shortAge(j.posted || j.created_at))));
/* A job in the Jobs list: what the work is, in the post's own words, and what it pays when it says so. */
export const posting = (j, { country, ...props } = {}, ...extra) => h("div", { class: "row posting", ...props }, logo(j, 40),
  h("span", { class: "what" }, h("span", { class: "t", dir: "auto" }, title(j)), h("span", { class: "s cut", dir: "auto" }, [company(j), place(j.location, country)].join(", ")),
    j.gist && h("span", { class: "g", dir: "auto" }, j.gist),
    h("span", { class: "foot" }, j.pay && h("b", { class: "cut" }, j.pay), kind(j.job_type) && h("span", {}, kind(j.job_type)), h("span", {}, age(j.posted || j.created_at))),
    j.skills?.length > 0 && h("span", { class: "yours" }, h("span", { class: "sr" }, "You know "), j.skills.map((x) => h("mark", {}, x)))),
  extra, h("span", { class: "score" + (strong(j.score) ? " hot" : ""), title: `Match ${j.score} out of 100` }, h("b", {}, h("span", { class: "sr" }, "Match "), j.score)));
