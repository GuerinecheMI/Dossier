"""Text cleaning, scoring, drafting and form matching. No network, no database."""
import html
import re
from collections import Counter
from datetime import date
from functools import lru_cache
from html.parser import HTMLParser

from . import skills
from .skills import LANGUAGES

# ---------- text ----------


class Refused(Exception):
    """A request that can't be carried out, with the reason in plain words for the person."""
    def __init__(self, message, code=409):
        super().__init__(message)
        self.code = code


BLOCK = {"p", "div", "br", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "section"}


class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1
        elif tag == "li":
            self.out.append("\n- ")
        elif tag in BLOCK:
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip = max(0, self.skip - 1)
        elif tag in BLOCK and tag != "li":
            self.out.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(re.sub(r"\s+", " ", data))


def to_text(value):
    """HTML (also entity-escaped HTML, as Greenhouse sends) to readable plain text."""
    value = value or ""
    if "&lt;" in value and "<" not in value:
        value = html.unescape(value)
    if "<" not in value:
        return html.unescape(value).strip()
    parser = _Text()
    parser.feed(value)
    parser.close()
    lines = [re.sub(r"[ \t\xa0]+", " ", line).strip() for line in "".join(parser.out).split("\n")]
    lines = ["" if line == "-" else line for line in lines]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def has_term(term, text):
    """Whole-term, case-insensitive. Handles C++, C#, .NET, Node.js."""
    term = term.strip()
    if not term:
        return False
    pattern = r"(?<![A-Za-z0-9])" + re.escape(term) + r"(?![A-Za-z0-9+#])"
    return re.search(pattern, text, re.I) is not None


# ---------- scoring ----------

WORLD = re.compile(r"\b(worldwide|global(?:ly)?(?! (?!remote\b|hiring\b)[a-z])|any country|all countries|anywhere(?! in (?!the world)))\b", re.I)
SENIOR = re.compile(r"\b(senior|sr|snr|staff|principal|lead|leader|head|director|[se]?vp|vice president|chief|manager|architect|experienced|expert[- ]level|iii|iv|l[5-9])\b", re.I)
JUNIOR = re.compile(r"\b(junior|jr|intern|internship|entry[- ]level|early[- ]career|graduate|trainee|apprentice|associate|working student)\b", re.I)
RANGE = (r"all levels|any level|(?:all|any|multiple|various|different|several) (?:levels of )?(?:seniority|experience)(?: levels?)?|(?:roles and )?seniority levels"
         r"|(?:from )?(?:junior|graduate|entry)(?:[- ]level)? (?:to|through) (?:senior|staff|principal|lead)")
ANY_LEVEL = re.compile(rf"\b({RANGE})\b", re.I)
BEGINNER = re.compile(rf"\b({RANGE}|no (?:prior |previous )?experience (?:is )?(?:required|needed|necessary)|early[- ]career|recent graduates?)\b", re.I)

# Languages. A post that insists on one is found sentence by sentence.
SPEAKING = re.compile(r"\b([A-Za-z]+)[- ](?:speaking|speaker)\b", re.I)
_LANG = "(?:" + "|".join(sorted(LANGUAGES)) + ")"
_LANGS = rf"({_LANG}(?:(?:, and |, | and | & | ?\+ ?| ?/ ?| as well as ){_LANG}){{0,6}})\b(?! (?:market|company|team|customers?|clients?|office|law|tax|version|cuisine|companies|users?|subsidiary)\b)"
NEEDS_LANGUAGE = re.compile(
    rf"\b(?:fluen(?:t|cy)|native|proficien(?:t|cy)|bilingual|mother tongue|speaks?|excellent|strong|very good|good|command|knowledge)\b[^,;]{{0,30}}?\b{_LANGS}"
    rf"|\b{_LANGS} (?:language )?(?:skills?|fluency|proficiency|speakers?|(?:is |are )?(?:required|mandatory|essential|necessary|a must)|\(?(?:native|fluent|c1|c2)\b)", re.I)
SOFT = re.compile(r"\b(if you|plus|bonus|nice[- ]to[- ]have|preferred|preferably|ideally|advantage\w*|beneficial|desirable|desired|asset|optional|not (?:required|necessary|mandatory|essential))\b", re.I)
COMMON = {"english": "the and of to you with for we", "german": "und die der wir sie mit für ist ein auf", "french": "et les des vous nous une pour dans est avec",
          "spanish": "y los las para una con que del nuestro es", "portuguese": "e os para uma com que você nossa em não", "dutch": "en het een van wij voor je met zijn op",
          "italian": "e il di per una con che nostro sono della"}
COMMON = {name: set(words.split()) for name, words in COMMON.items()}

NUMBERS = "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen".split()
YEARS = re.compile(r"\b(\d{1,2}|" + "|".join(NUMBERS) + r") ?(\+|plus )?(?: ?(?:-|–|to) ?\d{1,2} ?\+?)? ?(?:years?|yrs?)\b", re.I)
YEARS_ASKED = re.compile(r"\b(?:experience|exp|minimum|min|at least|(?:years?|yrs?) (?:in|of|as|with|working))\b", re.I)
OWN_YEARS = re.compile(r"\b(?:we have|we've|we bring|our (?:company|firm|founders?|combined|history)|combined|has been|have been|founded|established|in business"
                       r"|for (?:over|more than|nearly|almost|the (?:past|last))|(?:past|last|next|first) \w+ (?:years|yrs))\b", re.I)

# Countries. “US” needs its capitals, or “join us” would count.
PLACE = (r"(?:(?-i:USA?|U\.S\.(?:A\.)?|UK|U\.K\.|EU|EEA)|united states|united kingdom|canada|european union|europe|germany|france|spain|italy|poland|netherlands|ireland|switzerland|sweden"
         r"|india|brazil|mexico|australia|new zealand|philippines|singapore|japan|latin america|latam|north america)(?![A-Za-z])")
