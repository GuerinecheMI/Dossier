"""Company careers pages. One small parser for each kind of page."""
import json
import re
import urllib.parse
from functools import lru_cache
from urllib.error import HTTPError
from urllib.robotparser import RobotFileParser

from .reader import AGENT, day, get, job, read_xml, remote

DETAIL_CAP = 29  # some pages need one request per description: at most this many each time
TT = "{https://teamtailor.com/locations}"


def joined(places):
    return list(dict.fromkeys(p for p in places if p))


def short(places):
    return ", ".join(places[:4]) + (f" and {len(places) - 4} more" if len(places) > 4 else "")


def title_of(slug):
    return slug.replace("-", " ").title()


def spots(items, remote):
    """(shown, full) location text from many places. A place is a tuple of names, narrowest first."""
    seen = []
    for parts in items:
        parts = list(dict.fromkeys(p.strip() for p in parts if p and p.strip()))
        text = ", ".join(parts)
        if text and text not in seen:
            seen.append(text)
    if not seen:
        return ("Remote", "Remote") if remote else ("", "")
    lead = "Remote: " if remote else ""
    more = f" and {len(seen) - 4} more" if len(seen) > 4 else ""
    return lead + "; ".join(seen[:4]) + more, lead + "; ".join(seen)


def parse_greenhouse(raw, company=""):
    return [job("Greenhouse", j.get("title"), j.get("company_name") or company, j.get("absolute_url"),
                (j.get("location") or {}).get("name"), "", j.get("first_published") or j.get("updated_at"), j.get("content"))
            for j in json.loads(raw).get("jobs", [])]


def parse_lever(raw, company=""):
    out = []
    for j in json.loads(raw):
        cat = j.get("categories") or {}
        lists = "".join(f"<h3>{x.get('text', '')}</h3><ul>{x.get('content', '')}</ul>" for x in j.get("lists") or [])
        spots = joined([cat.get("location")] + (cat.get("allLocations") or []))
        if j.get("workplaceType") == "remote":
            spots = [remote((spots or [""])[0])] + spots[1:]
        out.append(job("Lever", j.get("text"), company, j.get("hostedUrl"), (spots or [""])[0], cat.get("commitment"),
                       j.get("createdAt"), (j.get("description") or "") + lists + (j.get("additional") or ""), ", ".join(spots)))
    return out


def parse_ashby(raw, company=""):
    out = []
    for j in json.loads(raw).get("jobs", []):
        if j.get("isListed") is False:
            continue
        places = [j.get("location") or ""] + [x.get("location", "") for x in j.get("secondaryLocations") or []]
        if j.get("workplaceType") == "Remote":
            places[0] = remote(places[0])
        out.append(job("Ashby", j.get("title"), company, j.get("jobUrl"), places[0],
                       re.sub(r"(?<=[a-z])(?=[A-Z])", "-", j.get("employmentType") or ""), j.get("publishedAt"),
                       j.get("descriptionHtml"), ", ".join(places)))
    return out


# ---------- Workable, Teamtailor, Personio ----------


def parse_workable(raw, company=""):
    data = json.loads(raw)
    groups = {}  # a job open in several countries arrives as one entry per country, with the same shortcode
    for j in data.get("jobs") or []:
        groups.setdefault(j.get("shortcode") or j.get("url"), []).append(j)
    out = []
    for entries in groups.values():
        j, where = entries[0], []
        for e in entries:
            for p in e.get("locations") or [e]:
                if not p.get("hidden"):
                    where.append((p.get("city"), p.get("country")))
        shown, full = spots(where, any(e.get("telecommuting") for e in entries))
        out.append(job("Workable", j.get("title"), data.get("name") or company, j.get("url"), shown,
                       j.get("employment_type"), j.get("published_on") or j.get("created_at"), j.get("description"), full))
    return out


def parse_teamtailor(raw, company=""):
    root = read_xml(raw)
    name = root.findtext("channel/title") or company
    out = []
    for item in root.iter("item"):
        where = [(p.findtext(TT + "name"), p.findtext(TT + "city"), p.findtext(TT + "country"))
                 for p in item.iter(TT + "location")]
        shown, full = spots(where, item.findtext("remoteStatus") == "fully")
        out.append(job("Teamtailor", item.findtext("title"), name, item.findtext("link"), shown, "",
                       item.findtext("pubDate"), item.findtext("description"), full))
    return out


def fetch_teamtailor(host, company="", size=200, pages=5):
    """The feed stops at 100 jobs unless asked for more. At most `pages` requests."""
    jobs, seen = [], set()
    for page in range(pages):
        batch = parse_teamtailor(get(f"https://{host}/jobs.rss?per_page={size}&offset={page * size}"), company)
        fresh = [j for j in batch if j["url"] not in seen]
        seen.update(j["url"] for j in fresh)
        jobs += fresh
        if len(batch) < size or not fresh:
            break
    return jobs


