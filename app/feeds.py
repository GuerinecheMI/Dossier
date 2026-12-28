"""More public job sites. Each parser takes raw data and returns plain dicts, like the ones in sources.py."""
import html
import json
import re
import urllib.parse

from .reader import gather, get, job, names, places, read_xml, remote

ENCODED = "{http://purl.org/rss/1.0/modules/content/}encoded"
FRESH = 60  # days. Sites that keep old posts for years only give the newer ones


def text(item, name):
    return (item.findtext(name) or "").strip()


# ---------- general remote sites ----------


def parse_remowork(raw):
    out = []
    for item in read_xml(raw).iter("item"):
        title, at, company = (item.findtext("title") or "").rpartition(" at ")
        if not at:
            title, company = company, ""
        body = item.findtext("description") or ""
        where = re.search(r"<b>Where:</b>\s*(.*?)\s*(?:<br|</p>)", body, re.S)
        where = where.group(1) if where else ""
        if where == "Remote, anywhere":
            shown = full = where
        else:
            shown, full = places(where.split(","))
        out.append(job("RemoWork", title, company, item.findtext("link") or item.findtext("guid"), shown, "",
                       item.findtext("pubDate"), body, full))
    return out


# Only the plain addresses: RemoWork's robots.txt asks programs not to use ones with “?”.
REMOWORK = ("", "/ai-and-data-training", "/engineering-and-development", "/customer-support-and-success", "/translation-and-localization")


def parse_4dayweek(raw):
    out = []
    for j in json.loads(raw).get("data") or []:
        shown, full = places([(x or {}).get("country") or (x or {}).get("continent") or ""
                              for x in j.get("locations") or []])
        if j.get("work_arrangement") == "remote" and full:
            shown, full = remote(shown), remote(full)
        out.append(job("4 day week", j.get("title"), (j.get("company") or {}).get("name"), j.get("url"), shown,
                       ", ".join(k.replace("_", "-") for k in (j.get("schedule_type"), j.get("contract_type")) if k),
                       j.get("posted_at"), j.get("description"), full, (j.get("company") or {}).get("logo_url")))
    return out


def fetch_4dayweek(want):
    """Jobs your country can take come first, then the newest from anywhere."""
    base = "https://4dayweek.io/api/v2/jobs?work_arrangement=remote&limit=100&page={}"
    asks = ["&" + urllib.parse.urlencode({"country": want["country"]})] if want.get("country") else []
    return gather([(base.format(page) + ask, parse_4dayweek) for ask in asks + [""] for page in (1, 2)], FRESH)


def parse_remotefirst(raw):
    """Remote First Jobs. Credit it and link to its page; jobs may be shown elsewhere, but not sent to other job boards."""
    out = []
    for j in json.loads(raw).get("jobs") or []:
        shown, full = places(j.get("locations") or [])
        out.append(job("Remote First Jobs", j.get("title"), j.get("company_name"), j.get("url"), shown, "",
                       j.get("published_at"), j.get("description"), full, j.get("company_logo")))
    return out


def parse_arbeitnow(raw):
    """Mostly jobs in German offices, so only the remote ones are kept."""
    return [job("Arbeitnow", j.get("title"), j.get("company_name"), j.get("url"), remote(j.get("location")),
                ", ".join(j.get("job_types") or []), j.get("created_at"), j.get("description"))
            for j in json.loads(raw).get("data") or [] if j.get("remote")]


def parse_internships(raw):
    """github.com/vanshb03 internship list (MIT licence). Titles and links only."""
    return [job("Internship list", j.get("title"), j.get("company_name"), j.get("url"), ", ".join(j.get("locations") or []),
                "Internship", j.get("date_posted"), "") for j in json.loads(raw)
            if j.get("active") and j.get("is_visible") and any("remote" in x.lower() for x in j.get("locations") or [])]