LOCKED = re.compile("|".join((
    r"\b(?:must|need to|needs to|have to|required to|should) (?:be )?(?:currently |physically |legally |permanently )*(?:live|reside|residing|based|located|living)(?: \w+)? (?:in|within) (?:the )?(?-i:[A-Z])[\w.,/& -]{0,60}",
    rf"\b(?:authori[sz]ed|eligible|eligibility|authori[sz]ation|right|permitted|permit|able) to work (?:lawfully |legally )?(?:in|within) (?:the )?{PLACE}",
    rf"\b(?:open|available|limited|restricted) (?:only |exclusively )?to (?:candidates|applicants|residents|people)[^.\n]{{0,30}}\b(?:in|of|from) (?:the )?{PLACE}",
    rf"\b(?:only|exclusively) (?:able to )?(?:hire|hiring|accept|accepting|consider|considering|recruit)[^.\n]{{0,40}}\b(?:in|from|within) (?:the )?{PLACE}",
    rf"\b(?:location|eligibility)[^:\n]{{0,40}}: (?:must be )?(?:based|located|residing) in (?:the )?{PLACE}",
    rf"\bmust be (?:an? )?{PLACE}[- ]based",
    rf"\b(?<![A-Za-z]){PLACE}[- ]based (?:candidates?|applicants?|role|position|job|only|residents?)",
    rf"\b(?:must|require\w*|need\w*|only)\b[^.\n]{{0,40}}\b{PLACE} (?:work (?:authori[sz]ation|permit|visa)|citizen(?:s|ship)?|residen(?:ts?|cy))",
    rf"\b{PLACE} (?:work (?:authori[sz]ation|permit)|citizen(?:s|ship)?|residen(?:ts?|cy)) (?:only|(?:is )?(?:required|needed))",
    rf"\b{PLACE}(?: candidates| applicants| residents)?[- ]only\b")), re.I)
LOCKED_TITLE = re.compile(rf"(?<![A-Za-z]){PLACE}[- /]*(?:only|remote|based)\b|\bremote[- ,(/]+(?:in )?(?:the )?{PLACE}", re.I)
SAME_COUNTRY = [{"united states", "united states of america", "usa", "us", "u.s.", "u.s.a."}, {"united kingdom", "uk", "u.k.", "great britain", "england"},
                {"united arab emirates", "uae"}, {"south korea", "korea"}, {"czech republic", "czechia"}, {"netherlands", "the netherlands", "holland"}, {"turkey", "türkiye"}]

# What kind of work a job title describes. The first group decides the role even when a wanted word is also in the title:
# a “Telecom Account Executive” sells.
FIRM = [(name, re.compile(rf"\b(?:{words})\b", re.I)) for name, words in (
    ("sales", r"sales\w*|tele-?sales|pre-?sales|account (?:executive|manager|director)|business development|partnerships?|partner|alliances?|sdr|bdr|outbound|closer(?! to)|(?:appointment )?setter"),
    ("finance", r"finance|financial|accountant|accounting|tax|payroll|bookkeep\w*|audit\w*|treasury|billing|investment|economist|cfo|fp&a|accounts (?:payable|receivable)|(?:financial|group|cost|plant) controller|^controller"),
    ("hiring and HR", r"recruit\w*|talent(?: acquisition)?(?: partner| specialist| manager)?|(?<!/)hr|human resources|people (?:partner|operations)|workplace"),
    ("legal", r"legal|counsel|lawyer|attorney|paralegal|compliance"),
    ("management", r"(?:product|project|program|programme|engineering|operations|office|delivery|community|marketing|support|success) (?:manager|management|owner|lead|director)|chief of staff|procurement|supply chain|buyer"),
    ("healthcare", r"nurs(?:e|es|ing)|rn|lpn|midwife|paramedic|caregiver|carer|physician|doctor|(?:physio)?therapist|surgeon|dentist|pharmacist|veterinar\w*|radiographer"
                   r"|(?:medical|clinical|dental|health ?care|pharmacy) (?:assistant|technician|coder|director|officer|specialist|hygienist|scribe|associate)"),
)]
LOOSE = [(name, re.compile(rf"\b(?:{words})\b", re.I)) for name, words in (
    ("video", r"video\w*|content editor|short-form|motion (?:graphics|designer)|film\w*|youtube"),
    ("language", r"translat\w*|interpret(?:er|ing)|linguist\w*|proofread\w*|locali[sz]ation|transcri\w*|subtitl\w*|language (?:expert|specialist)"),
    ("support", r"(?:technical|tech|it|desktop|software|application|product|customer|cloud|internal|l[123]|tier [123]) (?:customer )?support|support (?:engineer|technician|specialist|analyst)|help ?desk|service desk"),
    ("networking", r"network|networks|networking|noc|telecom\w*|voip|wireless|rf"),
    ("embedded", r"embedded|firmware|iot|fpga|robotics|hardware|electronics|devices|kernel|rtos"),
    ("security", r"security|penetration|soc analyst|cyber\w*"),
    ("data", r"data (?:scientist|engineer|analyst|science)|machine learning|ml|ai engineer|computer vision|deep learning"),
    ("software", r"software|developer|programmer|programming|coding|python|web|ios|android|sdet|dba|(?:it|database|solutions) (?:administrator|engineer)|back-?end|front-?end|full[- ]?stack|devops|sre|site reliability|qa|test(?:ing)? engineer"
                 r"|(?:cloud|platform|systems?|infrastructure|linux|ubuntu|maintenance|operations) (?:\w+ )?(?:engineer|administrator)|sysadmin|open source"),
    ("marketing", r"marketing|marketer|seo|sem|social media|brand|copywriter|content (?:writer|marketer|strategist)|growth|communications|public relations|influencer|ads"),
    ("design", r"designer|design|ux|ui|illustrator|artist|animator"),
    ("teaching", r"teacher|tutor|instructor|professor|curriculum|educator"),
    ("admin", r"assistant|receptionist|data entry|clerk|coordinator|customer (?:service|success|care)|moderator"),
)]
TECHNICAL = {"support", "networking", "embedded", "security", "data", "software"}


