"""The resume as a one-column A4 PDF: selectable text in Helvetica, standard library only."""
import hashlib
import re
import unicodedata
import zlib
from urllib.parse import quote, urlsplit


class Unsupported(ValueError):
    """The resume has text the standard PDF fonts cannot show. `chars` lists it; offer DOCX instead."""

    def __init__(self, chars):
        self.chars = chars
        names = ", ".join(f"{c} (U+{ord(c):04X})" for c in chars[:12]) + (" ..." if len(chars) > 12 else "")
        super().__init__(f"These characters cannot be written to the PDF: {names}. Use the DOCX download instead.")


# ---------- fonts (Adobe AFM widths, cp1252 codes 32-255; Oblique shares Helvetica's) ----------

def _widths(text):
    return [int(n) for n in text.split()]


REGULAR = _widths("""
278 278 355 556 556 889 667 191 333 333 389 584 278 333 278 278 556 556 556 556 556 556 556 556 556 556 278 278 584 584 584 556
1015 667 667 722 722 667 611 778 722 278 500 667 556 833 722 778 667 778 722 667 611 722 667 944 667 667 611 278 278 278 469 556
333 556 556 500 556 556 278 556 556 222 222 500 222 833 556 556 556 556 333 500 278 556 500 722 500 500 500 334 260 334 584 0
556 0 222 556 333 1000 556 556 333 1000 667 333 1000 0 611 0 0 222 222 333 333 350 556 1000 333 1000 500 333 944 0 500 667
278 333 556 556 556 556 260 556 333 737 370 556 584 333 737 333 400 584 333 333 333 556 537 278 333 333 365 556 834 834 834 611
667 667 667 667 667 667 1000 722 667 667 667 667 278 278 278 278 722 722 778 778 778 778 778 584 778 722 722 722 722 667 667 611
556 556 556 556 556 556 889 500 556 556 556 556 278 278 278 278 556 556 556 556 556 556 556 584 611 556 556 556 556 500 556 500""")
BOLD = _widths("""
278 333 474 556 556 889 722 238 333 333 389 584 278 333 278 278 556 556 556 556 556 556 556 556 556 556 333 333 584 584 584 611
975 722 722 722 722 667 611 778 722 278 556 722 611 833 722 778 667 778 722 667 611 722 667 944 667 667 611 333 278 333 584 556
333 556 611 556 611 556 333 611 611 278 278 556 278 889 611 611 611 611 389 556 333 611 556 778 556 556 500 389 280 389 584 0
556 0 278 556 500 1000 556 556 333 1000 667 333 1000 0 611 0 0 278 278 500 500 350 556 1000 333 1000 556 333 944 0 500 667
278 333 556 556 556 556 280 556 333 737 370 556 584 333 737 333 400 584 333 333 333 611 556 278 333 333 365 556 834 834 834 611
722 722 722 722 722 722 1000 722 667 667 667 667 278 278 278 278 722 722 778 778 778 778 778 584 778 722 722 722 722 667 667 611
556 556 556 556 556 556 889 556 556 556 556 556 278 278 278 278 611 611 611 611 611 611 611 584 611 611 611 611 611 556 611 556""")
FONTS = {"R": ("Helvetica", REGULAR), "B": ("Helvetica-Bold", BOLD), "I": ("Helvetica-Oblique", REGULAR)}


def width(text, font, size):
    table = FONTS[font][1]
    return sum(table[b - 32] for b in text.encode("cp1252")) * size / 1000


# ---------- text ----------

SWAP = {"\u2010": "-", "\u2011": "-", "\u2012": "\u2013", "\u2015": "\u2014", "\u2212": "-", "\u2043": "-", "\u2044": "/",
        "\u2192": "->", "\u2190": "<-", "\u2194": "<->", "\u21d2": "=>", "\u2264": "<=", "\u2265": ">=", "\u2248": "~",
        "\u2032": "'", "\u2033": '"', "\u201b": "\u2018", "\u201f": "\u201c",
        "\u25cf": "\u2022", "\u25aa": "\u2022", "\u25e6": "\u2022", "\u2023": "\u2022", "\u2219": "\u00b7", "\u22c5": "\u00b7"}


