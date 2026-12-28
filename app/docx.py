"""Resume document to an editable Word file (.docx). Standard library only."""
import io
import re
import unicodedata
import zipfile
from urllib.parse import quote, urlsplit
from xml.sax.saxutils import escape, quoteattr

PAGE_W, PAGE_H, SIDE, TOP = 11906, 16838, 1134, 1020  # A4 in twentieths of a point
WIDTH = PAGE_W - 2 * SIDE
INK, ACCENT, MUTED = "222222", "1F3A5F", "595959"

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG = "http://schemas.openxmlformats.org/package/2006"
CT = "application/vnd.openxmlformats-officedocument.wordprocessingml."
HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'

# ---------- text ----------

ILLEGAL = re.compile("[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")


def clean(value):
    """Multi-line text without anything XML 1.0 forbids. "" when only space is left."""
    text = re.sub("\r\n?|[\x0b\x0c\x85\u2028\u2029]", "\n", str(value or ""))
    lines = [line.strip() for line in ILLEGAL.sub("", text).split("\n")]
    return "\n".join(lines).strip()


def one_line(value):
    return " ".join(clean(value).split())


def direction(char):
    kind = unicodedata.bidirectional(char)
    return "rtl" if kind in ("R", "AL") else "ltr" if kind == "L" else ""


def is_rtl(text):
    kinds = [direction(c) for c in text]
    return kinds.count("rtl") > kinds.count("ltr")


def segments(text, rtl):
    """Split into (piece, is_rtl). Neutrals between two equal directions join them, others follow the paragraph."""
    kinds = [direction(c) or ("ltr" if c.isdigit() and not rtl else "") for c in text]
    base = "rtl" if rtl else "ltr"
    i = 0
    while i < len(kinds):
        if kinds[i]:
            i += 1
            continue
        j = i
        while j < len(kinds) and not kinds[j]:
            j += 1
        before = kinds[i - 1] if i else base
        after = kinds[j] if j < len(kinds) else base
        kinds[i:j] = [before if before == after else base] * (j - i)
        i = j
    out = []
    for char, kind in zip(text, kinds):
        if out and out[-1][1] == (kind == "rtl"):
            out[-1][0] += char
        else:
            out.append([char, kind == "rtl"])
    return out


# ---------- runs and paragraphs ----------

BOLD = "<w:b/><w:bCs/>"

def run(text, rtl=False, style="", bold=None):
    """Runs for one piece of text; newlines become line breaks and "\t" a tab."""
    out = []
    for piece, right in segments(text, rtl):
        props = f'<w:rStyle w:val="{style}"/>' if style else ""
        props += "" if bold is None else BOLD if bold else '<w:b w:val="0"/><w:bCs w:val="0"/>'
        props += "<w:rtl/>" if right else ""
        body = "".join(
            "<w:br/>" if part == "\n" else "<w:tab/>" if part == "\t"
            else f'<w:t xml:space="preserve">{escape(part)}</w:t>'
            for part in re.split("([\n\t])", piece) if part)
        out.append(f"<w:r>{'<w:rPr>' + props + '</w:rPr>' if props else ''}{body}</w:r>")
    return "".join(out)


def paragraph(style, content, rtl=False, keep=None, bullet=False):
    props = f'<w:pStyle w:val="{style}"/>' if style != "Normal" else ""
    if keep is not None:
        props += "<w:keepNext/>" if keep else '<w:keepNext w:val="0"/>'
    if bullet:
        props += '<w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr>'
    if rtl:
        props += "<w:bidi/>"
    return f"<w:p>{'<w:pPr>' + props + '</w:pPr>' if props else ''}{content}</w:p>"


def simple(style, text, **options):
    rtl = is_rtl(text)
    return paragraph(style, run(text, rtl), rtl, **options)