TRADE = re.compile(r"\b(?:engineer|developer|programmer|sre|sysadmin|technician|administrator)\b", re.I)
TEACHES = re.compile(r"\b(?:instructor|teacher|tutor|lecturer|educator)\W*$", re.I)


def role_of(title):
    """The kinds of work a title describes, main one first."""
    return list(_roles(str(title or "")))


@lru_cache(maxsize=4096)
def _roles(title):
    # What follows a comma or a dash is the product or the place: “Software Engineer, Billing” isn't a finance job.
    head = re.split(r",| [-–—|:] |\s*[(\[|]", title)[0].strip()
    if TEACHES.search(head):
        return ["teaching"]
    for part in dict.fromkeys((head, title)):
        firm = []
        for name, rx in FIRM:
            for m in rx.finditer(part):
                firm.append((m.end(), -m.start(), name))  # the last word is the job: a “Nurse Recruiter” recruits
        if TRADE.search(part):
            firm = [f for f in firm if f[2] in ("sales", "management")]
        if firm:
            return [max(firm)[2]]
        loose = [name for name, rx in LOOSE if rx.search(part)]
        if loose:
            return loose
    return []


def wanted_roles(prefs):
    return {r for t in (prefs.get("titles") or []) + (prefs.get("keywords") or []) for r in role_of(t)}


# Places whose name holds another place's name: South Africa isn't the region Africa.
LOOKALIKE = re.compile(r"\b(?:(?:south(?:ern)?|sub[- ]saharan|west(?:ern)?|east(?:ern)?|central)[- ]africa|new mexico"
                       r"|(?:atlanta|savannah|augusta|athens),? georgia|georgia,? (?:usa?|united states))\b", re.I)


def places_of(country, regions=(), city=""):
    """Every name for where the person lives."""
    names = [p for p in [country, city, *regions] if p]
    return names + [other for group in SAME_COUNTRY if (country or "").strip().lower() in group for other in sorted(group)]


def _in_places(places, text):
    rest = LOOKALIKE.sub(" ", text)
    # Short names such as US need their capitals.
    return any(re.search(rf"(?<![A-Za-z]){re.escape(p.upper())}(?![A-Za-z])", rest) if len(p) < 4 else
               has_term(p, text if LOOKALIKE.search(p) else rest) for p in places)


def location_fit(location, prefs, country, city=""):
    """Returns 'open', 'closed' or 'unknown' for where the applicant lives."""
    loc = str(location or "").strip()
    if not loc or re.fullmatch(r"(fully |100% )?remote", loc, re.I):
        return "unknown"
    places = places_of(country, prefs.get("regions") or [], city)
    loc = re.sub(r"\b(?:not|non)[- ](?:worldwide|global)\b", " ", loc, flags=re.I)
    kept, *left_out = re.split(r"\b(?:except(?: for)?|excluding|excl\.?|not (?:in|open to|available in)|outside(?: of)?|other than)\b", loc, maxsplit=1, flags=re.I)
    if left_out:
        if _in_places(places_of(country, city=city), left_out[0]):
            return "closed"
        if not kept.strip(" ,-(") or re.fullmatch(r"\W*remote\W*", kept, re.I):
            return "open"
    return "open" if _in_places(places, kept) or WORLD.search(kept) else "closed"


@lru_cache(maxsize=4)  # the checks below read the same post one after the other
def _pieces(text):
    """Sentences and lines, with single spaces."""
    return [p for p in re.split(r"\n|(?<=[.!?;]) (?=[A-Z(0-9])", re.sub(r"[^\S\n]+", " ", text)) if p.strip()]


def _optional(body):
    """The parts of a post under headings like “Nice to have”."""
    return "\n".join(re.sub(r"[^\S\n]+", " ", text) for kind, text in skills.sections(body) if kind == "preferred")


def needed_language(title, body, spoken):
    """A language the post insists on that the person doesn't speak."""
    others = LANGUAGES - spoken
    hit = next((m.group(1) for m in SPEAKING.finditer(title) if m.group(1).lower() in others), None)
    if hit or not spoken:
        return hit
    named = [w.lower() for w in re.findall(_LANGS, title, re.I) for w in re.findall(_LANG, w, re.I)]
    missing = [w for w in named if w in others]
    if missing and not SOFT.search(title) and not (re.search(r"\bor\b", title, re.I) and set(named) & spoken):
        return missing[0]
    words = Counter(re.findall(r"[^\W\d_]+", body[:6000].lower()))
    seen = {name: sum(words[w] for w in common) for name, common in COMMON.items()}
    main = max(seen, key=seen.get)
    if main in others and seen[main] >= 12 and seen[main] > 3 * seen["english"]:
        return main  # the post itself is written in it
    optional, low = None, body.lower()
    if not any(name in low for name in others):
        return None
    for piece in _pieces(body):
        for m in NEEDS_LANGUAGE.finditer(piece):
            asked = [w.lower() for w in re.findall(_LANG, m.group(1) or m.group(2), re.I)]
            missing = [w for w in asked if w in others]
            after = piece[m.end():]
            near = piece[max(0, m.start() - 30):m.end()] + after.split(",")[0] + (after if re.match(r", (?:but |though )?(?:nice|preferred|ideally|a plus|is a plus|not )", after) else "")
            if not missing or SOFT.search(near):
                continue
            if re.search(r"\b(?:or|either)\b", piece, re.I) and {w.lower() for w in re.findall(_LANG, piece, re.I)} & spoken:
                continue
            if optional is None:
                optional = _optional(body)
            if piece not in optional:
                return missing[0]
    return None