def parse_workingnomads(raw):
    out = []
    for j in json.loads(raw):
        tags = j.get("tags") or ""
        tags = tags if isinstance(tags, str) else ", ".join(names(tags))
        out.append(job("Working Nomads", j.get("title"), j.get("company_name"), j.get("url"), j.get("location"), "",
                       j.get("pub_date"), (j.get("description") or "") + (f"<p>Tags: {tags}</p>" if tags else "")))
    return out


def parse_rwfa(raw):
    """Real Work From Anywhere. The feed names no location, so it stays empty."""
    out = []
    for item in read_xml(raw).iter("item"):
        title, company = item.findtext("title") or "", (item.findtext("author") or "").strip()
        if company and title.endswith(" at " + company):
            title = title[:-len(company) - 4]
        elif not company:
            head, at, tail = title.rpartition(" at ")
            title, company = (head, tail) if at else (title, "")
        out.append(job("Real Work From Anywhere", title, company, item.findtext("link") or item.findtext("guid"),
                       "", "", item.findtext("pubDate"), item.findtext("description")))
    return out


def parse_remoteyeah(raw):
    out = []
    for item in read_xml(raw).iter("item"):
        def tag(name):
            return (item.findtext(name) or "").strip()
        company = tag("company")
        title = re.sub(r"^Remote\s+", "", tag("title"))
        if company and title.endswith(" at " + company):
            title = title[:-len(company) - 4]
        kind = re.search(r"<li>Employments: (.*?)</li>", tag("description"))
        shown, full = places(tag("location").split(","))
        out.append(job("RemoteYeah", title, company, tag("link"), shown, kind.group(1) if kind else "",
                       tag("pubDate"), tag("description"), full))
    return out


# ---------- technical and creative sites ----------


def parse_python_org(raw):
    out = []
    for item in read_xml(raw).iter("item"):
        title, body = text(item, "title"), text(item, "description")
        head, _, company = title.rpartition(", ")
        if re.fullmatch(r"(?i)(inc|llc|ltd|gmbh|co)\.?", company):
            head, _, rest = head.rpartition(", ")
            company = f"{rest}, {company}"
        if not head:
            head, company = title, ""
        first = body.split("\n", 1)[0].strip()
        parts = [] if first.startswith("<") else list(dict.fromkeys(p.strip() for p in first.split(",") if p.strip()))
        if len({p.lower() for p in parts}) == 1:
            parts = parts[:1]
        out.append(job("Python.org", head, company, text(item, "link"), ", ".join(parts), "", "", body))  # feed has no dates
    return out


def parse_fossjobs(raw):
    out = []
    for item in read_xml(raw).iter("item"):
        title, body = text(item, "title"), text(item, "description")
        kind = re.match(r"\[([^\]]+)\]\s*", title)
        title = title[kind.end():] if kind else title
        role, _, company = html.unescape(title).rpartition(" at ")
        if not role:
            role, company = company, ""
        m = re.search(r"<strong>Location:</strong>\s*([^<]*)", body)
        where = m.group(1).strip() if m else ""
        if len(where) > 60:
            where = ""  # a sentence, not a place
        out.append(job("FOSS Jobs", role, company, text(item, "link"), clear(where), kind.group(1) if kind else "",
                       text(item, "pubDate"), body))
    return out


def parse_workwithindies(raw):
    out = []
    for item in read_xml(raw).iter("item"):
        m = re.match(r"(.+?) is hiring (?:an? )?(.+?) to work from (.+)", text(item, "title"))
        company, role, where = [g.strip() for g in m.groups()] if m else ("", text(item, "title"), "")
        where = where.replace("\xa0", " ")
        if re.search(r"(?i)\bor remote\b|±", where) and not re.search(r"\bUK\b|\bUS\b", where):
            where = ""  # a time zone or "City or remote" does not limit the country
        body = text(item, ENCODED) or text(item, "description")
        kinds = re.findall(r"\[(Full Time|Part Time|Contract|Freelance|Intern)\]", text(item, "description") + body)
        out.append(job("Work With Indies", role, company, text(item, "link"), where, ", ".join(dict.fromkeys(kinds)),
                       text(item, "pubDate"), body))
    return out