def parse_personio(raw, company="", host=""):
    """`host` (name.jobs.personio.de) is only needed to build a job link if applyUrl is missing."""
    root = read_xml(raw)
    if root.tag != "workzag-jobs":
        raise ValueError("Not a Personio job feed")
    out = []
    for p in root.findall("position"):
        def tag(name):
            return (p.findtext(name) or "").strip()
        offices = [tag("office")] + [o.text for o in p.findall("additionalOffices/office")]
        offices = list(dict.fromkeys(o.strip() for o in offices if o and o.strip()))
        # "Remote" and "Hybrid" are entered as if they were offices
        remote = any(re.search(r"\bremote\b", o, re.I) for o in offices)
        real = [(o,) for o in offices if o.lower() not in ("remote", "hybrid")]
        shown, full = spots(real, remote)
        body = "".join(f"<h3>{d.findtext('name') or ''}</h3>{d.findtext('value') or ''}"
                       for d in p.findall("jobDescriptions/jobDescription")) or tag("jobDescriptionCombined")
        url = tag("applyUrl") or (f"https://{host}/job/{tag('id')}" if host and tag("id") else "")
        kind = ", ".join(x for x in (tag("employmentType").replace("_", " "), tag("schedule")) if x)
        out.append(job("Personio", tag("name"), tag("subcompany") or company, url, shown, kind,
                       day(tag("createdAt")), body, full))
    return out


def fetch_personio(host, company=""):
    """?language=en leaves the description empty for jobs written only in the board's own language,
    so ask once more without it when any is missing. At most 2 requests."""
    jobs = parse_personio(get(f"https://{host}/xml?language=en"), company, host)
    if any(not j["description"] for j in jobs):
        own = {j["url"]: j["description"] for j in parse_personio(get(f"https://{host}/xml"), company, host)}
        for j in jobs:
            j["description"] = j["description"] or own.get(j["url"], "")
    return jobs


# ---------- BambooHR ----------

def bamboo_place(j):
    """locationType: 0 on site, 1 remote, 2 hybrid. The list has no country; the detail record does."""
    a, b = j.get("location") or {}, j.get("atsLocation") or {}
    parts = joined(str(v) for v in (a.get("city") or b.get("city"), a.get("state") or b.get("state") or b.get("province"),
                                    a.get("addressCountry") or b.get("country"))
                   if v and str(v).lower() not in ("n/a", "remote"))
    place = ", ".join(parts)
    if str(j.get("locationType")) == "1" or j.get("isRemote"):
        return f"Remote, {place}" if place else "Remote"
    return place


def parse_bamboohr(raw, company="", slug="", details=None):
    """raw is /careers/list; details maps job id to the raw /careers/{id}/detail answer."""
    out = []
    for j in json.loads(raw).get("result") or []:
        more = {}
        if (details or {}).get(str(j.get("id"))):
            more = (json.loads(details[str(j["id"])]).get("result") or {}).get("jobOpening") or {}
        full = dict(j, **{k: v for k, v in more.items() if v not in (None, "")})
        url = more.get("jobOpeningShareUrl") or f"https://{slug}.bamboohr.com/careers/{j.get('id')}"
        out.append(job("BambooHR", j.get("jobOpeningName"), company, url, bamboo_place(full),
                       j.get("employmentStatusLabel"), more.get("datePosted"), more.get("description")))
    return out


def fetch_bamboohr(slug, company=""):
    base = f"https://{slug}.bamboohr.com/careers"
    raw = get(base + "/list")  # an unknown company is redirected to an HTML page, which fails to parse
    listed = json.loads(raw).get("result") or []
    listed = sorted(listed, key=lambda j: str(j.get("locationType")) != "1")  # remote jobs get descriptions first
    details = {}
    for j in listed[:DETAIL_CAP]:
        key = str(j.get("id") or "")
        if not key.isdigit():
            continue
        try:
            answer = get(f"{base}/{key}/detail")
            json.loads(answer)
            details[key] = answer
        except Exception:
            continue
    return parse_bamboohr(raw, company or title_of(slug), slug, details)


# ---------- Breezy HR ----------

def breezy_place(loc):
    name = loc.get("name") or (loc.get("country") or {}).get("name") or ""
    how = (loc.get("remote_details") or {}).get("value")
    if how == "remote":
        # Labelled "no location restrictions", but many employers who pick it limit the country in the text
        # (seen live). Say "Remote", which scores as unknown, instead of claiming Worldwide.
        return "Remote"
    if how == "hybrid":
        return f"Hybrid, {name}" if name else "Hybrid"
    if loc.get("is_remote"):
        return f"Remote, {name}" if name else "Remote"
    return name


