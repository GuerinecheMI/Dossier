"""The careers pages Dossier reads. No list is kept by hand.

They come from two places. A list on GitHub is made anew there on a schedule, and every copy of Dossier downloads it once a day. And
each copy learns pages from the jobs its own searches turn up. Nothing about the person is sent for either.

In the database: "companies" in the table store is the downloaded list, "pages_upto" there is the last job whose text was read for
pages, and the table pages holds what was learned and when each page was read. None of it goes into a backup.
"""

import json
import re
import threading
import urllib.request
from datetime import datetime, timedelta, timezone
from urllib.error import URLError
from urllib.parse import quote, urlsplit

from . import boards
from .core import location_fit, to_text
from .db import now
from .reader import AGENT

URL = "https://github.com/GuerinecheMI/Dossier/releases/download/companies/companies.json"
LARGEST, LONGEST = 10_000_000, 5000  # bytes of the downloaded list, and companies read from it
PATIENCE = (5, 15)  # seconds a search waits for the list when it has an older copy, and when it has none
MOST, TURNS = 200, 60  # pages in one search, and how many of those go to the pages that waited longest
GOOD = 60  # a page with a job that scored this well is read every time
GONE = 3  # searches in a row in which a page no longer exists, before it's forgotten


# ---------- the list on GitHub ----------