def parse_cryptocurrencyjobs(raw):
    out = []
    for item in read_xml(raw).iter("item"):
        title, body = text(item, "title"), text(item, "description")
        role, _, company = title.rpartition(" at ")
        if not role:
            role, company = company, ""
        kind = re.search(r"This is an? ([\w -]+?) position", body)
        region = re.search(r"\((Americas|US|USA|Europe|EU|EMEA|APAC|Asia|LATAM|UK)\)", role)
        away = re.search(r"done remotely anywhere in (?:the )?(.+?)(?: or on-site.*)?\.", body)
        based = re.search(r"position that is based in (.+?)\.", body)
        if region:
            where = region.group(1)  # the title's own limit beats the generated sentence
        elif "no geographical restrictions" in body:
            where = "Worldwide"
        elif away:
            where = away.group(1)
        else:
            where = based.group(1) if based else ""
        words = kind.group(1) if kind else ""
        out.append(job("Cryptocurrency Jobs", role, company, text(item, "link"), where,
                       words.replace("full-time contract", "Contract"), text(item, "pubDate"), body))
    return out


def parse_builtwithdjango(raw):
    out = []
    for item in read_xml(raw).iter("item"):
        title, _, company = text(item, "title").rpartition(" at ")
        if not title:
            title, company = company, ""
        out.append(job("Built with Django", title, company, text(item, "link").replace("http://", "https://", 1), "", "",
                       text(item, "pubDate"), text(item, "description")))  # feed gives no location
    return out


def parse_golangprojects(raw):
    out = []
    for item in read_xml(raw).iter("item"):
        title, _, company = text(item, "title").rpartition(" @ ")
        if not title:
            title, company = company, ""
        body = text(item, "description")
        head = body.split(" - ", 1)[0].strip() if " - " in body[:80] else ""
        stated = re.search(r"(?m)^\s*REMOTE:\s*([^\n]{2,100})", body)
        where = stated.group(1) if stated else head
        out.append(job("Golang Projects", title, company, text(item, "link"), clear(where), "", text(item, "pubDate"), body))
    return out


def parse_wordpress_jobs(raw):
    return [job("WordPress Jobs", text(i, "title"), "", text(i, "link"), "",
                "Part-time" if re.search(r"(?i)part[- ]time", text(i, "title")) else "", text(i, "pubDate"),
                text(i, ENCODED) or text(i, "description")) for i in read_xml(raw).iter("item")]


# ---------- Algeria ----------

# Hiring notices in Arabic, mostly public sector. Excerpts only.
NOT_WILAYA = ("توظيف", "القطاع", "الوظيف", "مدونة", "مسابقات", "منوعات", "أخبار", "اخبار")


def parse_jobs4dz(raw):
    out = []
    for item in read_xml(raw).iter("item"):
        cats = [c.text or "" for c in item.findall("category")]
        wilayas = [c for c in cats if c and not any(w in c for w in NOT_WILAYA)]
        body = re.sub(r"(?s)<p>The post <a .*?</p>", "", item.findtext("description") or "")
        place = ", ".join(wilayas[:3] + ["Algeria"])
        out.append(job("Jobs4DZ", item.findtext("title"), "", item.findtext("link"), place, "",
                       item.findtext("pubDate"), body, ", ".join(wilayas + ["Algeria"])))
    return out


# ---------- Hacker News, “Who is hiring?” ----------