def needed_years(body):
    """The most years of experience a post asks for, or 0."""
    most, optional = 0, None
    if not re.search(r"years?\b|yrs?\b", body, re.I):
        return 0
    for piece in _pieces(body):
        for m in YEARS.finditer(piece):
            n = int(m.group(1)) if m.group(1).isdigit() else NUMBERS.index(m.group(1).lower()) + 1
            if not most < n <= 15 or not (m.group(2) or YEARS_ASKED.search(piece)) or OWN_YEARS.search(piece) or SOFT.search(piece):
                continue
            if optional is None:
                optional = _optional(body)
            if piece not in optional:
                most = n
    return most


def location_lock(title, body, places):
    """Words saying that only people in other countries can apply."""
    m = LOCKED_TITLE.search(title)
    if m and not _in_places(places, title):
        return m.group(0).strip(" -(")
    for piece in _pieces(body):
        m = LOCKED.search(piece)
        if m and not _in_places(places, piece) and not WORLD.search(piece) and not re.search(r"\b(?:compensation|salary|pay range|benefits) for\b", piece, re.I):
            return m.group(0).strip()[:90]
    return None


REMOTE_SITES = re.compile(r"himalayas|we work remotely|remote|remowork|work from anywhere|jobicy|working nomads", re.I)
NOT_REMOTE = re.compile(r"\b(?:hybrid|on-?site|office[- ]based|in[- ]office|in[- ]person|(?:not|no|isn't) (?:a |an )?(?:fully )?remote|no remote)\b", re.I)
REMOTE = re.compile(r"\b(?:remote|remotely|home[- ]based|work(?:ing)? from (?:home|anywhere)|wfh|telecommute)\b", re.I)
REMOTE_ROLE = re.compile(r"\b(?:(?:fully|100%|completely|entirely) remote|remote[- ](?:first|only|role|position|job|work|opportunity|contract)|(?:is|are) (?:a |an )?remote"
                         r"|work(?:ing)? (?:remotely|from (?:home|anywhere))|home[- ]based)\b", re.I)


def is_remote(job):
    """True when the job can be done from another country, as far as the post says."""
    head = f"{job.get('title') or ''}\n{job.get('location') or ''}\n{job.get('location_full') or ''}"
    if NOT_REMOTE.search(head):
        return False
    body = str(job.get("description") or "")[:20000]
    return bool(REMOTE.search(head) or REMOTE_SITES.search(str(job.get("source") or "")) or (REMOTE_ROLE.search(body) and not NOT_REMOTE.search(body)))


def score_job(job, profile):
    prefs = profile.get("preferences") or {}
    title, body = str(job.get("title") or ""), str(job.get("description") or "")[:60000]
    job = {**job, "title": title, "description": body}
    text = title + "\n" + body
    points, reasons, blocked, limit = 10, [], False, 100

    def add(n, why):
        nonlocal points
        points += n
        reasons.append({"points": n, "text": why})

    match = skills.compare(job, profile)
    have, close = match["matched"], match["related"]

    tools = [m for m in have if m["skill"].lower() not in LANGUAGES or has_term(m["skill"], title)]

    # the kind of work
    roles, wanted = role_of(title), wanted_roles(prefs)
    fields = {skills.category(m["skill"]) for m in have + close + match["missing"]}
    if roles == ["networking"] and body and "Networking & telecom" not in fields:
        roles = []  # a network of partners or clinics
    off = bool(roles and wanted and not wanted & set(roles))
    near = bool(TECHNICAL & set(roles) and TECHNICAL & wanted)
    full = next((t for t in prefs.get("titles", []) if has_term(t, title)), None)
    word = next((k for k in prefs.get("keywords", []) if has_term(k, title)), None)
    if off and not near:
        add(-20, f"This is {roles[0]} work, not what you're looking for")
        limit = 40
    elif full:
        add(36, f"Title matches “{full}”")
    elif word:
        add(24, f"Title mentions “{word}”")
    elif wanted & set(roles):
        add(18, f"It's {next(r for r in roles if r in wanted)} work, like the jobs you want")
    elif near:
        add(12, f"It's {roles[0]} work, close to the jobs you want")
    elif wanted:
        limit = 55 if tools else 40

    # skills
    if have or close:
        value = sum(6 if m["level"] == "required" else 4 for m in tools) + 2 * (len(have) - len(tools)) + 2 * len(close)
        names = [m["skill"] for m in have] or [m["skill"] for m in close]
        add(min(26, value), "Your skills in the post: " + ", ".join(names[:8]))
    else:
        reasons.append({"points": 0, "text": "None of your skills are named in the post"})
    if not tools and not close and profile.get("skills"):
        limit = min(limit, 65)  # a title alone isn't a strong match
    lacking = [m["skill"] for m in match["missing"] if m["level"] == "required"]
    if len(lacking) >= 4 and len(tools) < 2 and not full:
        add(-8, "Asks for several things you don't list: " + ", ".join(lacking[:5]))

    # terms
    kind = str(job.get("job_type") or "")
    kinds = re.sub(r"[-_ ]", "", kind.lower())
    wants_part = any("part" in t.lower() for t in prefs.get("job_types", []))
    asked = next((t for t in prefs.get("job_types", []) if re.sub(r"[-_ ]", "", t.lower()) in kinds), None)
    if asked:
        add(12, f"It's {asked}, which you asked for")
    elif re.search(r"part[- ]time", title, re.I) and wants_part:
        add(12, "The title says part-time, which you asked for")
    elif "fulltime" in kinds and prefs.get("job_types"):
        add(-5, "It's full-time")
    if "fulltime" not in kinds and wants_part and re.search(r"full[- ]time", body[:3000], re.I) and not re.search(r"part[- ]time", text, re.I):
        add(-5, "The text says full-time")

    # who can apply
    needs = needed_language(title, body, {x.get("name", "").lower() for x in profile.get("languages", [])})
    if needs:
        add(-35, f"Wants a {needs.title()} speaker. That isn't in your languages")
        limit = min(limit, 30)
    country, city = profile.get("country") or "", profile.get("city") or ""
    elsewhere = prefs.get("elsewhere", True)  # also wants remote jobs meant for other countries, below the ones open to them
    fit = location_fit(job.get("location_full") or job.get("location"), prefs, country, city)
    if fit == "open":
        add(12, f"Open to where you live ({job.get('location') or 'listed location'})")
    elif fit == "closed" and elsewhere and is_remote(job):
        add(-15, f"Remote, but listed for {job.get('location')}. You can still apply")
    elif fit == "closed":
        blocked = True
        reasons.append({"points": 0, "text": f"Limited to {job.get('location')}. That doesn't include you"})
    else:
        reasons.append({"points": 0, "text": "Doesn't say which countries it accepts. Check before applying"})
    lock = location_lock(title, body, places_of(country, prefs.get("regions") or [], city)) if fit != "closed" else None
    if lock:
        # Without the “open to where you live” points this ranks like a job listed for another country.
        add(-27 if fit == "open" else -15, f"The text hints at a location limit: “{lock}”")
        limit = limit if elsewhere else min(limit, 60)

    # level
    have_years = float(profile.get("years_experience") or 0)
    any_level = BEGINNER.search(text)
    # Someone looking for “Account Manager” jobs isn't put off by the word manager.
    rest = re.sub(re.escape(full), " ", title, flags=re.I) if full else title
    if SENIOR.search(rest) and not ANY_LEVEL.search(title):
        if have_years < 5:
            add(-30, "Senior or lead title")
            limit = min(limit, 50)
    elif JUNIOR.search(title):
        if have_years < 3:
            add(14, "Junior or internship level")
    elif any_level and have_years < 3:
        add(10, f"Open to beginners: “{any_level.group(0).strip()}”")
    needed = needed_years(body)
    if needed >= 2 and needed > have_years + 1:
        add(-18 if needed >= 4 else -10, f"Asks for {needed} years of experience")
        if needed > have_years + 4:
            limit = min(limit, 65)

    bad = next((w for w in prefs.get("exclude", []) if has_term(w, text)), None)
    if bad:
        blocked = True
        reasons.append({"points": 0, "text": f"Contains “{bad}”, which you excluded"})

    total = max(0, min(100, points))
    if total > limit:
        reasons.append({"points": limit - total, "text": f"Kept at {limit} or below because of the points above"})
        total = limit
    return (min(total, 15) if blocked else total), reasons, blocked