def _fits(text):
    try:
        text.encode("cp1252")
        return True
    except UnicodeEncodeError:
        return False


def _char(c, bad):
    if c.isspace():
        return "\n" if c in "\n\u2028\u2029" else " "
    if unicodedata.category(c) == "Cc" or c == "\u00ad":
        return ""
    if _fits(c):
        return c
    if c in SWAP:
        return SWAP[c]
    kind, _, flat = unicodedata.decomposition(c).rpartition(">")
    flat = "".join(chr(int(x, 16)) for x in flat.split())
    if kind in ("<compat", "<wide", "<narrow", "<noBreak") and _fits(flat):  # same meaning: a ligature, a full-width letter
        return flat
    if unicodedata.category(c) in ("Cf", "Co") or "\ufe00" <= c <= "\ufe0f" or c >= "\U0001F000" and c < "\U00020000" or "\u2600" <= c <= "\u27bf":
        return ""  # emoji and invisible marks, not words
    if c not in bad:
        bad.append(c)
    return ""


def clean(value, bad):
    """Printable cp1252 text. Newlines survive as line breaks; characters that would be lost go into `bad`."""
    text = unicodedata.normalize("NFC", str(value or "").replace("\r\n", "\n"))
    text = "".join(_char(c, bad) for c in text)
    return "\n".join(line for line in (" ".join(part.split()) for part in text.split("\n")) if line)


def _line(value, bad):
    return clean(value, bad).replace("\n", " ")


def _prepare(doc):
    bad = []
    out = {key: _line(doc.get(key), bad) for key in ("name", "headline")}
    out["contact"] = [(t, c.get("url")) for c in doc.get("contact") or [] if (t := _line(c.get("text") or c.get("url"), bad))]
    out["sections"] = []
    for section in doc.get("sections") or []:
        paragraphs = [t for p in section.get("paragraphs") or [] if (t := clean(p, bad))]
        lines = [pair for x in section.get("lines") or []
                 if any(pair := (_line(x.get("label"), bad).rstrip(": "), clean(x.get("text"), bad)))]
        entries = []
        for e in section.get("entries") or []:
            entry = {k: _line(e.get(k), bad) for k in ("title", "side", "sub")}
            entry["text"] = clean(e.get("text"), bad)
            entry["bullets"] = [t for b in e.get("bullets") or [] if (t := clean(b, bad))]
            if any(entry.values()):
                entry["url"] = e.get("url")
                entries.append(entry)
        if paragraphs or lines or entries:
            out["sections"].append((_line(section.get("title"), bad), paragraphs, lines, entries))
    if bad:
        raise Unsupported(bad)
    return out


def safe_url(url):
    url = str(url or "").strip()
    if not url or any(ord(c) < 32 for c in url):
        return ""
    try:
        if urlsplit(url).scheme.lower() not in ("http", "https", "mailto"):
            return ""
        return quote(url, safe="!#$%&'*+,-./:;=?@[]_~()")
    except ValueError:
        return ""


# ---------- wrapping ----------

def _pieces(word, font, size, room):
    """Cut a word wider than the line, after / . - _ ? & = where possible."""
    out = []
    while width(word, font, size) > room and len(word) > 1:
        end = 1
        while end < len(word) and width(word[:end + 1], font, size) <= room:
            end += 1
        cut = max(word.rfind(mark, 0, end) for mark in "/.-_?&=@") + 1
        cut = cut if cut > end // 2 else end
        out.append(word[:cut])
        word = word[cut:]
    return out + [word]


def wrap(runs, size, room, rest=None):
    """runs [(font, text)] to lines of [(font, text)]. `rest` is the width after the first line.
    A line broken at a space keeps that space, so copied text does not glue words together."""
    lines, line, used = [], [], 0
    for font, text in runs:
        for number, part in enumerate(text.split("\n")):
            if number and line:
                lines.append(line)
                line, used = [], 0
            for word in part.split():
                space = width(" ", line[-1][0], size) if line else 0
                if line and used + space + width(word, font, size) > room:
                    line[-1] = (line[-1][0], line[-1][1] + " ")
                    lines.append(line)
                    line, used, space = [], 0, 0
                if lines and rest:
                    room = rest
                bits = _pieces(word, font, size, room)
                for bit in bits[:-1]:
                    lines.append(line + [(font, bit)])
                    line, used, space = [], 0, 0
                    room = rest or room
                if line:
                    line[-1] = (line[-1][0], line[-1][1] + " ")
                line.append((font, bits[-1]))
                used += space + width(bits[-1], font, size)
    return lines + [line] if line else lines


