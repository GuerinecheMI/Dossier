"""Education and past jobs in a form: which row of the profile a field asks about, and what to put there.

Forms repeat "School, Degree, Start date" once for each school and "Company, Title, From, To" once for each job. A field such as
"Start date" means nothing by itself, so the fields around it decide. Plain functions, no database and no network, like facts.py.
Some of the wordings come from FormFilla, see NOTICES.md.
"""
import re

MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
LONG = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
FRENCH = {"janv": 1, "févr": 2, "fevr": 2, "fév": 2, "fev": 2, "mars": 3, "avr": 4, "mai": 5, "juin": 6, "juil": 7, "août": 8, "aout": 8, "déc": 12}
POINT = re.compile(r"(?:(?P<name>[^\W\d_]{3,10})\.?,? +|(?P<num>\d{1,2})[/.])?(?P<year>(?:19|20)\d\d)(?:-(?P<iso>\d\d)(?!\d))?")
NOW = re.compile(r"\b(present|current|currently|now|today|ongoing|pr[ée]sent|aujourd'hui|en cours)\b", re.I)

PART = r"( ?[-(]? ?(?P<part>month|mm|year|yyyy|day|dd)\)?)?"
EDUCATION = (
    ("school", r"(name of (the |your )?)?(school|university|college|institution|institute)( ?(/|or|,) ?(school|university|college|institution))*( name| attended)?"),
    ("degree", r"(highest )?(degree|type of degree|qualification|level of education|education level|level of study)( (type|level|obtained|earned|title|name|received))?"),
    ("field", r"discipline|(major|field|area|subject|course)( ?(/|or|,) ?(major|discipline))?( of study)?|field ?/ ?major|speciali[sz]ation|concentration"),
    ("end", r"((expected|anticipated) )?(graduation|completion)( date)?" + PART),
)
EXPERIENCE = (
    ("company", r"(name of (the |your )?)?(company|employer|organi[sz]ation)( ?(/|or) ?(company|employer|organi[sz]ation))?( name)?"),
    ("title", r"(job |position |role )?title|position( held| title)?|job role|role"),
    ("text", r"(job |role |work |position )?(description|responsibilities|duties)( of (role|duties|work))?|(key |main )?(responsibilities|duties|achievements)( and achievements)?|roles? (and|&) responsibilities"),
)
SHARED = (
    ("start", r"(start|starting|from|date started|date from)( date)?" + PART),
    ("end", r"(end|ending|to|until|date ended|date to|finish)( date)?" + PART),
    ("now", r"(i )?(am )?(currently|still|presently) (work|working|employed|study|studying|attend|attending|enrolled)\b.{0,40}|(this is )?(my )?current (role|position|job|employer|school)"),
    ("", r"gpa|grade( point average)?|(final )?grade|minor|honou?rs|activities|notes|location|city|country|(employment|job|contract) type|industry|department|"
         r"supervisor('?s)?( name)?|reason for leaving|team size"),
)
SCHOOLISH = re.compile(r"universit|school|college|institut|academ|facult|[ée]cole|lyc[ée]e|polytechn|hochschule", re.I)
LEVELS = (
    ("doctor", r"\bph\.? ?d\b|doctor|\bdoctorat\b"), ("master", r"master|\bm\.? ?sc\b|\bmba\b|\bm\.? ?eng\b|\bm\.a\b|\bma\b(?= )"),
    ("bachelor", r"bachelor|\bb\.? ?sc\b|\bb\.? ?eng\b|\bb\.a\b|\bba\b(?= )|\blicence\b|undergraduate"), ("associate", r"\bassociate"),
    ("school", r"high school|secondary school|baccalaur[ée]at|\bged\b"),
)
ARTS = (("science", r"science|\bb\.? ?sc\b|\bm\.? ?sc\b"), ("arts", r"\barts\b|\bb\.a\b|\bm\.a\b"), ("engineering", r"\bb\.? ?eng\b|\bm\.? ?eng\b"), ("business", r"\bmba\b|business"))


def _match(names, label):
    for key, pattern in names:
        m = re.fullmatch(pattern, label, re.I)
        if m:
            part = (m.groupdict().get("part") or "").lower()
            return key, {"mm": "month", "yyyy": "year", "dd": "day"}.get(part, part)
    return None