# ---------- drafting ----------

TECH = """Python Java JavaScript TypeScript C C++ C# Go Rust Ruby PHP Swift Kotlin Scala MATLAB VHDL Verilog SQL Bash PowerShell
React Vue Angular Node.js Django Flask FastAPI Laravel Rails Spring WordPress HTML CSS Docker Kubernetes Terraform Ansible
AWS Azure GCP Linux PostgreSQL MySQL MongoDB Redis Kafka Jenkins Git GitHub GitLab TensorFlow PyTorch scikit-learn
MediaPipe OpenCV ESP32 STM32 Arduino FreeRTOS ESP-IDF Zephyr FPGA LoRa MQTT Modbus BGP OSPF MPLS VLAN VPN VoIP SIP
CCNA CCNP Cisco Juniper Wireshark Splunk Salesforce HubSpot Figma Photoshop Tableau Excel Agile Scrum""".split()
# Short names that are also ordinary words or letters would raise false alarms.
AMBIGUOUS = {"C", "Go", "Excel", "Swift", "Rust", "Spring", "Rails", "Agile"}


def facts_blob(profile):
    parts = [profile.get(k, "") for k in ("headline", "intro", "summary", "availability", "city", "country")]
    parts += profile.get("skills", [])
    for group in ("education", "experience", "projects", "languages"):
        for item in profile.get(group, []):
            for v in item.values():
                parts += v if isinstance(v, list) else [v]
    return "\n".join(str(p) for p in parts)


# Known under a broader name in skills.py, but products, practices or job titles of their own: whoever has only used Zabbix hasn't used Nagios.
# These count only when the profile names them. The broader name ("network monitoring") may still be said of them.
OWN_THING = set("""nagios;zabbix;prtg;solarwinds;ipsec;wireguard;openvpn;fortinet;fortigate;palo alto networks;pfsense;freepbx;freeswitch;3cx;volte;gpon;ftth;lorawan;
yocto;buildroot;embedded c++;esp8266;esp-idf;systemverilog;ros2;swiftui;rstudio;spring boot;springboot;angularjs;sveltekit;scrapy;beautifulsoup;yolov5;yolov8;looker studio;pyspark;
eks;gke;aks;ubuntu;debian;rhel;red hat enterprise linux;centos;vsphere;esxi;aws lambda;elasticsearch;kibana;logstash;istio;firestore;pl/sql;microsoft entra;entra id;azure ad;azure active directory;
memoq;trados;sdl trados;memsource;pki;object detection;image processing;tdd;test-driven development;system design;distributed systems;equity research;valuation;cold calling;photo editing;
2d animation;3d animation;enterprise sales;saas sales;b2b saas sales;people management;team management;internal audit""".replace("\n", "").split(";"))
# And these don't prove the name they are filed under either.
OTHER_THING = set("esp8266;embedded c++;angularjs;elasticsearch;kibana;logstash;microsoft entra;entra id;azure ad;azure active directory;photo editing;system design;distributed systems;equity research;valuation;looker studio".split(";"))
PERSON = re.compile(r"(?:engineer|developer|administrator|sysadmin|dba|manager|master|analyst|scientist|designer|writer|editor|translator|interpreter|proofreader|accountant|bookkeeper|executive|partner|bp)$", re.I)
# What a tool is made of has been used by whoever used the tool. Other names in TECH are products: one never stands for another.
WITHIN = {"JavaScript", "Python", "PHP", "Ruby", "Java", "SQL", "CSS", "C", "Git"}
FIXED = re.compile(r"\b(?:fix(?:e[ds]|ing)?|repair\w*|diagnos\w*|debug\w*) (?!price|term|rate|asset|income|line|cost)\w", re.I)
NETWORK = re.compile(r"\b(?:network\w*|routers?|switches|wi-?fi|lan|modems?)\b", re.I)
LISTED = re.compile(r"(?:^\s*(?:skills|tools): |built with: )(.*?)\.?$", re.I | re.M)
LINK = re.compile(r"\S*(?:://|www\.|@)\S*")