# ---------- layout ----------

PAGE_W, PAGE_H = 595.28, 841.89
LEFT, TOP, BOTTOM = 54, 46, 46
WIDE = PAGE_W - 2 * LEFT
INK, MUTED, ACCENT, RULE = "0.11 0.12 0.14", "0.34 0.36 0.40", "0.11 0.23 0.42", "0.72 0.76 0.83"
FITS = [(10, 1.0), (10, 0.85), (9.75, 0.78), (9.5, 0.7)]  # body size, spacing factor; the first is the normal one


class Row:
    """One visual line. spans: (x, font, size, colour, text, tracking, stretch %); links: (x0, x1, url)."""

    def __init__(self, size, lead, gap=0, keep=False):
        self.size, self.height, self.gap, self.keep = size, size * lead, gap, keep
        self.spans, self.links, self.rule = [], [], None

    def put(self, x, runs, colour, size=None, tracking=0):
        size = size or self.size
        for font, text in runs:
            self.spans.append((x, font, size, colour, text, tracking, 100))
            x += width(text, font, size) + tracking * len(text)
        return x


def _block(rows, runs, size, colour, gap=0, lead=1.36, x=LEFT, room=WIDE, keep=False):
    """Wrapped text as rows, never leaving one line alone at either end of a page."""
    lines = wrap(runs, size, room)
    for i, line in enumerate(lines):
        row = Row(size, lead, gap if i == 0 else 0, keep=keep or (len(lines) > 1 and i in (0, len(lines) - 2)))
        row.put(x, line, colour)
        rows.append(row)


def _header(rows, doc, size, space):
    if doc["name"]:
        _block(rows, [("B", doc["name"])], size * 2.35, INK, lead=1.12)
    if doc["headline"]:
        _block(rows, [("R", doc["headline"])], size * 1.18, ACCENT, gap=3 * space, lead=1.3)
    small = size * 0.92
    items = [(part, safe_url(url)) for text, url in doc["contact"]
             for part in ("".join(t for _, t in line).rstrip() for line in wrap([("R", text)], small, WIDE))]
    widths = [width(text, "R", small) for text, _ in items]
    sep = "  \u00b7  "
    between = width(sep, "R", small)
    room = WIDE  # narrowed while the line count stays the same, so no line holds a lone leftover
    while room > WIDE * 0.5 and len(_pack(widths, between, room - 8)) == len(_pack(widths, between, WIDE)):
        room -= 8
    for number, line in enumerate(_pack(widths, between, room)):
        row, x = Row(small, 1.45, 0 if number else 5 * space), LEFT
        for i in line:
            text, url = items[i]
            if i != line[0]:
                x = row.put(x, [("R", sep)], RULE)
            if url:
                row.links.append((x, x + widths[i], url))
            x = row.put(x, [("R", text)], MUTED)
        if line[-1] < len(items) - 1:
            row.put(x, [("R", " ")], MUTED)
        rows.append(row)


def _pack(widths, between, room):
    """Indexes of the items on each line."""
    lines, used = [], 0
    for i, w in enumerate(widths):
        if lines and used + between + w <= room:
            lines[-1].append(i)
            used += between + w
        else:
            lines.append([i])
            used = w
    return lines


def _heading(rows, title, size, space):
    if not title:
        if rows:
            rows.append(Row(0, 1, gap=10 * space, keep=True))
        return
    upper = title.upper() if _fits(title.upper()) else title
    head = size * 0.98
    lines = wrap([("B", upper)], head, WIDE * 0.85)
    for i, line in enumerate(lines):
        row = Row(head, 1.25, 15 * space if i == 0 else 0, keep=True)
        row.put(LEFT, line, ACCENT, tracking=0.6)
        rows.append(row)
    rows[-1].height += 4.5 + 2 * space
    rows[-1].rule = head * 1.25 + 1.5


