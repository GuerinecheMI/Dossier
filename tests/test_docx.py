import io
import posixpath
import sys
import unittest
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import docx

W = "{%s}" % docx.W
R = "{%s}" % docx.R
RELS = "{%s/relationships}" % docx.PKG
TYPES = "{%s/content-types}" % docx.PKG

# child order required by the WordprocessingML schema (only the parts that can matter here)
PPR = ("pStyle keepNext keepLines pageBreakBefore widowControl numPr pBdr shd tabs bidi spacing ind "
       "contextualSpacing jc outlineLvl rPr sectPr").split()
RPR = "rStyle rFonts b bCs i iCs caps color spacing sz szCs u vertAlign rtl cs lang".split()
STYLE = "name aliases basedOn next link uiPriority semiHidden unhideWhenUsed qFormat pPr rPr".split()
LVL = "start numFmt lvlRestart pStyle isLgl suff lvlText lvlPicBulletId legacy lvlJc pPr rPr".split()


def entry(**values):
    return {"title": "", "side": "", "sub": "", "text": "", "url": "", "bullets": [], **values}


def sample():
    return {"title": "Mira Castellan - CV - Norvane", "name": "Mira Castellan", "headline": "Network engineer",
            "contact": [{"text": "mira@example.com", "url": "mailto:mira@example.com"}, {"text": "Dubai", "url": ""}],
            "sections": [
                {"title": "Summary", "paragraphs": ["Builds small networked devices."]},
                {"title": "Skills", "lines": [{"label": "Networking", "text": "BGP, OSPF"}]},
                {"title": "Experience", "entries": [entry(
                    title="Technician, Norvane Labs", side="2024 - 2025", sub="Sharjah", text="Ran the lab.",
                    url="https://example.com/a?b=1&c=2", bullets=["Automated backups.", ""])]}]}


def parts(doc):
    with zipfile.ZipFile(io.BytesIO(docx.render(doc))) as package:
        return {name: ET.fromstring(package.read(name)) for name in package.namelist()}


def paragraphs(doc):
    """(style, visible text) for every paragraph."""
    out = []
    for p in parts(doc)["word/document.xml"].iter(W + "p"):
        style = p.find(f"{W}pPr/{W}pStyle")
        text = "".join(e.text if e.tag == W + "t" else "\t" if e.tag == W + "tab" else "\n"
                       for r in p.iter(W + "r") for e in r if e.tag in (W + "t", W + "tab", W + "br"))
        out.append(("Normal" if style is None else style.get(W + "val"), text))
    return out


def targets(doc):
    rels = parts(doc)["word/_rels/document.xml.rels"]
    return [r.get("Target") for r in rels if r.get("TargetMode") == "External"]


def wrap(text):
    return {"name": text, "headline": text, "title": text, "contact": [{"text": text, "url": text}],
            "sections": [{"title": text, "paragraphs": [text], "lines": [{"label": text, "text": text}],
                          "entries": [entry(title=text, side=text, sub=text, text=text, url=text, bullets=[text])]}]}


