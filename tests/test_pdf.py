import datetime
import re
import unittest
import zlib

from app import pdf


def entry(title="Network Engineer", side="2019 - 2022", bullets=("Ran the network.",), **extra):
    return dict({"title": title, "side": side, "sub": "Fabrikam", "text": "", "url": "", "bullets": list(bullets)}, **extra)


def doc(entries=None, **extra):
    return dict({"title": "Ada Example - CV - Acme", "name": "Ada Example", "headline": "Engineer",
                 "contact": [{"text": "ada@example.com", "url": "mailto:ada@example.com"}],
                 "sections": [{"title": "Experience", "entries": entries or [entry()]}]}, **extra)


def objects(data):
    """Follow the xref table: every offset must point at its object."""
    start = int(re.search(rb"startxref\n(\d+)\n%%EOF\n$", data).group(1))
    head = re.match(rb"xref\n0 (\d+)\n0000000000 65535 f \n", data[start:])
    found = {}
    for number in range(1, int(head.group(1))):
        row = data[start + head.end() + 20 * (number - 1):][:20]
        assert re.fullmatch(rb"\d{10} 00000 n \n", row), row
        offset = int(row[:10])
        assert data.startswith(b"%d 0 obj\n" % number, offset)
        found[number] = data[offset:data.index(b"\nendobj\n", offset)]
    return found


def streams(data):
    out = []
    for body in objects(data).values():
        if b"stream\n" in body:
            length = int(re.search(rb"/Length (\d+)", body).group(1))
            start = body.index(b"stream\n") + 7
            assert body[start + length:] == b"\nendstream"
            out.append(zlib.decompress(body[start:start + length]))
    return out


def lines(stream):
    """[(baseline, text, [(x, end)])] for each BT block."""
    out = []
    for block in re.findall(rb"BT\n(.*?)\nET", stream, re.S):
        text, spans, x, y, font, size, stretch, tracking = "", [], 0, 0, "R", 0, 100, 0
        for op in block.split(b"\n"):
            if m := re.match(rb"/(\w) ([\d.]+) Tf .* ([\d.]+) Tc ([\d.]+) Tz", op):
                font, size, tracking, stretch = m[1].decode(), float(m[2]), float(m[3]), float(m[4])
            elif op.startswith(b"/"):
                m = re.match(rb"/(\w) ([\d.]+) Tf", op)
                font, size = m[1].decode(), float(m[2])
            elif m := re.match(rb"1 0 0 1 ([\d.-]+) ([\d.-]+) Tm", op):
                x, y = float(m[1]), float(m[2])
            else:
                piece = re.sub(rb"\\(.)", rb"\1", op[1:-4]).decode("cp1252")
                end = x + pdf.width(piece, font, size) * stretch / 100 + tracking * len(piece)
                if piece.strip():
                    spans.append((x, end - (pdf.width(" ", font, size) if piece.endswith(" ") else 0)))
                text, x = text + piece, end
        out.append((y, text, spans))
    return out


def text_of(data):
    return [line[1] for s in streams(data) for line in lines(s)]


LONG = ("Supercalifragilisticexpialidocious" * 6) + " https://example.com/" + "segment/" * 30