PLACE = re.compile(
    r"(?i:\b(worldwide|anywhere|global(ly)?|EMEA|MENA|APAC|LATAM|Americas?|Europe(an)?|Africa|Middle East|Asia|DACH|"
    r"Algeria|Egypt|Morocco|Tunisia|Nigeria|Kenya|South Africa|UAE|Dubai|Abu Dhabi|Saudi|Riyadh|Qatar|Israel|Turkey|"
    r"United States|United Kingdom|Canada|Mexico|Brazil|Argentina|Colombia|Germany|France|Spain|Portugal|Italy|"
    r"Netherlands|Belgium|Switzerland|Austria|Sweden|Norway|Denmark|Finland|Iceland|Ireland|Poland|Romania|Greece|"
    r"Cyprus|Lithuania|Estonia|Czech|Hungary|Bulgaria|Serbia|Ukraine|Armenia|India|China|Japan|Korea|Singapore|"
    r"Thailand|Vietnam|Philippines|Indonesia|Malaysia|Hong Kong|Taiwan|Australia|New Zealand|"
    r"London|Manchester|Cambridge|Edinburgh|Berlin|Munich|Hamburg|Frankfurt|Paris|Amsterdam|Utrecht|Brussels|Zurich|"
    r"Stockholm|Uppsala|Copenhagen|Oslo|Helsinki|Dublin|Lisbon|Madrid|Barcelona|Warsaw|Krakow|Athens|Milan|Vienna|Prague|"
    r"Tallinn|Tel Aviv|Bangalore|Bengaluru|Delhi|Tokyo|Bangkok|Sydney|Melbourne|Toronto|Vancouver|Montreal|Waterloo|Calgary|"
    r"San Francisco|Bay Area|New York|Brooklyn|Manhattan|Boston|Seattle|Austin|Dallas|Houston|Chicago|Atlanta|Miami|Denver|"
    r"Los Angeles|San Diego|San Jose|Palo Alto|Mountain View|San Mateo|Portland|Pittsburgh|Philadelphia|Washington|Dayton)\b)"
    r"|\b(US|USA|U\.S\.|UK|EU|SF|NYC|DC|CET|UTC|GMT)(?![A-Za-z])|, ?[A-Z]{2}\b")
WORK = re.compile(r"(?i)\b(remote|on-?site|hybrid|in[- ]office|in[- ]person)\b")
ZONE = re.compile(r"\b(CET|CEST|UTC|GMT)\b|(?i:time ?zones?|overlap)")
RESTRICTED = re.compile(r"\b(US|USA|U\.S\.|UK|EU)(?![A-Za-z])|(?i:\bonly\b|United States|Canada|India|Europe|Americas|LATAM|APAC)")
OPEN_WORDS = re.compile(r"(?i)\b(worldwide|global(ly)?|anywhere|EMEA|MENA|Africa)\b")
BARE = re.compile(r"(?i)^\W*((fully|100%)[ -]*)?remote([ -]*(first|friendly|possible|ok))?\W*$")


def clear(where):
    """Keep a location only when it really says where; anything ambiguous becomes empty (unknown)."""
    where = re.sub(r"\[[^\]]*\]?|(?i:\(\s*all remote\s*\)|\(see below\))", " ", where or "")
    where = re.sub(r"\s+", " ", re.sub(r"\(\s*\)", " ", where)).strip(" ,;/|.-–—")
    if not where or BARE.match(where):
        return where
    if re.search(r"(?i)\bremote\b", where):
        if ZONE.search(where) and not RESTRICTED.search(where) and not OPEN_WORDS.search(where):
            return ""  # "CET +-2h" includes Algeria; a time zone is not a country limit
        parts = [p for p in re.split(r"\s*(?:/|;|\||\bor\b|\bOR\b|\band\b|&|,\s*(?=(?i:remote)\b))\s*", where) if p.strip()]
        if len(parts) > 1 and any(BARE.match(p) for p in parts) and not OPEN_WORDS.search(where):
            return ""  # "Chicago / Remote": remote from where is not said
        if not PLACE.search(where) and not re.search(r"(?i)on-?site|hybrid|in[- ]office|in[- ]person", where):
            return ""
    return where


