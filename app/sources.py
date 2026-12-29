"""Where jobs come from: the main job sites, plus everything in feeds.py, boards.py and companies.py."""
import json
import re
import time
import urllib.parse
from urllib.error import HTTPError

from . import companies, feeds
from .boards import BOARDS, KNOWN, fetch_board, parse_ashby, parse_greenhouse, parse_lever, read_board  # noqa: F401
from .core import location_fit, role_of
from .reader import REMOTE, Found, gather, get, job, names, read_all, read_xml, remote  # noqa: F401


def parse_himalayas(raw):
    out = []
    for j in json.loads(raw).get("jobs", []):
        where = [n for n in names(j.get("locationRestrictions")) if n]
        shown = ", ".join(where[:4]) + (f" and {len(where) - 4} more" if len(where) > 4 else "")
        out.append(job("Himalayas", j.get("title"), j.get("companyName"), j.get("applicationLink") or j.get("guid"),
                       shown or "Worldwide", j.get("employmentType"), j.get("pubDate"),
                       j.get("description") or j.get("excerpt"), ", ".join(where) or "Worldwide",
                       j.get("companyLogo")))
    return out


def parse_jobicy(raw):
    return [job("Jobicy", j.get("jobTitle"), j.get("companyName"), j.get("url"),
                "Worldwide" if j.get("jobGeo") == "Anywhere" else j.get("jobGeo"),
                ", ".join(names(j.get("jobType"))), j.get("pubDate"), j.get("jobDescription"),
                logo=j.get("companyLogo"))
            for j in json.loads(raw).get("jobs", [])]


def parse_remoteok(raw):
    out = []
    for j in json.loads(raw):
        if not j.get("position"):
            continue  # the first element is a legal notice
        tags = ", ".join(j.get("tags") or [])
        out.append(job("Remote OK", j["position"], j.get("company"), j.get("url"), j.get("location"), "",
                       j.get("date"), (j.get("description") or "") + (f"<p>Tags: {tags}</p>" if tags else ""),
                       logo=j.get("company_logo") or j.get("logo")))
    return out


def parse_remotive(raw):
    return [job("Remotive", j.get("title"), j.get("company_name"), j.get("url"), remote(j.get("candidate_required_location")),
                (j.get("job_type") or "").replace("_", "-"), j.get("publication_date"), j.get("description"),
                logo=j.get("company_logo") or j.get("company_logo_url"))
            for j in json.loads(raw).get("jobs", [])]


def parse_wwr(raw):
    out = []
    for item in read_xml(raw).iter("item"):
        def tag(name):
            return item.findtext(name) or ""
        company, _, title = tag("title").partition(": ")
        if not title:
            company, title = "", company
        out.append(job("We Work Remotely", title, company, (tag("link") or tag("guid")).split("?")[0], tag("region") or tag("country")[:60],
                       tag("type"), tag("pubDate"), tag("description") + f"<p>Skills: {tag('skills')}</p>",
                       tag("region") + ", " + tag("country"),
                       next((x.get("url") for x in item if x.tag.endswith("}content")), "")))
    return out


KINDS = {"part": "Part Time", "contract": "Contractor", "freelance": "Contractor", "intern": "Intern", "temp": "Temporary"}


def himalayas_queries(want):
    """One search per term, then the newest jobs of each wanted kind whatever their title."""
    base = {"sort": "recent"}
    if want.get("country"):
        base["country"] = want["country"]
    queries = [dict(base, q=term) for term in want.get("searches", [])[:15]]
    kinds = dict.fromkeys(name for t in want.get("job_types", []) for key, name in KINDS.items() if key in t.lower())
    queries += [dict(base, employment_type=kind, page=page) for kind in kinds for page in (1, 2)]
    return queries or [base]


def fetch_himalayas(want):
    jobs, seen = [], set()
    failures = 0
    anywhere = [{"sort": "recent", "q": term} for term in want.get("searches", [])[:15]] if want.get("country") and want.get("elsewhere", True) else []
    for query in anywhere + himalayas_queries(want):
        try:
            batch = parse_himalayas(get("https://himalayas.app/jobs/api/search?" + urllib.parse.urlencode(query)))
        except Exception:
            failures += 1
            if failures >= 3 and not jobs:
                raise
            continue
        for j in batch:
            if j["url"] not in seen:
                seen.add(j["url"])
                jobs.append(j)
        time.sleep(0.6)  # stay well under the public rate limit
    return jobs