def parse_breezy(raw, company=""):
    out = []
    for j in json.loads(raw):
        locs = j.get("locations") or ([j["location"]] if j.get("location") else [])
        places = joined(breezy_place(x) for x in locs)
        if "Remote" in places:  # a bare "Remote" must not be followed by cities that would read as a limit
            places = ["Remote"]
        out.append(job("Breezy HR", j.get("name"), (j.get("company") or {}).get("name") or company, j.get("url"),
                       short(places), (j.get("type") or {}).get("name"),
                       j.get("published_date"), j.get("description"), ", ".join(places)))
    return out


# ---------- Pinpoint ----------

def parse_pinpoint(raw, company=""):
    """One posting per location, so postings of the same job are merged. The feed has no posting date."""
    groups = {}
    for p in json.loads(raw).get("data") or []:
        key = ((p.get("job") or {}).get("id") or p.get("id"), p.get("title"))
        groups.setdefault(key, []).append(p)
    out = []
    for posts in groups.values():
        first, places = posts[0], []
        for p in posts:
            name = (p.get("location") or {}).get("name") or ""
            if p.get("workplace_type") == "remote" and "remote" not in name.lower():
                name = f"Remote, {name}" if name else "Remote"
            places.append(name)
        places = joined(places)
        text = first.get("description") or ""
        for field in ("key_responsibilities", "skills_knowledge_expertise", "benefits"):
            if first.get(field):
                text += f"<h3>{first.get(field + '_header') or ''}</h3>{first[field]}"
        out.append(job("Pinpoint", first.get("title"), company, first.get("url"), short(places),
                       first.get("employment_type_text"), "", text, ", ".join(places)))
    return out


def fetch_pinpoint(slug, company=""):
    base = f"https://{slug}.pinpointhq.com"
    robots = RobotFileParser()
    try:
        robots.parse(get(base + "/robots.txt").splitlines())
    except HTTPError as e:
        if e.code != 404:
            raise
        robots.parse([])
    if not robots.can_fetch(AGENT, base + "/postings.json"):
        raise ValueError("This company's careers site asks not to be read by programs")
    return parse_pinpoint(get(base + "/postings.json"), company or title_of(slug))


# ---------- Rippling ATS ----------

def rippling_rows(raw):
    """The list has one row per job and location: group the rows by job."""
    groups = {}
    for row in json.loads(raw):
        if row.get("uuid"):
            groups.setdefault(row["uuid"], []).append(row)
    return groups


def rippling_places(rows):
    return joined((r.get("workLocation") or {}).get("label") for r in rows)


def parse_rippling(raw, company="", details=None):
    out = []
    for key, rows in rippling_rows(raw).items():
        more = json.loads(details[key]) if (details or {}).get(key) else {}
        places = joined(rippling_places(rows) + list(more.get("workLocations") or []))
        text = more.get("description") or {}
        kind = (more.get("employmentType") or {}).get("id")
        out.append(job("Rippling", rows[0].get("name"), more.get("companyName") or company, rows[0].get("url"),
                       short(places), kind, more.get("createdOn"),
                       (text.get("role") or "") + (text.get("company") or ""), ", ".join(places)))
    return out


def fetch_rippling(slug, company=""):
    base = f"https://api.rippling.com/platform/api/ats/v1/board/{urllib.parse.quote(slug)}/jobs"
    raw = get(base)
    groups = rippling_rows(raw)

    def rank(key):  # spend the description requests on jobs most likely to be open
        text = ", ".join(rippling_places(groups[key])).lower()
        if re.search(r"anywhere|worldwide|global|emea|apac|latam|americas|africa|asia|europe|middle east", text):
            return 0
        return 1 if "remote" in text else 2

    details = {}
    for key in sorted(groups, key=rank)[:DETAIL_CAP]:
        if not re.fullmatch(r"[0-9a-fA-F-]{36}", key):
            continue
        try:
            answer = get(f"{base}/{key}")
            json.loads(answer)
            details[key] = answer
        except Exception:
            continue
    return parse_rippling(raw, company or title_of(slug), details)


# ---------- Homerun ----------

ATOM = "{http://www.w3.org/2005/Atom}"


def parse_homerun(raw, company=""):
    root = read_xml(raw)
    company = root.findtext(ATOM + "title") or company
    out = []
    for e in root.iter(ATOM + "entry"):
        def all_of(name):
            return joined((x.findtext(ATOM + "name") or "").strip() for x in e.findall(ATOM + name))
        link = next((x.get("href") for x in e.findall(ATOM + "link") if x.get("rel") == "alternate"), "")
        places = all_of("location")
        out.append(job("Homerun", e.findtext(ATOM + "title"), company, link, short(places), ", ".join(all_of("type")),
                       e.findtext(ATOM + "updated"), e.findtext(ATOM + "description") or e.findtext(ATOM + "content"),
                       ", ".join(places)))
    return out


