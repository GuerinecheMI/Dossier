/* What the CV maker reads, and what it does with it. node --test tests/cv/cv.test.mjs. Everything here is invented. */
import assert from "node:assert/strict";
import fs from "node:fs";
import test from "node:test";
import { login, opening, readGithub } from "../../extension/cv/github.js";
import { csv } from "../../extension/cv/linkedin.js";
import { apply, offer, same } from "../../extension/cv/merge.js";
import { country, heading, languages, place, skills, when } from "../../extension/cv/read.js";
import { readFile, readText } from "../../extension/cv/sources.js";
import { zip } from "./samples.mjs";

const file = (name) => readFile(name, new Uint8Array(fs.readFileSync(new URL("files/" + name, import.meta.url))));
const text = (s) => new TextEncoder().encode(s);
const EMPTY = { skills: [], experience: [], projects: [], education: [], languages: [], preferences: { titles: ["Network Engineer"] } };

test("LinkedIn's PDF: name, place, jobs under one company, split link", async () => {
  const { from, facts: f } = await file("linkedin.pdf");
  assert.equal(from, "LinkedIn");
  assert.deepEqual([f.full_name, f.city, f.country, f.phone, f.linkedin], ["Lina Benali", "Algiers", "Algeria", "+213 000 00 00 00", "https://www.linkedin.com/in/lina-benali-0000"]);
  assert.match(f.headline, /^Telecom engineering student \| .* part-time work$/);
  assert.deepEqual(f.skills, ["Network Administration", "Python", "MQTT"]);
  assert.deepEqual(f.languages, [{ name: "Arabic", level: "Native or Bilingual" }, { name: "English", level: "Professional Working" }]);
  assert.deepEqual(f.experience.map((x) => [x.title, x.place, x.dates, x.bullets.length]), [["Network Intern", "Noorlane Relay", "July 2026 to September 2026", 2], ["Student IT Assistant", "Sample Institute", "October 2025 to Present", 1], ["Lab Volunteer", "Sample Institute", "January 2025 to October 2025", 0]]);
  assert.deepEqual(f.education[1], { title: "Baccalaureate, Mathematics", place: "Example High School", dates: "2020 to 2023", notes: "" });
});
test("a CV printed by a browser", async () => {
  const { facts: f } = await file("cv.pdf");
  assert.deepEqual([f.full_name, f.github, f.linkedin, f.headline], ["Lina Benali", "https://github.com/lina-sample", "https://www.linkedin.com/in/lina-sample", "Telecom engineering student"]);
  assert.deepEqual(f.skills, ["VLAN", "OSPF", "Wireshark", "Python", "C++", "Git"]);
  assert.deepEqual(f.experience.map((x) => [x.title, x.place, x.dates, x.bullets.length]), [["Network intern", "Noorlane Relay, Algiers", "Jul 2026 to Sep 2026", 2], ["Student IT assistant", "Sample Institute computer lab", "Oct 2025 to Jun 2026", 1]]);
  assert.match(f.experience[0].bullets[0], /had ever had$/);
  assert.deepEqual(f.projects.map((x) => [x.name, x.skills]), [["Lab network monitor", ["Python", "Linux"]], ["Greenhouse sensor node", []]]);
});
test("two columns, in French", async () => {
  const { facts: f } = await file("columns.pdf");
  assert.deepEqual([f.full_name, f.city, f.country], ["Lina Benali", "Alger", "Algeria"]);
  assert.deepEqual(f.skills, ["Python", "Réseaux IP", "Linux"]);
  assert.deepEqual(f.languages.map((x) => x.name), ["Arabic", "French", "English"]);
  assert.deepEqual(f.experience.map((x) => [x.title, x.place, x.dates]), [["Stagiaire réseau", "Noorlane Relay", "Juillet 2026 to Septembre 2026"], ["Assistante informatique", "Institut Exemple", "Octobre 2025 to Present"]]);
  assert.equal(f.education[0].place, "Institut Exemple des télécommunications");
});
test("files from Word and from Dossier itself give the same facts", async () => {
  const [a, b, c, d] = await Promise.all(["own.pdf", "word.pdf", "own.docx", "word.docx"].map(file));
  for (const x of [b, c, d]) assert.deepEqual(x.facts, a.facts);
  assert.deepEqual([a.facts.experience.length, a.facts.projects.length, a.facts.skills.length, a.facts.experience[1].bullets.length], [2, 4, 14, 3]);
  assert.match(a.facts.projects[1].summary, /publishes them over MQTT$/);
});
test("LinkedIn's data export, without opening the private files", async () => {
  const data = zip({ "Profile.csv": 'First Name,Last Name,Birth Date,Headline,Summary,Geo Location,Websites\r\nLina,Benali,Jan 1,"Student, networks","Says ""hello""\nand more","Algiers, Algeria",[PORTFOLIO:https://lina.example.org]\r\n',
    "Positions.csv": "Company Name,Title,Description,Location,Started On,Finished On\nNoorlane Relay,Network intern,Did this\\,Algiers,Jul 2026,\n".replace("\\", ""), "Skills.csv": "Name\nPython\nMQTT\n", "messages.csv": "FROM,CONTENT\nsomeone,PRIVATE\n",
    "Email Addresses.csv": "Email Address,Confirmed,Primary\nold@example.com,Yes,No\nlina@example.com,Yes,Yes\n", "Education.csv": "School Name,Start Date,End Date,Notes,Degree Name\nSample Institute,2023,2028,,Engineering degree\n" });
  const { from, facts: f } = await readFile("export.zip", data);
  assert.deepEqual([from, f.full_name, f.email, f.country, f.summary, f.website], ["LinkedIn", "Lina Benali", "lina@example.com", "Algeria", 'Says "hello"\nand more', "https://lina.example.org"]);
  assert.deepEqual(f.experience[0], { title: "Network intern", place: "Noorlane Relay", dates: "Jul 2026 to Present", bullets: ["Did this"], skills: [] });
  assert.ok(!JSON.stringify(f).includes("PRIVATE") && !JSON.stringify(f).includes("Jan 1"));
  assert.deepEqual(csv("\ufeffA,B\n1,\"x,y\"\n"), [{ A: "1", B: "x,y" }]);
});
test("pasted text", () => {
  const { facts: f } = readText("Lina Benali\nlina@example.com\nAlgiers, Algeria\n\nExperience\nNetwork intern | Noorlane Relay | Jul 2026 - Sep 2026\n- Labelled 60 ports\n- Set up VLANs\n\nSkills\nPython, Linux; Git");
  assert.deepEqual([f.full_name, f.email, f.city], ["Lina Benali", "lina@example.com", "Algiers"]);
  assert.deepEqual(f.experience, [{ title: "Network intern", place: "Noorlane Relay", dates: "Jul 2026 to Sep 2026", bullets: ["Labelled 60 ports", "Set up VLANs"], skills: [] }]);
  assert.deepEqual(f.skills, ["Python", "Linux", "Git"]);
});
test("files it can't read say why", async () => {
  const pdf = (body, trailer = "<</Root 1 0 R>>") => text(`%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj 2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj 3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 600 800]${body}>>endobj\ntrailer ${trailer}\n%%EOF`);
  await assert.rejects(readFile("a.pdf", pdf("")), /picture/);
  await assert.rejects(readFile("a.pdf", pdf("", "<</Root 1 0 R/Encrypt 9 0 R>>")), /locked/);
  await assert.rejects(readFile("a.doc", Uint8Array.of(0xd0, 0xcf, 0x11, 0xe0, 1)), /old Word/);
  await assert.rejects(readFile("a.zip", zip({ "x.txt": "hi" })), /isn't a LinkedIn export/);
  await assert.rejects(readFile("a.png", text("nothing")), /Use a PDF/);
  await assert.rejects(readFile("a.txt", text("just some words that are no use to anyone")), /looks like a CV/);
  await assert.rejects(readFile("a.pdf", text("%PDF-1.4\n" + "[".repeat(5000))), Error);
});
test("small readings", () => {
  assert.deepEqual([when("Jan 2024 – current").dates, when("Depuis 2023").dates, when("03/2024 - 05/2025").dates, when("Jun - Sep 2025").dates, when("Room 2101")], ["Jan 2024 to Present", "2023 to Present", "03/2024 to 05/2025", "Jun to Sep 2025", null]);
  assert.deepEqual([heading("E D U C A T I O N"), heading("Technical Skills:"), heading("Skills I used at work every day"), heading("Compétences techniques")], ["education", "skills", "", "skills"]);
  assert.deepEqual([country("algérie"), country("USA"), country("Oran"), place("Oran")], ["Algeria", "United States", "", null]);
  assert.deepEqual(skills([{ text: "Tools: Git, CI (GitHub Actions, Jenkins), Python ●●●○" }]), ["Git", "CI (GitHub Actions, Jenkins)", "Python"]);
  assert.deepEqual(languages([{ text: "Python, C++" }]), []);
});

/* ---------- GitHub, with invented answers ---------- */
const repo = (name, more) => ({ name, fork: false, private: false, size: 10, stargazers_count: 0, pushed_at: "2026-10-01", language: "Python", topics: [], description: "", html_url: "https://github.com/lina-sample/" + name, ...more });
function answers(more = {}) {
  const asked = [], all = {
    "https://api.github.com/users/lina-sample": { login: "lina-sample", type: "User", name: "Lina Benali", bio: "Networks and\nsmall devices", location: "Algiers, Algeria", blog: "lina.example.org", email: null },
    "https://api.github.com/users/lina-sample/repos?per_page=100&sort=pushed&type=owner": [repo("node", { language: "C++", description: "Soil sensor :seedling:", topics: ["esp32", "home-automation"] }), repo("copied", { fork: true }), repo("lina-sample"), repo("monitor", { stargazers_count: 3 }), repo("empty", { size: 0 }), repo("notes")],
    "https://raw.githubusercontent.com/lina-sample/monitor/HEAD/README.md": "# Monitor\n\n[![build](x.svg)](y)\n\nChecks the [switches](z) in a school lab and says when one stops.\n\nMore.", ...more };
  globalThis.fetch = async (url) => { asked.push(url); const key = Object.keys(all).find((k) => (k.endsWith("*") ? url.startsWith(k.slice(0, -1)) : k === url)), v = all[key]; return typeof v === "number" ? new Response("{}", { status: v }) : v === undefined ? new Response("{}", { status: 404 }) : new Response(typeof v === "string" ? v : JSON.stringify(v)); };
  return asked;
}
const MERGED = { "https://api.github.com/search/issues*": { items: [{ title: "Fix a leak", repository_url: "https://api.github.com/repos/someone/tool", html_url: "https://github.com/someone/tool/pull/1" }] } };
test("a GitHub profile becomes facts", async () => {
  const asked = answers(MERGED), f = await readGithub("https://github.com/lina-sample");
  assert.deepEqual([f.full_name, f.headline, f.city, f.website, f.github], ["Lina Benali", "Networks and small devices", "Algiers", "https://lina.example.org", "https://github.com/lina-sample"]);
  assert.deepEqual(f.projects.map((p) => p.name), ["monitor", "node", "notes", "Contributions to tool"]);
  assert.equal(f.projects[0].summary, "Checks the switches in a school lab and says when one stops");
  assert.deepEqual([f.projects[1].summary, f.projects[1].skills], ["Soil sensor", ["C++", "esp32", "home automation"]]);
  assert.deepEqual([f.projects[3].summary, f.projects[3].link], ["1 merged pull request: “Fix a leak”", "https://github.com/someone/tool/pull/1"]);
  assert.deepEqual(f.skills, ["Python", "C++"]);
  assert.ok(asked.every((u) => /^https:\/\/(api\.github\.com|raw\.githubusercontent\.com)\//.test(u)) && asked.length === 5);
});
test("GitHub's refusals are said plainly", async () => {
  answers(); await assert.rejects(readGithub("nobody-here"), /nobody called nobody-here/);
  answers({ "https://api.github.com/users/lina-sample": 403 }); await assert.rejects(readGithub("lina-sample"), /Try again later/);
  answers({ "https://api.github.com/users/some-org": { login: "some-org", type: "Organization" } }); await assert.rejects(readGithub("some-org"), /organisation/);
  await assert.rejects(readGithub("two words"), /Type your GitHub name/);
  answers(); assert.equal((await readGithub("lina-sample")).projects.length, 3); // the search for merged work may fail
  assert.deepEqual([login("@lina-b"), login("github.com/lina-b/x"), login("https://github.com/settings/profile"), login("../x"), login("")], ["lina-b", "lina-b", "", "", ""]);
  assert.equal(opening("# T\n\n- a list only\n"), "");
});

/* ---------- putting it together ---------- */
test("an empty profile takes everything, and nothing is there twice", async () => {
  answers(MERGED);
  const li = await file("linkedin.pdf"), gh = { from: "GitHub", facts: await readGithub("lina-sample") }, items = offer(EMPTY, [li, gh]), out = apply(EMPTY, items);
  assert.equal(out.full_name, "Lina Benali");
  assert.match(out.headline, /^Telecom/); // LinkedIn's line, with GitHub's offered next to it
  assert.ok(items.some((i) => i.field === "headline" && i.from === "GitHub" && !i.on));
  assert.equal(items.filter((i) => i.field === "full_name").length, 1);
  assert.deepEqual([out.experience.length, out.education.length, out.projects.length], [3, 3, 3]); // "notes" has no description
  assert.deepEqual(out.preferences, EMPTY.preferences);
  assert.deepEqual(offer(out, [li]).filter((i) => i.on), []);
});
test("what the person wrote stays until they choose otherwise", () => {
  const mine = { ...EMPTY, full_name: "Lina B.", skills: ["python"], experience: [{ title: "Network intern", place: "Noorlane Relay, Algiers", dates: "Jul 2026 to Sep 2026", bullets: [], skills: [] }] };
  const items = offer(mine, [{ from: "your CV", facts: { full_name: "Lina Benali", skills: ["Python", "Git"], experience: [{ title: "Network Intern", place: "Noorlane Relay", dates: "July 2026 to September 2026", bullets: ["Labelled 60 ports"], skills: [] }] } }]);
  const out = apply(mine, items);
  assert.deepEqual([out.full_name, out.skills, out.experience], ["Lina B.", ["python", "Git"], mine.experience]);
  for (const i of items) i.on = true;
  const all = apply(mine, items);
  assert.deepEqual([all.full_name, all.experience.length, all.experience[0].place, all.experience[0].bullets], ["Lina Benali", 1, "Noorlane Relay, Algiers", ["Labelled 60 ports"]]);
  assert.deepEqual(mine.experience[0].bullets, []);
  assert.equal(same("experience", { title: "Intern", place: "A", dates: "2024" }, { title: "Intern", place: "A", dates: "2025" }), false);
});