class _OnGitHub(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        u = urlsplit(newurl)
        if u.scheme != "https" or not (u.netloc == "github.com" or u.netloc.endswith(".githubusercontent.com")):
            raise URLError("The list of companies moved away from GitHub")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download():
    req = urllib.request.Request(URL, headers={"User-Agent": AGENT, "Accept": "application/json, */*"})
    with urllib.request.build_opener(_OnGitHub()).open(req, timeout=10) as r:
        return r.read(LARGEST + 1)


def _plain(text, most):
    return "".join(c for c in " ".join(to_text(text).split()) if c.isprintable())[:most].strip()


def check(raw):
    """The downloaded list in its exact shape, or ValueError. It comes from outside, so only what is known is taken over, and each
    address is built again from the kind of page and the company in it."""
    if len(raw) > LARGEST:
        raise ValueError("The list of companies is too large")
    try:
        data = json.loads(raw.decode("utf-8"))
    except RecursionError:
        raise ValueError("The list of companies can't be read")
    if not isinstance(data, dict) or type(data.get("version")) is not int or data["version"] != 1 or not isinstance(data.get("companies"), list) \
            or not isinstance(data.get("made_at"), str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", data["made_at"], re.A):
        raise ValueError("That isn't a list of companies")
    out = {}
    for c in data["companies"][:LONGEST]:
        if not isinstance(c, dict) or not isinstance(c.get("name"), str) or not isinstance(c.get("url"), str) or type(c.get("jobs")) is not int or c["jobs"] < 0 \
                or not isinstance(c.get("places"), list) or not all(isinstance(p, str) for p in c["places"]):
            raise ValueError("The list of companies holds something else")
        found = boards.read_board(c["url"]) if c["url"].startswith("https://") and len(c["url"]) <= 300 else None
        if found:  # a newer list may hold a kind of page that this version can't read
            places = dict.fromkeys(_plain(p[:1000], 80) for p in c["places"][:12])
            out.setdefault(_key(found), {"name": _plain(c["name"][:1000], 100), "url": _address(found), "jobs": c["jobs"], "places": [p for p in places if p]})
    if not out:
        raise ValueError("The list of companies is empty")
    return {"made_at": data["made_at"], "companies": list(out.values())}


def refresh(store):
    """Downloads the list when the copy here is over a day old. True when there is a copy, new or old. Never raises, and never holds
    up a search for long: a slow answer is kept for the next one."""
    held = store.get("companies")
    day_ago = (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    if held and day_ago < (held.get("at") or "") <= now():
        return True

    def work():
        try:
            store.put("companies", {"at": now(), **check(download())})
            store.pages = None
        except Exception as e:
            print("The list of companies couldn't be downloaded:", e)
    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    thread.join(PATIENCE[0 if held else 1])
    return bool(held or store.get("companies"))


# ---------- what this copy knows ----------

def _key(found):
    return f"{found[0]}/{found[1].lower()}"


def _address(found):
    return PAGES[found[0]].format(quote(found[1], safe=""))


def _bare(text):
    return re.sub(r"[\W_]+", "", (text or "").lower())


def learn(store):
    """Keeps the careers pages that the jobs here lead to, with the best score among their jobs. The texts of jobs are long, so each is
    read only once."""
    top = store.rows("SELECT COALESCE(MAX(id),0) n FROM jobs")[0]["n"]
    upto = store.get("pages_upto") or 0
    upto = 0 if upto > top else upto  # the jobs were cleared, and are numbered from the start again
    fresh, best, start = {}, {}, upto
    while True:
        jobs = store.rows("SELECT id, company, description FROM jobs WHERE id>? AND id<=? ORDER BY id LIMIT 200", (start, top))
        if not jobs:
            break
        start = jobs[-1]["id"]
        for url, name in pages_in(jobs).items():
            found = boards.read_board(url)
            here, there = _bare(name), _bare(found[1])  # a text may name the page of another company
            fresh.setdefault(_key(found), (url, name if here and (here in there or there in here) else ""))
    for j in store.rows("SELECT id, company, url, form, CASE WHEN blocked THEN 0 ELSE score END AS score FROM jobs"):
        for url, name in pages_in([j]).items():
            key = _key(boards.read_board(url))
            if j["id"] > upto or key not in best:
                fresh.update({key: (url, name)} if j["id"] > upto else {})
            best[key] = (url, name, max(j["score"] or 0, best[key][2] if key in best else 0))
    with store.together():
        had = {r["key"]: r for r in store.rows("SELECT * FROM pages")}
        for key in {**best, **fresh}:
            old, (url, name) = had.get(key), fresh.get(key) or best[key][:2]
            row = {"url": url, "name": name or (old or {}).get("name") or "", "learned": 1, "score": best[key][2] if key in best else (old or {}).get("score") or 0,
                   "gone": 0 if key in fresh or not old else old["gone"]}  # only a new job says that a page is back
            if not old or any(old[k] != v for k, v in row.items()):
                store.run("INSERT INTO pages (key,url,name,learned,score,gone) VALUES (?,?,?,?,?,?) ON CONFLICT(key) DO UPDATE SET url=excluded.url, name=excluded.name, "
                          "learned=1, score=excluded.score, gone=excluded.gone", (key, *row.values()))
        if (store.get("pages_upto") or 0) != top:
            store.put("pages_upto", top)
        store.pages = None


def known(store):
    """Every page this copy can read, downloaded or learned, once."""
    out = {}
    for c in (store.get("companies") or {}).get("companies", []):
        out[_key(boards.read_board(c["url"]))] = {**c, "learned": 0, "score": 0, "gone": 0, "read_at": ""}
    for r in store.rows("SELECT * FROM pages"):
        if r["key"] in out:
            out[r["key"]].update({k: r[k] for k in ("learned", "score", "gone", "read_at")})
        elif r["learned"] and r["gone"] < GONE:
            out[r["key"]] = {**r, "jobs": 0, "places": []}
    for key, p in out.items():
        p["key"], p["name"] = key, p["name"] or boards.title_of(boards.read_board(p["url"])[1].split(".")[0])
    return list(out.values())


def choose(store, want):
    """The pages one search reads: those that suit the person best, and those that waited longest, so that each gets its turn."""
    mine = {_key(b) for b in map(boards.read_board, want.get("boards", [])) if b}
    pages = [p for p in known(store) if p["key"] not in mine]
    if len(pages) <= MOST:
        return pages
    prefs, country, fits = {"regions": want.get("regions", [])}, want.get("country", ""), {}
    for text in {t for p in pages for t in p["places"]}:  # many companies name the same places
        fits[text] = ("closed", "unknown", "open").index(location_fit(text, prefs, country))

    def suited(p):
        return (p["score"] < GOOD, -p["score"] if p["score"] >= GOOD else 0, -max([fits[t] for t in p["places"]], default=1), -sum(fits[t] == 2 for t in p["places"]), -p["jobs"], p["key"])
    pages.sort(key=suited)
    best = [p for p in pages if not p["gone"] and (p["score"] >= GOOD or any(fits[t] == 2 for t in p["places"]))][:MOST - TURNS]
    taken = {p["key"] for p in best}
    return best + sorted((p for p in pages if p["key"] not in taken), key=lambda p: p["read_at"])[:MOST - len(best)]


def note_read(store, read, gone=()):
    """Remembers that these pages had their turn. gone: the keys of those that no longer exist. silent ones keep their count."""
    with store.together():
        for p, answered in read:
            count = p["gone"] + 1 if p["key"] in gone else 0 if answered else p["gone"]
            store.run("INSERT INTO pages (key,url,name,gone,read_at) VALUES (?,?,?,?,?) ON CONFLICT(key) DO UPDATE SET gone=excluded.gone, read_at=excluded.read_at",
                      (p["key"], p["url"], p["name"], count, now()))
        store.pages = None


def greenhouse(store):
    """[(key, address)] of the Greenhouse pages, which show the form of a job on a company's own site. Asked for every job, so it's kept."""
    with store.lock:
        if store.pages is None:
            store.pages = [(p["key"], p["url"]) for p in known(store) if p["key"].startswith("greenhouse/")]
        return store.pages


# ---------- finding careers pages in jobs ----------

LINK = re.compile(r"https://[^\s<>\"')\]]+")
PAGES = {"greenhouse": "https://job-boards.greenhouse.io/{}", "lever": "https://jobs.lever.co/{}", "lever_eu": "https://jobs.eu.lever.co/{}",
         "ashby": "https://jobs.ashbyhq.com/{}", "workable": "https://apply.workable.com/{}", "rippling": "https://ats.rippling.com/{}/jobs",
         "teamtailor": "https://{}.teamtailor.com", "personio": "https://{}", "bamboohr": "https://{}.bamboohr.com", "breezy": "https://{}.breezy.hr",
         "pinpoint": "https://{}.pinpointhq.com", "recruitee": "https://{}.recruitee.com", "homerun": "https://{}.homerun.co"}


def pages_in(jobs):
    """{careers page: company} for every page of a kind Dossier can read that these jobs link to."""
    out, seen = {}, set()
    for j in jobs:
        for url in [j.get("url") or "", j.get("form") or "", *LINK.findall(j.get("description") or "")]:
            named = re.search(r"greenhouse\.io/embed/job_app\?(?:.*&)?for=([\w-]+)", url)
            found = boards.read_board(PAGES["greenhouse"].format(named[1]) if named else url.rstrip(".,;:"))
            if found and (found[0], found[1].lower()) not in seen:
                seen.add((found[0], found[1].lower()))
                out[PAGES[found[0]].format(quote(found[1], safe=""))] = j.get("company") or ""
    return out