def safe_url(value):
    """The url as a valid URI if it is http, https or mailto, else "". Word rejects files with broken ones."""
    url = one_line(value)
    try:
        parts = urlsplit(url)
        scheme = parts.scheme.lower()
        if scheme == "mailto":
            good = "@" in parts.path
        elif scheme in ("http", "https"):
            host, port = parts.hostname or "", parts.port
            good = bool(re.fullmatch(r"[\w.-]+|[0-9a-f:.]+", host)) and "\\" not in parts.netloc
            if good and not parts.netloc.isascii():
                netloc = host.encode("idna").decode() + (f":{port}" if port else "")
                url = parts._replace(netloc=netloc).geturl()
        else:
            good = False
        if not good:
            return ""
        url = re.sub(r"%(?![0-9A-Fa-f]{2})", "%25", url)
        head, mark, fragment = url.partition("#")
        keep = ":/?[]@!$&'()*+,;=%-._~"
        return quote(head, safe=keep) + mark + quote(fragment, safe=keep)
    except (ValueError, UnicodeError):
        return ""


def link(links, url, text, rtl):
    """A hyperlink if the url is safe, plain runs if not. links maps url -> relationship id."""
    target = safe_url(url)
    if not target:
        return run(text, rtl)
    rid = links.setdefault(target, f"rId{len(links) + 10}")
    return f'<w:hyperlink r:id="{rid}" w:history="1">{run(text, rtl, "Hyperlink")}</w:hyperlink>'


# ---------- body ----------

def header(doc, links):
    out = [simple(style, text) for style, text in
           (("Title", one_line(doc.get("name"))), ("Subtitle", one_line(doc.get("headline")))) if text]
    items = [(one_line(c.get("text")), c.get("url")) for c in doc.get("contact") or []]
    items = [(text, url) for text, url in items if text]
    if items:
        rtl = is_rtl(one_line(doc.get("name")))  # the header reads one way
        parts = [link(links, url, text, rtl) for text, url in items]
        out.append(paragraph("Contact", run("  |  ", rtl).join(parts), rtl))
    return out


def entry(item, links):
    title, side, sub = (one_line(item.get(k)) for k in ("title", "side", "sub"))
    text = clean(item.get("text"))
    bullets = [b for b in map(clean, item.get("bullets") or []) if b]
    url = item.get("url")
    if not title:
        sub, side = "  |  ".join(s for s in (sub, side) if s), ""
    out = []
    if title:
        rtl = is_rtl(title)
        content = link(links, url, title, rtl)
        if side:
            content += f'<w:r><w:tab/></w:r>{run(side, rtl, "Side", bold=False)}'
        out.append(paragraph("Heading2", content, rtl))
    if sub:
        out.append(simple("EntrySub", sub))
    if text:
        out.append(simple("Normal", text))
    if not title and safe_url(url):
        out.append(paragraph("Normal", link(links, url, one_line(url), False)))
    out += [simple("ListBullet", b, bullet=True) for b in bullets]
    if out:  # the last paragraph of an entry must not drag the next one along
        out[-1] = unkeep(out[-1])
    return out


def unkeep(xml):
    """Turn keep-with-next off on a paragraph whose style turns it on."""
    for style in ("Heading2", "EntrySub"):
        mark = f'<w:pStyle w:val="{style}"/>'
        xml = xml.replace(mark, mark + '<w:keepNext w:val="0"/>', 1)
    return xml


def labelled(line):
    label, text = one_line(line.get("label")), clean(line.get("text"))
    if not label and not text:
        return ""
    rtl = is_rtl(label or text)  # in "label: text" the label sets the direction
    content = run(label + (":" if text and not label.endswith(":") else ""), rtl, bold=True) if label else ""
    if text:
        content += run((" " if label else "") + text, rtl)
    return paragraph("Normal", content, rtl)


def section(part, links):
    body = [simple("Normal", t) for t in map(clean, part.get("paragraphs") or []) if t]
    body += [p for p in map(labelled, part.get("lines") or []) if p]
    for item in part.get("entries") or []:
        body += entry(item, links)
    title = one_line(part.get("title"))
    if body and title:
        body.insert(0, simple("Heading1", title))
    return body