def _plain(label):
    label = re.sub(r"\s+", " ", re.sub(r"[*✱]", "", str(label or ""))).strip(" :.?")
    label = re.sub(r"\s*\((required|optional)\)$", "", label, flags=re.I)
    return re.sub(r"^(education|employment|(work )?experience|school|job|employer|position) ?#?\d+[ :.-]+|\s+#?\d{1,2}$", "", label, flags=re.I)


def places(fields):
    """{field id: (kind, row, key, part)} for fields that belong to a school or a past job. key is "" for one that this can't answer."""
    out, rows, run = {}, {"education": 0, "experience": 0}, []

    def close():
        kind = next((k for _, k, _, _ in run if k), None)
        while run and not run[-1][2]:  # a city after the last question about a school is the person's own
            run.pop()
        keys = {key for _, _, key, _ in run}
        if "start" in keys and "end" not in keys and "now" not in keys:  # "Start date" alone is when the person could start here
            run[:] = [x for x in run if x[2] != "start"]
            keys.discard("start")
        whole = "school" in keys and keys & {"degree", "field", "end"} if kind == "education" else {"company", "title"} <= keys and keys & {"end", "now"}
        if whole:
            for fid, _, key, part in run:
                out[fid] = (kind, rows[kind], key, part)
            rows[kind] += 1
        run.clear()

    for f in fields:
        label = _plain(f.get("label"))
        own = [(kind, _match(names, label)) for kind, names in (("education", EDUCATION), ("experience", EXPERIENCE))]
        kind, hit = next(((k, m) for k, m in own if m), (None, None)) if f.get("type") != "file" else (None, None)
        now = next((k for _, k, _, _ in run if k), None)
        if hit and now and kind != now:
            close()
        if not hit:
            hit = _match(SHARED, label) if run and f.get("type") != "file" else None
        if not hit:
            close()
            continue
        if hit[0] and any((key, part) == hit for _, _, key, part in run):  # the same question again: the next school or job
            close()
        if run or kind:
            run.append((str(f.get("id")), kind, *hit))
    close()
    return out


def points(text):
    """(start, end) of "Jul 2024 to Sep 2025". Each is (year, month or None), and end is "now" for a job that goes on. None when unclear."""
    found = []
    for m in POINT.finditer(text or ""):
        month = None
        if m["name"]:
            name = m["name"].lower()
            month = next((n for x, n in FRENCH.items() if name.startswith(x)), None) or (MONTHS.index(name[:3]) + 1 if name[:3] in MONTHS else None)
        elif m["num"] or m["iso"]:
            month = int(m["num"] or m["iso"])
            if not 1 <= month <= 12:
                return None, None
        found.append((int(m["year"]), month))
    if len(found) == 2 and found[0][0] <= found[1][0]:
        return found[0], found[1]
    return (found[0], "now") if len(found) == 1 and NOW.search(text) else (None, None)


def rows(kind, profile):
    if kind == "experience":
        return [x for x in profile.get("experience") or [] if x.get("title") and x.get("place")]
    # Certificates are kept in the same list. They aren't schools.
    return [x for x in profile.get("education") or [] if x.get("place") and (SCHOOLISH.search(x["place"]) or level(x.get("title")))]


def level(title):
    return next((name for name, pattern in LEVELS if re.search(pattern, title or "", re.I)), None)


def subject(title):
    """"Computer Science" out of "BSc in Computer Science". "" when the title doesn't say."""
    m = re.search(r"\b(?:in|en) ([A-ZÀ-Ý].+)$", title or "") or re.match(r"(?:B\.?Sc|M\.?Sc|B\.?A|M\.?A|B\.?Eng|M\.?Eng|Ph\.?D|Bachelor's|Master's|Licence|Master)\.?,? (?!of\b|degree\b)([A-ZÀ-Ý].+)$", title or "")
    return re.split(r"\s*[(,;|]", m[1])[0].strip() if m else ""