def _linked(row, url, start, end):
    if url:
        row.links.append((start, end, url))


def _entry(rows, entry, size, space, gap):
    big, small = size * 1.06, size * 0.94
    url = safe_url(entry["url"])
    colour = ACCENT if url else INK
    title, side = entry["title"], entry["side"]
    head = []
    side_w = width(side, "R", small)
    if title and side and width(title, "B", big) + 16 + side_w <= WIDE:
        row = Row(big, 1.32, gap)
        end = row.put(LEFT, [("B", title)], colour)
        _linked(row, url, LEFT, end)
        # One space stretched up to the side text, so extractors read title and dates as one line.
        start = LEFT + WIDE - side_w
        row.spans.append((end, "R", small, MUTED, " ", 0, 100 * (start - end) / width(" ", "R", small)))
        row.put(start, [("R", side)], MUTED, small)
        head.append(row)
    else:
        for i, line in enumerate(wrap([("B", title)], big, WIDE)):
            row = Row(big, 1.32, gap if i == 0 else 0)
            _linked(row, url, LEFT, row.put(LEFT, line, colour))
            head.append(row)
        if side:
            _block(head, [("R", side)], small, MUTED, gap=0 if head else gap, lead=1.34)
    if entry["sub"]:
        _block(head, [("I", entry["sub"])], size, MUTED, gap=0 if head else gap, lead=1.34)
    body = []
    if entry["text"]:
        _block(body, [("R", entry["text"])], size, INK, gap=2 * space)
    for i, bullet in enumerate(entry["bullets"]):
        first = len(body)
        _block(body, [("R", bullet)], size, INK, gap=(2.6 if i or body else 3) * space, x=LEFT + 12, room=WIDE - 12)
        mark = body[first]
        mark.spans.insert(0, (LEFT + 2, "R", size, ACCENT, "\u2022 ", 0, 100))
    if head and not body:
        head[-1].keep = False
    for row in head if body else head[:-1]:
        row.keep = True
    if not head and body:
        body[0].gap = gap
    rows.extend(head + body)


def layout(doc, size, space):
    rows = []
    _header(rows, doc, size, space)
    for title, paragraphs, lines, entries in doc["sections"]:
        _heading(rows, title, size, space)
        for i, text in enumerate(paragraphs):
            _block(rows, [("R", text)], size, INK, gap=4 * space if i else 0)
        for i, (label, text) in enumerate(lines):
            runs = [("B", label + ":" if text else label), ("R", text)] if label else [("R", text)]
            _block(rows, runs, size, INK, gap=(2.5 if i else 4 * bool(paragraphs)) * space)
        for i, entry in enumerate(entries):
            _entry(rows, entry, size, space, gap=9 * space if i else 6 * space * bool(paragraphs or lines))
    return rows


def paginate(rows):
    """[[(top, row)]]: rows chained by `keep` move to the next page together."""
    pages, y, i = [[]], TOP, 0
    limit = PAGE_H - BOTTOM
    while i < len(rows):
        end = i
        while end < len(rows) - 1 and rows[end].keep:
            end += 1
        group = rows[i:end + 1]
        need = sum(r.gap + r.height for r in group)
        if pages[-1] and y + need > limit and need - group[0].gap <= limit - TOP:
            pages.append([])
            y = TOP
        for row in group:
            gap = row.gap if pages[-1] else 0
            if pages[-1] and y + gap + row.height > limit:  # a chain longer than a page
                pages.append([])
                y, gap = TOP, 0
            pages[-1].append((y + gap, row))
            y += gap + row.height
        i = end + 1
    return pages


def _fit(doc):
    for size, space in FITS:
        pages = paginate(layout(doc, size, space))
        if len(pages) == 1:
            return pages
    return paginate(layout(doc, *FITS[0]))


def page_count(doc):
    return len(_fit(_prepare(doc)))


# ---------- writing ----------

def _literal(data):
    return b"(" + data.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)") + b")"