# ---------- Recruitee ----------

def parse_recruitee(raw, company=""):
    out = []
    for j in json.loads(raw).get("offers") or []:
        shown, full = spots([(x.get("city"), x.get("country")) for x in j.get("locations") or [j]], j.get("remote"))
        out.append(job("Recruitee", j.get("title"), j.get("company_name") or company, j.get("careers_url"), shown, "", j.get("published_at") or j.get("created_at"),
                       (j.get("description") or "") + (j.get("requirements") or ""), full))
    return out


# ---------- which page is which ----------

# The host has to match from the start, so evil.example/?x=jobs.lever.co/foo is not a careers page.
END = r"(?=[/?#]|$)"
HOST = r"(?!(?:www|api|app|apply|jobs|help|support|developers|feed|status|blog|docs|resources|partner)\.)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)"
PATH = r"([a-z0-9][\w-]{0,99})"


def one(api, parse):
    return lambda slug, name: parse(get(api.format(urllib.parse.quote(slug, safe=""))), name)


GREENHOUSE = one("https://boards-api.greenhouse.io/v1/boards/{}/jobs?content=true", parse_greenhouse)
BOARDS = {
    "greenhouse": (r"(?:boards|job-boards)(?:\.eu)?\.greenhouse\.io/(?:embed/job_board/?\?for=)?(?!(?:embed|v1)\b)" + PATH + r"(?=[/?#&]|$)", GREENHOUSE),
    "lever": (r"jobs\.lever\.co/([\w][\w.-]*)" + END, one("https://api.lever.co/v0/postings/{}?mode=json", parse_lever)),
    "lever_eu": (r"jobs\.eu\.lever\.co/([\w][\w.-]*)" + END, one("https://api.eu.lever.co/v0/postings/{}?mode=json", parse_lever)),
    "ashby": (r"jobs\.ashbyhq\.com/([\w][\w.%-]*)" + END, one("https://api.ashbyhq.com/posting-api/job-board/{}", parse_ashby)),
    "workable": (r"(?:apply\.workable\.com/(?!(?:j|api)(?:[/?#]|$))(?=[a-z0-9])|(?=[a-z0-9-]+\.workable\.com))" + HOST + r"(?:\.workable\.com)?" + END,
                 one("https://apply.workable.com/api/v1/widget/accounts/{}?details=true", parse_workable)),
    "teamtailor": (HOST[:-1] + r"(?:\.na)?)\.teamtailor\.com" + END, lambda slug, name: fetch_teamtailor(slug + ".teamtailor.com", name)),
    "personio": (r"([a-z0-9-]+\.jobs\.personio\.(?:de|com))" + END, lambda slug, name: fetch_personio(slug, name)),
    "bamboohr": (HOST + r"\.bamboohr\.com" + END, lambda slug, name: fetch_bamboohr(slug, name)),
    "breezy": (HOST + r"\.breezy\.hr" + END, one("https://{}.breezy.hr/json?verbose=true", parse_breezy)),
    "pinpoint": (HOST + r"\.pinpointhq\.com" + END, lambda slug, name: fetch_pinpoint(slug, name)),
    "rippling": (r"ats\.rippling\.com/(?:[a-z]{2}-[a-z]{2}/)?(?!(?:api|internal)(?:[/?#]|$))" + PATH + END, lambda slug, name: fetch_rippling(slug, name)),
    "recruitee": (HOST + r"\.recruitee\.com" + END, one("https://{}.recruitee.com/api/offers/", parse_recruitee)),
    "homerun": (HOST + r"\.homerun\.co" + END, one("https://feed.homerun.co/{}", parse_homerun)),
}
KNOWN = "Greenhouse, Lever, Ashby, Workable, Teamtailor, Personio, BambooHR, Breezy, Pinpoint, Rippling, Recruitee or Homerun"


@lru_cache(maxsize=2048)  # the same pages are looked up for every job of a company
def read_board(url):
    """Careers page address to (kind, company), or None if it isn't a page Dossier can read."""
    url = re.sub(r"^https?://(?:www\.)?", "", (url or "").strip(), flags=re.I)
    for kind, (pattern, _) in BOARDS.items():
        m = re.match(pattern, url, re.I | re.A)
        if m:
            slug = urllib.parse.unquote(m.group(1))
            return (kind, slug) if not re.search(r"[/\\?#\x00-\x1f]|^\.+$", slug) else None
    return None


def fetch_board(url, name=""):
    found = read_board(url)
    if not found:
        raise ValueError("Not a careers page Dossier can read")
    kind, slug = found
    return BOARDS[kind][1](slug, name or title_of(slug.split(".")[0]))