class DocxTest(unittest.TestCase):
    def assert_ordered(self, tree, tag, order):
        for node in tree.iter(W + tag):
            found = [child.tag.replace(W, "") for child in node]
            self.assertEqual(found, sorted(found, key=order.index), tag)

    def assert_valid(self, doc):
        xml = parts(doc)
        for tree in xml.values():
            for tag, order in (("pPr", PPR), ("rPr", RPR), ("style", STYLE), ("lvl", LVL)):
                self.assert_ordered(tree, tag, order)
        types = xml["[Content_Types].xml"]
        overrides = {t.get("PartName").lstrip("/") for t in types.iter(TYPES + "Override")}
        self.assertTrue(overrides <= set(xml))
        self.assertEqual({n for n in xml if n.startswith("word/") and not n.endswith(".rels")},
                         {n for n in overrides if n.startswith("word/")})
        for name, base in (("_rels/.rels", ""), ("word/_rels/document.xml.rels", "word")):
            ids = [r.get("Id") for r in xml[name]]
            self.assertEqual(len(ids), len(set(ids)))
            for rel in xml[name].iter(RELS + "Relationship"):
                if rel.get("TargetMode") != "External":
                    self.assertIn(posixpath.join(base, rel.get("Target")), xml)
        body = xml["word/document.xml"]
        known = {r.get("Id") for r in xml["word/_rels/document.xml.rels"]}
        for node in body.iter(W + "hyperlink"):
            self.assertIn(node.get(R + "id"), known)
        styles = {s.get(W + "styleId") for s in xml["word/styles.xml"].iter(W + "style")}
        for tag in ("pStyle", "rStyle"):
            for node in body.iter(W + tag):
                self.assertIn(node.get(W + "val"), styles)
        for tag in ("tbl", "txbxContent"):
            self.assertIsNone(body.find(f".//{W}{tag}"))
        self.assertEqual(body[0][-1].tag, W + "sectPr")

    def test_package_and_structure(self):
        self.assert_valid(sample())
        self.assertEqual(paragraphs(sample()), [
            ("Title", "Mira Castellan"), ("Subtitle", "Network engineer"),
            ("Contact", "mira@example.com  |  Dubai"), ("Heading1", "Summary"),
            ("Normal", "Builds small networked devices."), ("Heading1", "Skills"), ("Normal", "Networking: BGP, OSPF"),
            ("Heading1", "Experience"), ("Heading2", "Technician, Norvane Labs\t2024 - 2025"),
            ("EntrySub", "Sharjah"), ("Normal", "Ran the lab."), ("ListBullet", "Automated backups.")])
        self.assertEqual(targets(sample()), ["mailto:mira@example.com", "https://example.com/a?b=1&c=2"])

    def test_styles_numbering_and_page(self):
        xml = parts(sample())
        styles = {s.find(W + "name").get(W + "val"): s for s in xml["word/styles.xml"].iter(W + "style")}
        for name in ("Title", "Subtitle", "heading 1", "heading 2", "Normal", "List Bullet"):
            self.assertIn(name, styles)
        for name, level in (("heading 1", "0"), ("heading 2", "1")):
            self.assertEqual(styles[name].find(f"{W}pPr/{W}outlineLvl").get(W + "val"), level)
            self.assertIsNotNone(styles[name].find(f"{W}pPr/{W}keepNext"))
        self.assertEqual(xml["word/numbering.xml"].find(f".//{W}numFmt").get(W + "val"), "bullet")
        body = xml["word/document.xml"]
        self.assertEqual(body.find(f".//{W}pgSz").get(W + "w"), "11906")
        self.assertEqual(xml["word/styles.xml"].find(f".//{W}lang").get(W + "val"), "en-US")

    def test_core_properties(self):
        core = {e.tag.split("}")[1]: e.text for e in parts(sample())["docProps/core.xml"]}
        self.assertEqual(core, {"title": "Mira Castellan - CV - Norvane", "creator": "Mira Castellan",
                                "language": "en"})

    def test_side_is_not_bold_and_last_line_of_entry_releases_keep(self):
        doc = {"sections": [{"entries": [entry(title="A", side="2025")]}]}
        body = parts(doc)["word/document.xml"]
        self.assertEqual(body.find(f".//{W}keepNext").get(W + "val"), "0")
        self.assertEqual(body.find(f".//{W}b").get(W + "val"), "0")

    def test_hostile_text_survives(self):
        text = '</w:t></w:r></w:p> & <b> "q" \'a\' ]]> <?xml?> &amp;'
        self.assert_valid(wrap(text))
        self.assertEqual(paragraphs(wrap(text))[0], ("Title", text))

    def test_forbidden_characters_are_removed(self):
        doc = wrap("a\x00\x07\x1f\ud800\udfff\ufffeb")
        self.assert_valid(doc)
        self.assertEqual(paragraphs(doc)[0], ("Title", "ab"))

    def test_newlines_and_unicode(self):
        doc = {"sections": [{"paragraphs": ["one\r\ntwo\u2028three 🚀 中文"]}]}
        self.assertEqual(paragraphs(doc), [("Normal", "one\ntwo\nthree 🚀 中文")])

    def test_right_to_left(self):
        doc = {"name": "ليلى", "sections": [{"lines": [{"label": "الشبكات", "text": "BGP و OSPF"}],
                                             "paragraphs": ["Speaks عربي well"]}]}
        self.assert_valid(doc)
        body = parts(doc)["word/document.xml"]
        flags = [p.find(f"{W}pPr/{W}bidi") is not None for p in body.iter(W + "p")]
        self.assertEqual(flags, [True, False, True])
        for run in body.iter(W + "r"):
            text = run.findtext(W + "t", "")
            if "BGP" in text:
                self.assertIsNone(run.find(f"{W}rPr/{W}rtl"))
            if "عربي" in text:
                self.assertIsNotNone(run.find(f"{W}rPr/{W}rtl"))

    def test_empty_fields_leave_no_paragraphs(self):
        for doc in ({}, {"name": " ", "contact": [{"text": "", "url": "https://x.test"}], "sections": [
                {"title": "Empty", "paragraphs": ["", "  \n "], "lines": [{"label": "", "text": ""}],
                 "entries": [entry(), entry(bullets=[""])]}]}):
            self.assert_valid(doc)
            self.assertEqual(paragraphs(doc), [("Normal", "")])  # Word needs one paragraph
        missing = {"name": None, "contact": None, "sections": [{"entries": [{}]}]}
        self.assert_valid(missing)

    def test_entry_without_title(self):
        doc = {"sections": [{"entries": [entry(side="2025", sub="Lab", url="https://example.com")]}]}
        self.assertEqual(paragraphs(doc), [("EntrySub", "Lab  |  2025"), ("Normal", "https://example.com")])

    def test_only_safe_links(self):
        for url in ("javascript:alert(1)", "file:///c:/x", "data:text/html,x", "www.example.com", "http://",
                    "http://exa mple.com/", "http://[abc", "http://host:99999/", "mailto:nobody", ""):
            self.assertEqual(docx.safe_url(url), "", url)
        self.assertEqual(docx.safe_url("https://bücher.example/a b?q=%zz#x#y"),
                         "https://xn--bcher-kva.example/a%20b?q=%25zz#x%23y")
        doc = {"contact": [{"text": "bad", "url": "javascript:alert(1)"}]}
        self.assertEqual(targets(doc), [])
        self.assertEqual(paragraphs(doc), [("Contact", "bad")])

    def test_deterministic(self):
        self.assertEqual(docx.render(sample()), docx.render(sample()))
        with zipfile.ZipFile(io.BytesIO(docx.render(sample()))) as package:
            self.assertEqual({i.date_time for i in package.infolist()}, {(1980, 1, 1, 0, 0, 0)})


if __name__ == "__main__":
    unittest.main()