_squash = lambda s: re.sub(r"[^a-z0-9+#]", "", s.lower())


def _mentions(text):
    """[(skill, the words used for it)]"""
    return [(name, words) for name, _, words in skills._scan_skills(text)]


@lru_cache(maxsize=256)
def _known(source):
    """(the spellings a source uses, the skills those are, what these demonstrate)."""
    said = _mentions(source)
    whole = [x for m in LISTED.finditer(source) for x in m[1].split(",")] + source.splitlines()
    pieces = [(x.strip(), True) for x in whole] + [(x.strip(), x.strip()[:1].isupper()) for x in re.split(r"[:,;|/\n]", source)]
    for piece, sure in pieces:
        # "word" or "access" in a sentence isn't a program. As an entry of its own, or with a capital, it is.
        if piece and len(piece) <= 60 and (sure or piece.lower() not in skills.RULES):
            name = "Node.js" if piece in ("Node", "node") and sure else skills.canonical(piece)
            if name in skills._category:
                said.append((name, piece))
    if re.search(r"\bNode (?:backend|server|api|app|service)s?\b", source):
        said.append(("Node.js", "Node"))
    names = {name for name, alias in said if alias.lower() not in OTHER_THING}
    if FIXED.search(source):
        names.add("Troubleshooting")
    return {_squash(alias) for _, alias in said}, names, set().union(*(skills.related(n) for n in names)) if names else set()


def backed(name, alias, source):
    """Whether a source shows this skill under any of its names. A related tool doesn't count."""
    low, (spelled, names, shown) = alias.lower(), _known(source)
    if _squash(alias) in spelled:
        return True
    if (low in skills.RULES and name not in TECH) or name in AMBIGUOUS:  # also ordinary words: "I go to university" doesn't show Go
        if len(alias) > 2 and re.search(r"(?<!\w)" + re.escape(alias) + r"(?!\w)", source):
            return True
    elif has_term(alias, source):
        return True
    if PERSON.search(alias):  # a job title: "network and embedded engineer" holds "network engineer", knowing networks doesn't
        return re.search(r"(?<!\w)" + r"(?:\W+\w+){0,3}?\W+".join(re.escape(w) for w in low.split()) + r"(?!\w)", source, re.I) is not None
    if low in OWN_THING:
        return False
    return name in names or (name in shown and (name in WITHIN or not any(skills.canonical(t) == name for t in TECH)))


# "I haven't used Angular yet." is no claim. Only this plain form, as a whole clause: "there is no project where I haven't used it" is one.
UNUSED = re.compile(r"(?:(?<=[.;:!?\n] )|(?<=\n)|(?<=, )|^)(?:(?:but|and|though|although|while) )?I(?: have not|'ve not| haven't| have never|'ve never)(?: yet)? (?:used|worked with|tried|learned|learnt) "
                    r"([^.,;:!?\n]{1,60}?|[^,;:!?\s]{1,30}?)(?: yet| before| so far)?(?=\.?\s*$|\.\s|[;!\n]|,? but\b|, (?:and|so)\b)", re.I | re.M)


def _without_gaps(text):
    known = lambda x: skills.canonical(x) in skills._category
    return UNUSED.sub(lambda m: " " if all(known(x) for x in re.split(r" or ", m[1])) else m[0], text.replace("’", "'"))


# Years: said outright in the profile, or counted from the dates of the work they are about.
YEAR_WORDS = {w: i for i, w in enumerate(NUMBERS, 1)}
SPAN = re.compile(r"\b(?:(?P<more>over|more than) )?(?P<said>(?P<n>\d+(?:\.\d+)?|" + "|".join(NUMBERS) + r")(?:\+| plus)?[ -]?(?:years?|yrs?)|(?:a )?decades?)(?!\w)", re.I)
CLAUSE = re.compile(r"[.;:!?]+(?=\s|$)|,\s|\n|\s[-–—]\s")
PLAIN = set("""a an the i i've i'm my me have has had been be am was with of for in as at to on and or over more than plus about total now already experience experienced work worked working spent spend
year years yr yrs hands-on also which that this where it is by from during across using use used doing bring having""".split())
MONTHS = {m: i for i, names in enumerate("jan;feb fév;mar;apr avr;may mai;jun juin;jul juil;aug aoû;sep;oct;nov;dec déc".split(";"), 1) for m in names.split()}
DATE = re.compile(r"(?:\b(?P<name>" + "|".join(sorted(MONTHS, key=len, reverse=True)) + r")[a-zûéè]*\.? |\b(?P<before>0?[1-9]|1[0-2])[/.])?(?<!\d)(?P<year>(?:19|20)\d\d)(?:-(?P<after>0[1-9]|1[0-2]))?(?!\d)", re.I)
STILL = re.compile(r"\b(?:present|now|current(?:ly)?|today|ongoing|since|aujourd'hui|présent|heute)\b", re.I)


def _months(dates):
    """The months that dates such as "March 2021 - April 2024" cover. Empty when they can't be read for sure."""
    found, today = list(DATE.finditer(str(dates or ""))), date.today()
    ends = [(int(m["year"]) * 12, MONTHS.get((m["name"] or "").lower()) or int(m["before"] or m["after"] or 0)) for m in found]
    if len(ends) == 1 and STILL.search(str(dates)):
        ends.append((today.year * 12, today.month))
    if len(ends) != 2:
        return set()
    (first, a), (last, b) = ends
    return set(range(first + max(a, 1), min(last + (b + 1 if b else 1), today.year * 12 + today.month + 1)))


def _years(m):
    word = (m["n"] or "10").lower()
    return YEAR_WORDS.get(word) or float(word)