def document(doc, links):
    body = header(doc, links)
    for part in doc.get("sections") or []:
        body += section(part, links)
    page = (f'<w:sectPr><w:pgSz w:w="{PAGE_W}" w:h="{PAGE_H}"/><w:pgMar w:top="{TOP}" w:right="{SIDE}" '
            f'w:bottom="{TOP}" w:left="{SIDE}" w:header="567" w:footer="567" w:gutter="0"/></w:sectPr>')
    return f'<w:document xmlns:w="{W}" xmlns:r="{R}"><w:body>{"".join(body) or "<w:p/>"}{page}</w:body></w:document>'


# ---------- fixed parts ----------

def fonts(name):
    return f'<w:rFonts w:ascii="{name}" w:hAnsi="{name}" w:eastAsia="{name}" w:cs="Arial"/>'


def size(points):
    half = int(points * 2)
    return f'<w:sz w:val="{half}"/><w:szCs w:val="{half}"/>'


def spacing(before, after, line=None):
    extra = f' w:line="{line}" w:lineRule="auto"' if line else ""
    return f'<w:spacing w:before="{before}" w:after="{after}"{extra}/>'


def color(value):
    return f'<w:color w:val="{value}"/>'


RIGHT_TAB = f'<w:tabs><w:tab w:val="right" w:pos="{WIDTH}"/></w:tabs>'
RULE = '<w:pBdr><w:bottom w:val="single" w:sz="4" w:space="2" w:color="8A9BB3"/></w:pBdr>'

# id, name, paragraph properties, run properties
PARAGRAPH_STYLES = [
    ("Title", "Title", spacing(0, 20), BOLD + color(ACCENT) + size(24)),
    ("Subtitle", "Subtitle", spacing(0, 60), color(MUTED) + size(12.5)),
    ("Contact", "Contact", spacing(0, 60), color(MUTED) + size(9.5)),
    ("Heading1", "heading 1", "<w:keepNext/><w:keepLines/>" + RULE + spacing(220, 100) + '<w:outlineLvl w:val="0"/>',
     BOLD + color(ACCENT) + size(12)),
    ("Heading2", "heading 2", "<w:keepNext/><w:keepLines/>" + RIGHT_TAB + spacing(100, 10)
     + '<w:outlineLvl w:val="1"/>', BOLD + color(INK) + size(11)),
    ("EntrySub", "Entry Subtitle", "<w:keepNext/>" + spacing(0, 20), "<w:i/><w:iCs/>" + color(MUTED) + size(10)),
    ("ListBullet", "List Bullet", '<w:numPr><w:numId w:val="1"/></w:numPr>' + spacing(0, 20), ""),
]
NEXT = {"Heading1": "Normal", "Heading2": "Normal", "Title": "Subtitle", "Subtitle": "Contact", "Contact": "Normal"}


def styles():
    out = [f'<w:styles xmlns:w="{W}"><w:docDefaults><w:rPrDefault><w:rPr>{fonts("Calibri")}{size(10.5)}'
           '<w:lang w:val="en-US" w:eastAsia="en-US" w:bidi="ar-SA"/></w:rPr></w:rPrDefault>'
           f'<w:pPrDefault><w:pPr>{spacing(0, 40, 252)}</w:pPr></w:pPrDefault></w:docDefaults>'
           '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/>'
           f'<w:rPr>{color(INK)}</w:rPr></w:style>']
    for key, name, ppr, rpr in PARAGRAPH_STYLES:
        follow = f'<w:next w:val="{NEXT[key]}"/>' if key in NEXT else ""
        out.append(f'<w:style w:type="paragraph" w:styleId="{key}"><w:name w:val="{name}"/>'
                   f'<w:basedOn w:val="Normal"/>{follow}<w:qFormat/><w:pPr>{ppr}</w:pPr>'
                   f"{'<w:rPr>' + rpr + '</w:rPr>' if rpr else ''}</w:style>")
    for key, name, rpr in (("Hyperlink", "Hyperlink", color("1F4E8C") + '<w:u w:val="single"/>'),
                           ("Side", "Entry Side", color(MUTED) + size(10))):
        out.append(f'<w:style w:type="character" w:styleId="{key}"><w:name w:val="{name}"/><w:rPr>{rpr}</w:rPr></w:style>')
    return "".join(out) + "</w:styles>"