class PdfTest(unittest.TestCase):
    def test_structure_and_metadata(self):
        data = pdf.render(doc())
        self.assertTrue(data.startswith(b"%PDF-1."))
        found = objects(data)
        self.assertIn(b"/Lang (en)", found[1])
        info = next(b for b in found.values() if b"/Author" in b)
        self.assertIn(("\ufeffAda Example".encode("utf-16-be")).hex().upper().encode(), info)
        self.assertNotIn(b"CreationDate", data)
        self.assertNotIn(b"JavaScript", data)

    def test_deterministic_unless_dated(self):
        self.assertEqual(pdf.render(doc()), pdf.render(doc()))
        self.assertIn(b"(D:20260102030405)", pdf.render(doc(), datetime.datetime(2026, 1, 2, 3, 4, 5)))

    def test_reading_order_with_real_spaces(self):
        got = text_of(pdf.render(doc()))
        self.assertEqual(got, ["Ada Example", "Engineer", "ada@example.com", "EXPERIENCE",
                               "Network Engineer 2019 - 2022", "Fabrikam", "\u2022 Ran the network."])

    def test_wrapped_lines_keep_their_space(self):
        words = " ".join(f"word{i}" for i in range(80))
        got = text_of(pdf.render(doc([entry(bullets=[words])])))
        self.assertIn(words, "".join(got))

    def test_nothing_leaves_the_margins(self):
        big = doc([entry(LONG, LONG, [LONG], sub=LONG, text=LONG), entry("A fairly long job title " * 3, "September 2014 - February 2016")],
                  name=LONG, headline=LONG, contact=[{"text": LONG, "url": "https://example.com"}])
        big["sections"].append({"title": LONG, "paragraphs": [LONG], "lines": [{"label": LONG, "text": LONG}]})
        for stream in streams(pdf.render(big)):
            for y, text, spans in lines(stream):
                for x0, x1 in spans:
                    self.assertGreaterEqual(x0, pdf.LEFT - 0.1, text)
                    self.assertLessEqual(x1, pdf.PAGE_W - pdf.LEFT + 0.6, text)
                self.assertTrue(20 < y < pdf.PAGE_H - 30, text)

    def test_links_only_safe_schemes(self):
        contact = [{"text": t, "url": u} for t, u in [
            ("site", "https://example.com/a b(1)"), ("mail", "mailto:ada@example.com"), ("bad", "javascript:alert(1)"),
            ("file", "file:///c:/x"), ("plain", "")]]
        data = pdf.render(doc([entry(url="http://example.com/p")], contact=contact))
        uris = re.findall(rb"/URI \((.*?)\) >>", data)
        self.assertEqual(len(uris), 3)
        self.assertIn(rb"https://example.com/a%20b\(1\)", uris)
        self.assertNotIn(b"javascript", data)

    def test_accents_and_punctuation(self):
        got = " ".join(text_of(pdf.render(doc(headline="Jos\u00e9 \u201cq\u201d \u2013 \u20ac5 \ufb01x\u2011x \u2192 \U0001F680 end",
                                              name="Zoe\u0301 (A\\B)"))))
        self.assertIn("Jos\u00e9 \u201cq\u201d \u2013 \u20ac5 fix-x -> end", got)
        self.assertIn("Zo\u00e9 (A\\B)", got)

    def test_unsupported_is_named_not_replaced(self):
        for word in ("\u0645\u0631\u062d\u0628\u0627", "\u041f\u0440\u0438\u0432\u0435\u0442", "\u6f22\u5b57",
                     "\u0141ukasz", "\u0110or\u0111e", "\u0130brahim", "\u2076", "\u2153", "\u2260", "\u33a1"):  # names and numbers never change quietly
            with self.assertRaises(pdf.Unsupported) as caught:
                pdf.render(doc([entry(bullets=[word])]))
            self.assertIn(word[0], caught.exception.chars)
            self.assertIn(word[0], str(caught.exception))
            self.assertRaises(ValueError, pdf.page_count, doc(name=word))

    def test_pages_footer_and_kept_entries(self):
        many = doc([entry(f"Job {i}", bullets=["Did a thing."] * 4) for i in range(20)])
        total = pdf.page_count(many)
        self.assertGreater(total, 1)
        pages = [[line[1] for line in lines(s)] for s in streams(pdf.render(many))]
        self.assertEqual(len(pages), total)
        self.assertEqual(pages[1][-1], f"Ada Example, page 2 of {total}")
        for page in pages:
            for i, text in enumerate(page):
                if text.startswith("Job "):
                    self.assertTrue(page[i + 2].startswith("\u2022"), page[i:])

    def test_heading_stays_with_first_entry(self):
        for n in range(1, 40):
            d = doc([entry(bullets=["x"] * n)])
            d["sections"].append({"title": "Later", "entries": [entry("Kept")]})
            for s in streams(pdf.render(d)):
                got = [line[1] for line in lines(s)]
                if "LATER" in got:
                    self.assertIn("\u2022 Ran the network.", got[got.index("LATER"):])

    def test_shrinks_to_fit_one_page(self):
        for n in range(30, 80):
            d = doc([entry(bullets=["x"] * n)])
            if len(pdf.paginate(pdf.layout(pdf._prepare(d), 10, 1.0))) == 2 and pdf.page_count(d) == 1:
                return
        self.fail("no document was tightened onto one page")

    def test_sparse_documents_do_not_crash(self):
        for d in ({}, {"sections": [{}]}, {"name": None, "contact": [{}], "sections": [{"entries": [{}], "lines": [{}]}]},
                  {"sections": [{"title": "Skills", "lines": [{"text": "BGP"}]}]}):
            self.assertEqual(pdf.page_count(d), 1)
            objects(pdf.render(d))


if __name__ == "__main__":
    unittest.main()
