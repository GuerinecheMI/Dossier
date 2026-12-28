/* Invented CVs as HTML, printed to PDF by a real browser, plus PDFs written by hand. Nobody here is real. */
import zlib from "node:zlib";

/* The layout of LinkedIn's "Save to PDF": sizes and order as described by public parsers of that file. */
export const linkedinHtml = `<!DOCTYPE html><meta charset=utf-8><style>@page{size:Letter;margin:0}body{margin:0;font:10.5pt/1.35 Arial;position:relative;width:612pt}
.side{position:absolute;left:16pt;top:28pt;width:150pt}.main{position:absolute;left:224pt;top:28pt;width:350pt}h1{font:26pt Arial;margin:0}.sh{font-size:13pt;margin:14pt 0 5pt}.mh{font-size:15.75pt;margin:16pt 0 6pt}.co{font-size:12pt;margin-top:8pt}.ti{font-size:11.5pt}.hl{font-size:12pt}.foot{position:absolute;top:760pt;left:360pt;font-size:9pt}</style>
<div class=side><div class=sh>Contact</div><div>+213 000 00 00 00 (Mobile)</div><div>lina@example.com</div><div>www.linkedin.com/in/lina-<br>benali-0000 (LinkedIn)</div><div>lina.example.org (Personal)</div>
<div class=sh>Top Skills</div><div>Network Administration</div><div>Python (Programming Language)</div><div>MQTT</div><div class=sh>Languages</div><div>Arabic (Native or Bilingual)</div><div>English (Professional Working)</div><div class=sh>Certifications</div><div>Sample Networking Certificate</div></div>
<div class=main><h1>Lina Benali</h1><div class=hl>Telecom engineering student | Networks and embedded systems | Open to part-time work</div><div>Algiers, Algiers Province, Algeria</div>
<div class=mh>Summary</div><div>I set up small networks and write Python tools to watch them. I like work where networks meet small devices.</div>
<div class=mh>Experience</div><div class=co>Noorlane Relay</div><div class=ti>Network Intern</div><div>July 2026 - September 2026 (3 months)</div><div>Algiers, Algeria</div><div>- Labelled and documented 60 network ports in two offices, then drew the first map of them that anyone had</div><div>- Set up VLANs for guests and phones</div>
<div class=co>Sample Institute</div><div>1 year 9 months</div><div class=ti>Student IT Assistant</div><div>October 2025 - Present (1 year)</div><div>Helped students with accounts and printers.</div><div class=ti>Lab Volunteer</div><div>January 2025 - October 2025 (9 months)</div>
<div class=mh>Education</div><div class=co>Sample Institute of Telecommunications</div><div>Engineer's degree, Telecommunications Engineering&nbsp;&nbsp;·&nbsp;(2023 - 2028)</div><div class=co>Example High School</div><div>Baccalaureate, Mathematics&nbsp;&nbsp;·&nbsp;(2020 - 2023)</div></div><div class=foot>Page 1 of 1</div>`;

export const cvHtml = `<!DOCTYPE html><meta charset=utf-8><style>@page{size:A4;margin:18mm}body{font:11pt/1.4 Calibri,Arial}h1{margin:0}h2{font-size:13pt;border-bottom:1px solid;margin:12pt 0 4pt}.r{display:flex;justify-content:space-between;font-weight:bold}p{margin:2pt 0}ul{margin:2pt 0}</style>
<h1>LINA BENALI</h1><p>Telecom engineering student</p><p>lina@example.com | +213 000 00 00 00 | Algiers, Algeria | <a href="https://github.com/lina-sample">GitHub</a> | linkedin.com/in/lina-sample</p>
<h2>PROFILE</h2><p>Telecom engineering student who sets up small networks, writes Python tools to watch them and builds devices that report over MQTT. Used to explaining technical things.</p>
<h2>WORK EXPERIENCE</h2><div class=r><span>Network intern</span><span>Jul 2026 – Sep 2026</span></div><p>Noorlane Relay, Algiers</p><ul><li>Labelled and documented 60 network ports in two offices, then drew the first complete map of them that the company had ever had</li><li>Set up VLANs for guests and phones</li></ul>
<div class=r><span>Student IT assistant</span><span>Oct 2025 – Jun 2026</span></div><p>Sample Institute computer lab</p><ul><li>Helped students with accounts and printers</li></ul>
<h2>PROJECTS</h2><p><b>Lab network monitor</b></p><ul><li>A Python service that checks 24 switches</li><li>Technologies: Python, Linux</li></ul><p><b>Greenhouse sensor node</b></p><ul><li>An ESP32 board that measures soil moisture</li></ul>
<h2>EDUCATION</h2><div class=r><span>Engineering degree in telecommunications</span><span>2023 – 2028</span></div><p>Sample Institute of Telecommunications</p>
<h2>SKILLS</h2><p>Networking: VLAN, OSPF, Wireshark</p><p>Programming: Python, C++, Git</p><h2>LANGUAGES</h2><p>Arabic (native), French (fluent), English: good working level</p>`;