HN_ITEM = "https://news.ycombinator.com/item?id={}"
ROLE = re.compile(
    r"(?i)\b(engineers?|developers?|designers?|scientists?|managers?|analysts?|leads?|founder|head of|architects?|specialists?|"
    r"interns?|writers?|consultants?|administrators?|devops|sre|sysadmins?|technicians?|support|marketing|sales|product|"
    r"research(ers?)?|roles?|positions?|editors?|testers?|officer|cto|vpe?|full[- ]?stack|back[- ]?end|front[- ]?end|"
    r"programmers?|coder|hiring|recruiter|closer|setter)\b")
TYPES = (("Full-time", r"full[- ]?time"), ("Part-time", r"part[- ]?time"), ("Contract", r"contract(or)?\b|freelance|fractional"),
         ("Internship", r"\bintern(s|ship|ships)?\b"))
SKIP = re.compile(r"(?i)^\W*(location\s*:|seeking\b|contact\b|update\b|closed\b|applications? (are )?closed|hi\b|hello\b|re:)")
PAY = re.compile(r"[$€£₹¥]\s?\d|\b\d{2,3}\s?[kK]\b|\bequity\b|\bLPA\b|\bsalary\b")


def hn_plain(fragment):
    fragment = re.sub(r'<a href="([^"]*)"[^>]*>.*?</a>', r"\1", fragment or "")
    return html.unescape(re.sub(r"<[^>]+>", " ", fragment)).strip()


def hn_header(comment):
    """(company, role, location, job_type) from the first line, or None when it isn't a posting we can read."""
    line = re.sub(r"\s+", " ", hn_plain(re.split(r"<p>|<pre>", comment or "", maxsplit=1)[0]))
    if SKIP.match(line) or re.search(r"(?i)\[closed\]|no longer accepting", line[:200]):
        return None
    parts = [p.strip(" *") for p in line.split("|")]
    if len(parts) < 2:  # "Company – Role – Remote"
        parts = re.split(r"\s+[–—-]\s+", line)
        if len(parts) < 3 or not WORK.search(line) or len(line) > 200:
            return None
    parts = [p for p in parts if p]
    if len(parts) < 2:
        return None

    def name(value):
        value = re.sub(r"\(\s*(https?://|www\.)[^)]*\)|https?://\S+|\((YC [^)]*)\)", "", value)
        return value.strip(" *-–—:,")

    company, rest = name(parts[0]), parts[1:]
    if ROLE.search(company) and not re.search(r"(?i)\b(labs?|inc|llc|technologies|studio)\b", company):
        second = name(rest[0])  # "Role | Company | ..." is written backwards now and then
        if not second or len(second) > 40 or ROLE.search(second) or WORK.search(second) or PLACE.search(second):
            return None
        company, rest = second, [parts[0]] + rest[1:]
    if not company or len(company) > 80:
        return None

    roles, places, kinds = [], [], []
    for part in rest:
        short = part[:150].split("http")[0]
        for label, pattern in TYPES:
            if re.search(pattern, short, re.I) and label not in kinds:
                kinds.append(label)
        if re.fullmatch(r"(https?://|www\.)\S+|[\w-]+\.(com|io|ai|org|co|dev|net)(/\S*)?", part):
            continue
        work = WORK.search(part)
        if ROLE.search(short) and not (work and work.start() < 3) and not re.match(r"(?i)(full|part)[- ]?time\b", short):
            roles.append(short.strip())
            places += [p for p in re.findall(r"\(([^()]*)\)", short) if (WORK.search(p) or PLACE.search(p)) and not PAY.search(p)]
        elif len(part) <= 150 and (work or PLACE.search(part)):
            if PAY.search(part) and not work:
                continue
            places.append(re.sub(r"(?i)\b(full[- ]?time|part[- ]?time)\b|https?://\S+", "", part).strip(" ,;()/"
                                 if not part.rstrip().endswith(")") else " ,;/"))
    return company, " / ".join(roles[:2]) or "Open roles (see the post)", clear(", ".join(p for p in places if p)), ", ".join(kinds)