def _show(spans, baseline):
    """One BT block per visual line; spans that touch share a position so the text flows."""
    out, x_next, state = [b"BT"], None, None
    for x, font, size, colour, text, tracking, stretch in spans:
        if state != (font, size, colour, tracking, stretch):
            out.append(f"/{font} {size:.2f} Tf {colour} rg {tracking:.2f} Tc {stretch:.2f} Tz".encode())
            state = (font, size, colour, tracking, stretch)
        if x_next is None or abs(x - x_next) > 0.01:
            out.append(f"1 0 0 1 {x:.2f} {baseline:.2f} Tm".encode())
        out.append(_literal(text.encode("cp1252")) + b" Tj")
        x_next = x + width(text, font, size) * stretch / 100 + tracking * len(text)
    return out + [b"ET"]


def _page(page, footer):
    out, links = [], []
    for top, row in page:
        baseline = PAGE_H - top - row.size * 0.92
        if row.spans:
            out += _show(row.spans, baseline)
        if row.rule:
            y = PAGE_H - top - row.rule
            out.append(f"{RULE} RG 0.6 w {LEFT} {y:.2f} m {LEFT + WIDE:.2f} {y:.2f} l S".encode())
        links += [((x0, baseline - row.size * 0.22, x1, baseline + row.size * 0.8), url) for x0, x1, url in row.links]
    if footer:
        x = LEFT + WIDE - width(footer, "R", 8)
        out += _show([(x, "R", 8, MUTED, footer, 0, 100)], 26)
    return b"\n".join(out), links


def _string(text):
    return "<" + ("\ufeff" + str(text or "")).encode("utf-16-be", "replace").hex().upper() + ">"


def _stream(data):
    data = zlib.compress(data, 9)
    return b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(data) + data + b"\nendstream"


def render(doc, created=None):
    """PDF bytes for a resume document. `created` (a datetime) adds a creation date; without it output is repeatable."""
    content = _prepare(doc)
    pages = _fit(content)
    objects = [b"", b""]  # catalog and page tree, filled in last

    def add(body):
        objects.append(body if isinstance(body, bytes) else body.encode("latin-1"))
        return len(objects)

    fonts = " ".join(f"/{key} {add(f'<< /Type /Font /Subtype /Type1 /BaseFont /{name} /Encoding /WinAnsiEncoding >>')} 0 R"
                     for key, (name, _) in FONTS.items())
    kids = []
    for number, page in enumerate(pages, 1):
        footer = ""
        if number > 1:
            tail = f"page {number} of {len(pages)}"
            name = wrap([("R", content["name"])], 8, WIDE - 90)
            footer = f"{''.join(t for _, t in name[0]).strip()}, {tail}" if name else tail.capitalize()
        data, links = _page(page, footer)
        stream = add(_stream(data))
        annots = [add(b"<< /Type /Annot /Subtype /Link /Rect [%s] /Border [0 0 0] /F 4 /A << /S /URI /URI %s >> >>"
                      % (" ".join(f"{v:.2f}" for v in rect).encode(), _literal(url.encode("ascii"))))
                  for rect, url in links]
        refs = " ".join(f"{n} 0 R" for n in annots)
        kids.append(add(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {PAGE_W} {PAGE_H}] /Resources << /Font << {fonts} >> >> "
                        f"/Contents {stream} 0 R" + (f" /Annots [{refs}]" if refs else "") + " >>"))
    date = f" /CreationDate (D:{created:%Y%m%d%H%M%S})" if created else ""
    info = add(f"<< /Title {_string(doc.get('title'))} /Author {_string(doc.get('name'))}{date} >>")
    objects[0] = b"<< /Type /Catalog /Pages 2 0 R /Lang (en) /ViewerPreferences << /DisplayDocTitle true >> >>"
    objects[1] = f"<< /Type /Pages /Count {len(kids)} /Kids [{' '.join(f'{n} 0 R' for n in kids)}] >>".encode()

    out, offsets = bytearray(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n"), []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    ident = hashlib.md5(out).hexdigest()
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += (f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R /Info {info} 0 R /ID [<{ident}> <{ident}>] >>\n"
            f"startxref\n{xref}\n%%EOF\n").encode()
    return bytes(out)