def numbering():
    return (f'<w:numbering xmlns:w="{W}"><w:abstractNum w:abstractNumId="0"><w:multiLevelType w:val="singleLevel"/>'
            '<w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="bullet"/><w:pStyle w:val="ListBullet"/>'
            '<w:lvlText w:val="\u2022"/><w:lvlJc w:val="left"/><w:pPr><w:ind w:left="340" w:hanging="227"/></w:pPr>'
            '</w:lvl></w:abstractNum><w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num></w:numbering>')


SETTINGS = (f'<w:settings xmlns:w="{W}"><w:defaultTabStop w:val="720"/><w:characterSpacingControl w:val="doNotCompress"/>'
            '<w:compat><w:compatSetting w:name="compatibilityMode" '
            'w:uri="http://schemas.microsoft.com/office/word" w:val="15"/></w:compat></w:settings>')

FONT_TABLE = (f'<w:fonts xmlns:w="{W}"><w:font w:name="Calibri"><w:altName w:val="Carlito"/>'
              '<w:panose1 w:val="020F0502020204030204"/><w:charset w:val="00"/><w:family w:val="swiss"/>'
              '<w:pitch w:val="variable"/></w:font><w:font w:name="Arial"><w:altName w:val="Liberation Sans"/>'
              '<w:panose1 w:val="020B0604020202020204"/><w:charset w:val="00"/><w:family w:val="swiss"/>'
              '<w:pitch w:val="variable"/></w:font></w:fonts>')

# part name, relationship type, content type
PARTS = [("styles.xml", "styles", "styles"), ("numbering.xml", "numbering", "numbering"),
         ("settings.xml", "settings", "settings"), ("fontTable.xml", "fontTable", "fontTable")]


def content_types():
    items = [("/word/document.xml", CT + "document.main+xml")]
    items += [(f"/word/{name}", f"{CT}{kind}+xml") for name, _, kind in PARTS]
    items.append(("/docProps/core.xml", "application/vnd.openxmlformats-package.core-properties+xml"))
    return (f'<Types xmlns="{PKG}/content-types"><Default Extension="rels" '
            'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            + "".join(f'<Override PartName="{n}" ContentType="{t}"/>' for n, t in items) + "</Types>")


def relationships(items):
    return f'<Relationships xmlns="{PKG}/relationships">' + "".join(
        f'<Relationship Id="{rid}" Type="{kind}" Target={quoteattr(target)}{mode}/>'
        for rid, kind, target, mode in items) + "</Relationships>"


def core(doc):
    title, name = escape(one_line(doc.get("title"))), escape(one_line(doc.get("name")))
    return (f'<cp:coreProperties xmlns:cp="{PKG}/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/">'
            f"<dc:title>{title}</dc:title><dc:creator>{name}</dc:creator><dc:language>en</dc:language>"
            "</cp:coreProperties>")


def render(doc):
    links = {}
    body = document(doc, links)
    root_rels = [("rId1", f"{R}/officeDocument", "word/document.xml", ""),
                 ("rId2", f"{PKG}/relationships/metadata/core-properties", "docProps/core.xml", "")]
    doc_rels = [(f"rId{i}", f"{R}/{kind}", name, "") for i, (name, kind, _) in enumerate(PARTS, 1)]
    doc_rels += [(rid, f"{R}/hyperlink", url, ' TargetMode="External"') for url, rid in links.items()]
    files = [("[Content_Types].xml", content_types()), ("_rels/.rels", relationships(root_rels)),
             ("docProps/core.xml", core(doc)), ("word/document.xml", body),
             ("word/_rels/document.xml.rels", relationships(doc_rels)), ("word/styles.xml", styles()),
             ("word/numbering.xml", numbering()), ("word/settings.xml", SETTINGS),
             ("word/fontTable.xml", FONT_TABLE)]
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as package:
        for name, xml in files:
            info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.compress_type, info.create_system = zipfile.ZIP_DEFLATED, 0
            package.writestr(info, (HEAD + xml).encode("utf-8"))
    return out.getvalue()