def parse_hn_hiring(raw, story_id=None):
    """Algolia search response for tags=comment,story_<id>. Replies to postings are ignored."""
    out = []
    for h in json.loads(raw).get("hits", []):
        if not h.get("comment_text") or (story_id and str(h.get("parent_id")) != str(story_id)):
            continue
        head = hn_header(h["comment_text"])
        if head:
            company, role, where, kind = head
            out.append(job("Hacker News", role, company, HN_ITEM.format(h.get("objectID")), where, kind,
                           h.get("created_at"), h["comment_text"]))
    return out


def hn_hiring_story(raw):
    """Newest monthly thread id from the whoishiring account's stories."""
    for h in json.loads(raw).get("hits", []):
        if (h.get("title") or "").startswith("Ask HN: Who is hiring?"):
            return h.get("objectID")
    return None


def fetch_hn_hiring(want=None):
    api = "https://hn.algolia.com/api/v1/search_by_date?"
    story = hn_hiring_story(get(api + "tags=story,author_whoishiring&hitsPerPage=12"))
    if not story:
        return []
    jobs = []
    for page in range(3):
        raw = get(f"{api}tags=comment,story_{story}&hitsPerPage=1000&page={page}")
        jobs += parse_hn_hiring(raw, story)
        if page + 1 >= json.loads(raw).get("nbPages", 0):
            break
    return jobs


def only(name, url, parse, days=0):
    return name, lambda want: gather([(url, parse)], days)


FEEDS = {
    "remowork": ("RemoWork", lambda want: gather([("https://remowork.life/feeds/jobs" + p, parse_remowork) for p in REMOWORK], FRESH)),
    "4dayweek": ("4 day week", fetch_4dayweek),
    "remotefirst": ("Remote First Jobs", lambda want: gather([(f"https://remotefirstjobs.com/api/search-jobs?page={n}", parse_remotefirst) for n in range(5)])),
    "workingnomads": only("Working Nomads", "https://www.workingnomads.com/api/exposed_jobs/", parse_workingnomads),
    "rwfa": only("Real Work From Anywhere", "https://www.realworkfromanywhere.com/rss.xml", parse_rwfa, FRESH),
    "remoteyeah": only("RemoteYeah", "https://remoteyeah.com/rss.xml", parse_remoteyeah),
    "hackernews": ("Hacker News", fetch_hn_hiring),
    "pythonorg": only("Python.org", "https://www.python.org/jobs/feed/rss/", parse_python_org),
    "fossjobs": only("FOSS Jobs", "https://www.fossjobs.net/rss/all/", parse_fossjobs, 120),
    "workwithindies": only("Work With Indies", "https://www.workwithindies.com/careers/rss.xml", parse_workwithindies, FRESH),
    "cryptocurrencyjobs": only("Cryptocurrency Jobs", "https://cryptocurrencyjobs.co/index.xml", parse_cryptocurrencyjobs, FRESH),
    "arbeitnow": ("Arbeitnow", lambda want: gather([(f"https://www.arbeitnow.com/api/job-board-api?page={n}", parse_arbeitnow) for n in (1, 2, 3)])),
    "internships": only("Internship list", "https://raw.githubusercontent.com/vanshb03/Summer2027-Internships/dev/.github/scripts/listings.json", parse_internships, 120),
    "builtwithdjango": only("Built with Django", "https://builtwithdjango.com/jobs/feed/rss", parse_builtwithdjango, FRESH),
    "golangprojects": only("Golang Projects", "https://www.golangprojects.com/rss.xml", parse_golangprojects),
    "wordpress": only("WordPress Jobs", "https://jobs.wordpress.net/feed/", parse_wordpress_jobs, FRESH),
    "jobs4dz": ("Jobs4DZ", lambda want: gather([("https://www.jobs4dz.com/feed/" + (f"?paged={n}" if n > 1 else ""), parse_jobs4dz) for n in range(1, 5)], FRESH)),
}