def _about(clause, source):
    """Whether a source covers everything a clause about years names: "3 years of React" needs React, not just any work."""
    for name, alias in _mentions(clause):
        if not backed(name, alias, source):
            return False
        clause = clause.replace(alias, " ")
    words = [w for w in re.findall(r"[^\W\d_][\w+#'-]*", clause.lower()) if w not in PLAIN and w not in YEAR_WORDS]
    return all(re.search(r"(?<!\w)" + re.escape(re.sub(r"(?:ment|ing|ed|es|s|ers?|ors?)$", "", w) if len(w) > 5 else w), source, re.I) for w in words)


def _unshown_years(text, source, profile):
    """(year counts that nothing backs up, the text without any year counts)."""
    if not SPAN.search(text):
        return [], text
    work = [("\n".join(str(x) for v in e.values() for x in (v if isinstance(v, list) else [v])), _months(e.get("dates"))) for e in profile.get("experience", [])]
    said = [(line, _years(m)) for line in source.splitlines() for m in SPAN.finditer(line)]
    if profile.get("years_experience"):
        said.append((" ".join([profile.get("headline") or ""] + [e.get("title") or "" for e in profile.get("experience", [])]), float(profile["years_experience"])))
    plain = lambda s: " " + " ".join(re.findall(r"[^\s.,;:!?()]+", s.lower())) + " "
    flat, out = plain(source), []
    for clause in CLAUSE.split(text):
        for m in SPAN.finditer(clause):
            rest, need = clause.replace(m[0], " "), _years(m)
            enough = lambda have: have > need if m["more"] else have >= need
            months = set().union(*(span for about, span in work if span and _about(rest, about)))
            if plain(clause) not in flat and not enough(len(months) / 12) and not any(enough(n) and _about(rest, line) for line, n in said):
                out.append(m["said"])
    return out, re.sub(r" {2,}", " ", SPAN.sub(" ", text))


# An employer or a tool that the person claims by name. The post may name it, the profile has to.
NAME = r"[A-Z][\w+#&-]*"
EMPLOYER = re.compile(rf"\b(?:worked|employed|interned|volunteered|freelanced|my (?:\w+ )?(?:job|role|position|internship))(?: [\w-]+){{0,6}}? (?:at|for|by) (?:the )?({NAME}(?: {NAME})*)")
USED = re.compile(r"\bI(?:'ve| have)?(?: (?:also|already|often|daily|really|personally|recently))? (used?|know|worked with|work with|mastered|ran|run|configured|administered|deployed|maintained|supported)\b"
                  r"((?:(?!\b(?:you|your|I'd|would|want|like to|this (?:role|job)|the (?:role|job|post))\b)(?:[^.;!?\n]|\.(?=\w)))*)")


def _claimed_names(text, source, job):
    out, company = [], job.get("company") or ""
    for m in EMPLOYER.finditer(text):
        if not text[:m.start()].endswith("be ") and not all(has_term(w, source) for w in m[1].split()):
            out.append(m[1])
    for m in USED.finditer(text):
        for w in re.findall(rf"(?<![\w.]){NAME}", m[2]):
            if w.lower() in skills.RULES and skills.category(w) != "Languages":  # Go and Rust aren't always seen as tools. After "I use" they are
                out += [] if backed(skills.canonical(w), w, source) else [w]
            elif w != "I" and not has_term(w, source) and (has_term(w, job.get("description") or "") or (m[1] != "know" and has_term(w, company))):
                out.append(w)
    return out


def review(text, source, job, profile):
    """(what a text claims that the source doesn't back up, the text without what was settled here). Both the letters and the AI's texts go through this."""
    text = _without_gaps(re.sub(r"[ \t]+", " ", LINK.sub(" ", text)))  # a link to github.com isn't a claim
    years, text = _unshown_years(text, source, profile)
    body = text
    for name in (job.get("title"), job.get("company")):
        if name:
            body = re.sub(r"(?<!\w)" + re.escape(name) + r"(?!\w)", " ", body, flags=re.I)
    found, fine = {}, []
    for name, alias in _mentions(body) + [(skills.canonical(t), t) for t in TECH if t not in AMBIGUOUS and has_term(t, body)]:
        ok = backed(name, alias, source)
        if ok and name == "Troubleshooting" and re.search(r"\bnetwork " + re.escape(alias), body, re.I):
            ok = bool(NETWORK.search(source))
        if ok:
            fine.append(alias)
        elif not any(alias.lower() in x.lower() for x in found.get(name, [])):
            found.setdefault(name, []).append(alias)
    for alias in sorted(set(fine), key=len, reverse=True):
        cut = re.compile(r"(?<![\w+#])" + re.escape(alias) + r"(?![\w+#])")
        text, body = cut.sub(" ", text), cut.sub(" ", body)
    out = [a for aliases in found.values() for a in aliases] + years
    out += [n for n in _claimed_names(text, source, job) if not any(has_term(n, x) for x in out)]
    return list(dict.fromkeys(out)), body


def unsupported_claims(text, profile, job):
    """Tools, employers and years of experience that a letter mentions but the profile doesn't back up. Nothing is sent by itself while there are any."""
    found = review(text, facts_blob(profile), job, profile)[0]
    # Everyday words such as "troubleshooting" are the person's own to judge. Names aren't.
    return [x for x in found if re.search(r"[A-Z0-9]", x) or SPAN.fullmatch(x) or skills.canonical(x) in {skills.canonical(t) for t in TECH}]


def _join(items):
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _plain(skill, profile):
    """“Networking” reads as “networking” mid-sentence. Names like Python or Arabic keep their capital."""
    names = {t.lower() for t in TECH} | {x.get("name", "").lower() for x in profile.get("languages", [])}
    return skill.lower() if skill == skill.capitalize() and skill.lower() not in names else skill


def _sentence(text):
    text = text.strip()
    return text if not text or text[-1] in ".!?" else text + "."