# The main list holds only 100 jobs. The lists by kind of work hold many more.
WWR = ["https://weworkremotely.com/remote-jobs.rss"] + [f"https://weworkremotely.com/categories/{c}.rss" for c in (
    "remote-customer-support-jobs", "remote-full-stack-programming-jobs", "remote-back-end-programming-jobs", "remote-front-end-programming-jobs",
    "remote-devops-sysadmin-jobs", "remote-design-jobs", "remote-sales-and-marketing-jobs", "remote-management-and-finance-jobs", "remote-product-jobs", "all-other-remote-jobs")]


# Remote OK shows 100 jobs at a time, so it's also asked for the kinds of work this person wants.
TAGS = {"support": "support", "software": "dev", "networking": "dev", "embedded": "dev", "data": "dev", "security": "dev", "design": "design", "video": "design",
        "marketing": "marketing", "sales": "sales", "finance": "finance", "management": "finance"}


def tags(want):
    """Up to three Remote OK lists for the wanted job titles, and the two biggest when nothing is known."""
    roles = [r for title in want.get("searches", []) for r in role_of(title)]
    return list(dict.fromkeys(TAGS[r] for r in roles if r in TAGS))[:3] or ["support", "dev"]

FEEDS = {
    "himalayas": ("Himalayas", fetch_himalayas),
    "wwr": ("We Work Remotely", lambda want: gather([(u, parse_wwr) for u in WWR], feeds.FRESH)),
    "remoteok": ("Remote OK", lambda want: gather([("https://remoteok.com/api" + tag, parse_remoteok) for tag in ["", *("?tags=" + t for t in tags(want))]])),
    "remotive": ("Remotive", lambda want: parse_remotive(get("https://remotive.com/api/remote-jobs"))),
    "jobicy": ("Jobicy", lambda want: gather([("https://jobicy.com/api/jobs?count=100" + geo, parse_jobicy) for geo in ("&geo=anywhere", "&geo=emea", "")])),
    **feeds.FEEDS,
}


def fetch_companies(want):
    """The careers pages that companies.py chooses: remote jobs from anywhere, and office jobs only where you live.

    Without `elsewhere`, remote jobs limited to other places are left out too. A limit such as “Remote, United States” stays in the location, so scoring can use it.
    want["store"] is the database that holds the pages."""
    jobs, silent, gone, error, store = Found(), [], set(), "", want.get("store")
    if want.get("practice") or not store:
        jobs.note = "Careers pages aren't read in the practice copy"
        return jobs
    listed = companies.refresh(store)
    pages = {p["key"]: p for p in companies.choose(store, want)}

    def read(p):
        try:
            return fetch_board(p["url"], p["name"])
        except HTTPError as e:
            if e.code in (404, 410):
                gone.add(p["key"])
            raise
    for key, found, problem in read_all([(key, lambda p=p: read(p)) for key, p in pages.items()]):
        if problem and key not in gone:
            error = problem
        if problem:
            silent.append(key)
        jobs += [j for j in found if want.get("elsewhere", True) and REMOTE.search(j["location_full"] + " " + j["title"]) or location_fit(j["location_full"], {"regions": want.get("regions", [])}, want.get("country", "")) != "closed"]
    if len(silent) < len(pages):  # when nobody answered, it's the connection, and that says nothing about the pages
        companies.note_read(store, [(p, key not in silent) for key, p in pages.items()], gone)
    elif pages and listed:
        raise OSError(f"No company answered. The last one said {error or 'that its page is gone'}")
    quiet = sorted(pages[key]["name"] for key in silent if key not in gone)
    if not listed:
        jobs.note = "The list of companies on GitHub couldn't be reached" + (", so only pages found in earlier jobs were read" if pages else ". The next search tries again")
    elif quiet:
        jobs.note = "No answer from " + ", ".join(quiet[:20]) + (f" and {len(quiet) - 20} more" if len(quiet) > 20 else "")
    return jobs


FEEDS["companies"] = ("Companies that hire remotely", fetch_companies)

# Sites that only list jobs in one country. They're on by themselves only for someone who lives there.
LOCAL = {"jobs4dz": "Algeria"}