export const sideHtml = `<!DOCTYPE html><meta charset=utf-8><style>@page{size:A4;margin:0}body{margin:0;font:10pt/1.45 Arial}.s{position:absolute;left:10mm;top:12mm;width:52mm}.m{position:absolute;left:74mm;top:12mm;width:125mm}h2{font-size:12pt;margin:10pt 0 3pt}p{margin:1pt 0}</style>
<div class=s><h2>COORDONNÉES</h2><p>lina@example.com</p><p>+213 000 00 00 00</p><p>Alger, Algérie</p><h2>COMPÉTENCES</h2><p>Python</p><p>Réseaux IP</p><p>Linux</p><h2>LANGUES</h2><p>Arabe : langue maternelle</p><p>Français : courant</p><p>Anglais : bon niveau</p></div>
<div class=m><p style="font-size:24pt">Lina Benali</p><p>Étudiante en télécommunications</p><h2>PROFIL</h2><p>Étudiante qui installe de petits réseaux et écrit des outils en Python pour les surveiller au quotidien.</p>
<h2>EXPÉRIENCE PROFESSIONNELLE</h2><p><b>Stagiaire réseau - Noorlane Relay</b></p><p>Juillet 2026 - Septembre 2026</p><p>• Étiquetage de 60 ports réseau</p><p>• Mise en place de VLAN</p><p><b>Assistante informatique - Institut Exemple</b></p><p>Octobre 2025 - Présent</p><p>• Aide aux étudiants</p>
<h2>FORMATION</h2><p><b>Diplôme d'ingénieur en télécommunications</b></p><p>Institut Exemple des télécommunications</p><p>2023 - 2028</p></div>`;

/* A zip with the files given as {name: text}. */
export function zip(files) {
  const parts = [], list = [];
  let at = 0;
  for (const [name, text] of Object.entries(files)) {
    const n = Buffer.from(name), raw = Buffer.from(text), data = zlib.deflateRawSync(raw), local = Buffer.alloc(30), entry = Buffer.alloc(46);
    local.writeUInt32LE(0x04034b50, 0); local.writeUInt16LE(8, 8); local.writeUInt32LE(data.length, 18); local.writeUInt32LE(raw.length, 22); local.writeUInt16LE(n.length, 26);
    entry.writeUInt32LE(0x02014b50, 0); entry.writeUInt16LE(8, 10); entry.writeUInt32LE(data.length, 20); entry.writeUInt32LE(raw.length, 24); entry.writeUInt16LE(n.length, 28); entry.writeUInt32LE(at, 42);
    parts.push(local, n, data); list.push(entry, n); at += 30 + n.length + data.length;
  }
  const dir = Buffer.concat(list), end = Buffer.alloc(22);
  end.writeUInt32LE(0x06054b50, 0); end.writeUInt16LE(Object.keys(files).length, 8); end.writeUInt16LE(Object.keys(files).length, 10); end.writeUInt32LE(dir.length, 12); end.writeUInt32LE(at, 16);
  return new Uint8Array(Buffer.concat([...parts, dir, end]));
}