def _in_post(skill, text):
    """The post's own word for a skill of the person's, or "": JavaScript for JS."""
    if has_term(skill, text):
        return skill
    word = next((alias for name, alias in _post_mentions(text) if name == skills.canonical(skill) and backed(name, alias, skill)), "")
    return word.lower() if " " in word and word.istitle() and skill == skill.capitalize() else word  # "Customer Support", mid-sentence


@lru_cache(maxsize=16)
def _post_mentions(text):
    return _mentions(text)


def evidence(job, profile):
    """Projects and past work, closest to the job first: (overlap, name, summary)."""
    text = job.get("title", "") + "\n" + job.get("description", "")
    items = [(p.get("name", ""), p.get("summary", ""), p.get("skills", [])) for p in profile.get("projects", [])]
    items += [(e.get("title", ""), " ".join(_sentence(b) for b in e.get("bullets", [])), e.get("skills", []))
              for e in profile.get("experience", [])]
    scored = [(sum(bool(_in_post(k, text)) + bool(_in_post(k, job.get("title", ""))) for k in tools), name, summary)
              for name, summary, tools in items if name and summary]
    return sorted(scored, key=lambda x: x[0], reverse=True)


def write_letter(job, profile):
    company = job.get("company")
    text = job.get("title", "") + "\n" + job.get("description", "")
    parts = [f"Hi {company} team," if company else "Hi,"]
    opening = f"I'm applying for the {job.get('title') or 'open'} role."
    if profile.get("intro"):
        opening += " " + _sentence(profile["intro"])
    parts.append(opening)
    items = evidence(job, profile)
    if items:
        lead = "The closest thing I've done to this" if items[0][0] else "One thing I've done recently"
        parts.append(f"{lead}: {items[0][1]}. {_sentence(items[0][2])}")
        for n, (overlap, name, summary) in enumerate(items[1:3]):
            if overlap:
                parts.append(f"{'I also did this' if n else 'Also relevant'}: {name}. {_sentence(summary)}")
    used = list(dict.fromkeys(filter(None, (_in_post(s, text) for s in profile.get("skills", [])))))[:8]
    if used:
        parts.append(f"From your post, I've already worked with {_join([_plain(s, profile) for s in used])}.")
    if profile.get("availability"):
        parts.append(_sentence(profile["availability"]))
    links = [v for v in (profile.get("github"), profile.get("website"), profile.get("linkedin")) if v]
    if links:
        parts.append("My work: " + ", ".join(links[:2]))
    parts.append(profile.get("full_name", ""))
    return "\n\n".join(p for p in parts if p)


# ---------- form filling ----------

# Never filled, whatever the answer bank holds.
NEVER = re.compile(r"password|passcode|captcha|card number|\bcvv\b|\biban\b|social security|\bssn\b|passport|national id|"
                   r"\bi agree\b|\bconsent\b|terms (of|and)|privacy (policy|notice)", re.I)

DIRECT = [
    (r"^(legal |your )?(first|given)[ _-]?name", "first_name"),
    (r"^(legal |your )?(last|family)[ _-]?name|^surname", "last_name"),
    (r"^(your |full |legal |candidate )*name\W*$", "full_name"),
    (r"^(your |primary |contact )?e-?mail( address)?\W*$", "email"),
    (r"^(your |mobile |cell |contact )*(phone|mobile|telephone)( number)?\W*$", "phone"),
    (r"linked-?in", "linkedin"),
    (r"git-?hub", "github"),
    (r"^(personal )?(website|portfolio)|^portfolio", "website"),
    (r"^(current )?city\W*$", "city"),
    (r"^country( of residence)?\W*$|^which country (do you|are you)", "country"),
    (r"^(current )?location\W*( \(city\))?\W*$|^where are you (based|located)", "location"),
    (r"^(cover letter|covering letter|motivation letter)|^message to (the )?(hiring|recruit)", "letter"),
]
STOP = set("a an the you your are is do does have has to of for in on at and or with this that we our will would can be any please what how if".split())


def _words(text):
    return {w for w in re.findall(r"[a-z0-9+#]+", (text or "").lower()) if w not in STOP}


def best_answer(label, answers):
    words, best, top = _words(label), None, 0
    for a in answers:
        other = _words(a["question"])
        if not a.get("answer") or not words or not other:
            continue
        sim = len(words & other) / len(words | other)
        if sim > top:
            best, top = a, sim
    return best if top >= 0.6 else None


def _option(value, options):
    v = value.strip().lower()
    for o in options:
        if o.strip().lower() == v:
            return o
    if v in ("yes", "no"):
        starts = [o for o in options if re.match(v + r"\b", o.strip().lower())]
        return starts[0] if len(starts) == 1 else None
    near = [o for o in options if has_term(value, o)]
    return near[0] if len(near) == 1 else None


def match_fields(fields, profile, answers, letter=""):
    """Returns (values by field id, questions with no saved answer)."""
    data = dict(profile)
    data["letter"] = letter
    data["location"] = ", ".join(x for x in (profile.get("city"), profile.get("country")) if x)
    filled, unknown = {}, []
    for f in fields:
        label = re.sub(r"\s+", " ", (f.get("label") or "")).replace("*", "").strip()
        label = re.sub(r"\s*\((required|optional)\)\s*$", "", label, flags=re.I)
        if not label or NEVER.search(label) or f.get("type") in ("password", "file", "checkbox", "hidden"):
            continue
        key = next((k for pattern, k in DIRECT if re.search(pattern, label, re.I)), None)
        if key in ("linkedin", "github") and (len(label) > 100 or re.search(r"\b(how|experience|familiar|copilot|actions|used?)\b", label, re.I)):  # a question that only mentions the site
            key = None
        value = data.get(key, "") if key else ""
        if not key:
            answer = best_answer(label, answers)
            value = answer["answer"] if answer else ""
        if value and f.get("options"):
            value = _option(value, f["options"])
        if value:
            filled[f["id"]] = value
        elif key not in ("letter", "website") and len(_words(label)) >= 2:
            unknown.append({"question": label[:300], "options": (f.get("options") or [])[:30]})
    return filled, unknown