def _degree(title, options):
    if not options:
        return title
    exact = [o for o in options if o.strip().lower() == title.strip().lower()]
    if exact:
        return exact[0]
    name = level(title)
    same = [o for o in options if name and level(o) == name]
    kinds = [k for k, pattern in ARTS if re.search(pattern, title, re.I)][:1]
    fits = [o for o in same if any(re.search(rf"\b{k}\b", o, re.I) for k in kinds)]
    # "Bachelor of Law" says more than the level, so it is only right when the title says it too.
    same = fits if len(fits) == 1 else [o for o in same if "philosophy" in o.lower() or not re.search(r"\b(of|in)\b", o, re.I)]
    return same[0] if len(same) == 1 else None


def _date(at, part, kind, options, layout, guess):
    year, month = at
    if part == "day":
        return None
    if part == "month" or (options and not part and all(o.strip()[:3].lower() in MONTHS for o in options)):
        if not month:
            return None
        if options:
            hits = [o for o in options if re.match(rf"0?{month}(?!\d)", o.strip()) or o.strip().lower().startswith(MONTHS[month - 1])]
            return hits[0] if len(hits) == 1 else None
        return LONG[month - 1] if kind == "combobox" else f"{month:02d}"
    if part == "year" or options:
        hits = [o for o in options if o.strip() == str(year)]
        return hits[0] if hits else None if options else str(year)
    if kind == "number":
        return str(year)
    if kind == "month":
        return f"{year}-{month:02d}" if month else None
    if kind == "date" or re.search("d", layout, re.I):  # the profile has no day, so the first of the month is only for a person to check
        return laid_out(f"{year}-{month:02d}-01", kind, layout) if month and guess else None
    if layout:
        return laid_out(f"{year}-{month:02d}-01", kind, layout) if month else str(year) if layout.lower() in ("yyyy", "jjjj", "aaaa") else None
    return f"{LONG[month - 1][:3]} {year}" if month else str(year)


LAYOUT = re.compile(r"([dtjmya]{1,4})([-/. ]?)([mdy]{1,4})(?:([-/. ]?)([yjad]{2,4}))?", re.I)


def laid_out(iso, kind, layout):
    """2026-02-09 the way a box asks for it, such as "MM/DD/YYYY". None when the layout can't be read."""
    if kind == "date" or not layout:
        return iso
    year, month, day = iso.split("-")
    out = re.sub(r"yyyy|jjjj|aaaa|yy|mm|m|dd|tt|jj|d", lambda m: {"y": year, "a": year, "j": year if len(m[0]) == 4 else day, "m": month, "d": day, "t": day}[m[0][0]][-2:]
                 if len(m[0]) < 4 else year, layout.lower())
    return out if re.fullmatch(r"[\d\-/. ]+", out) and year[-2:] in out else None


def answer(place, field, profile, guess=False):
    """What the profile says for this field, or None. guess: a person will look at it, so a missing day may be the first."""
    (kind, row, key, part), have = place, rows(place[0], profile)
    if row >= len(have) or not key:
        return None
    x, ask, options = have[row], str(field.get("type") or "text"), [str(o) for o in field.get("options") or []]
    start, end = points(x.get("dates"))
    if key == "now":
        return "Yes" if end == "now" and ask == "checkbox" else None
    if ask == "checkbox":
        return None
    if key in ("start", "end"):
        at = start if key == "start" else end
        return _date(at, part, ask, options, str(field.get("format") or ""), guess) if at and at != "now" else None
    if key == "degree":
        return _degree(x.get("title") or "", options)
    if key == "text":
        return "\n".join(x.get("bullets") or []) or None
    said = {"school": x.get("place"), "company": x.get("place"), "title": x.get("title"), "field": subject(x.get("title"))}[key]
    if options:
        hits = [o for o in options if o.strip().lower() == (said or "").strip().lower()]
        if not hits and guess and key == "school" and ask == "combobox" and len(options) >= 100:
            return said or None  # a list of all universities is only read in part, and is searched by typing
        return hits[0] if hits else None
    return said or None


def named(place, label):
    """The question as it is asked and saved, so that the answer for one school or job is never used for another."""
    kind, row, key, _ = place
    if row == 0 and key in ("school", "degree", "field", "company", "title"):
        return label
    return f"{label} ({'education' if kind == 'education' else 'past job'} {row + 1})"
