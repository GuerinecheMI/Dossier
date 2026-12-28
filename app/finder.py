"""Finds the company's own application form for a job that came from a job board.

Many boards want an account before they show the way to the form. Most companies also publish the same job on their own
careers page, on a site whose forms Dossier can fill in, and those sites have public lists. So this looks the company up there
by name, and takes a job only when the title is the same and the text is too. Nothing personal is sent: only a company's name.
"""
import json
import re
import threading
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from . import apply, boards, reader
from .db import now

MOST, AGAIN = 150, 7  # companies looked up in one go, and days until a company is looked up again
LISTS = {"greenhouse": "https://job-boards.greenhouse.io/{}", "lever": "https://jobs.lever.co/{}", "ashby": "https://jobs.ashbyhq.com/{}",
         "workable": "https://apply.workable.com/{}"}
FIRMS = re.compile(r"\b(inc|incorporated|llc|ltd|limited|gmbh|corp|corporation|plc|pty|bv|ag|sa|sas|srl|oy|ab)\b\.?", re.I)


def slugs(company):
    """How a careers page may spell a company in its address."""
    words = re.findall(r"[a-z0-9]+", FIRMS.sub(" ", company.lower().replace("&", " and ").replace("'", "")))
    if not words or len("".join(words)) < 3:
        return []
    return list(dict.fromkeys(["".join(words), "-".join(words)]))


def plain(text):
    return " ".join(re.findall(r"[^\W_]+", (text or "").lower()))


def alike(a, b):
    """The share of the shorter text's runs of five words that the other one has too."""
    a, b = (plain(x)[:12000].split() for x in (a, b))
    a, b = ({tuple(x[i:i + 5]) for i in range(len(x) - 4)} for x in (a, b))
    return len(a & b) / min(len(a), len(b)) if min(len(a), len(b)) >= 20 else None


def same(job, found):
    """The one job in found that is this job, or None when that isn't certain."""
    hits = [f for f in found if plain(f["title"]) == plain(job["title"])]
    if len(hits) > 1:  # one opening for each place
        near = [f for f in hits if set(plain(f["location"]).split()) & (set(plain(job.get("location")).split()) - {"remote", "only", "and", "or"})]
        hits = near if len(near) == 1 else []
    if not hits:
        return None
    share = alike(job.get("description"), hits[0]["description"])
    # Some boards only give a line or two. Then a title that says a lot has to do.
    return hits[0] if (share >= 0.3 if share is not None else len(plain(job["title"]).split()) >= 4) else None


def _listed(kind, slug):
    """The jobs on one careers page, or [] when there is no such page."""
    try:
        if kind == "greenhouse":  # without the texts, which can be many megabytes
            return boards.parse_greenhouse(reader.get(f"https://boards-api.greenhouse.io/v1/boards/{quote(slug)}/jobs"))
        return boards.fetch_board(LISTS[kind].format(slug))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return []


def _with_text(kind, slug, found):
    m = re.search(r"(\d+)\D*$", found["url"])
    if kind != "greenhouse" or not m:
        return found
    try:
        whole = json.loads(reader.get(f"https://boards-api.greenhouse.io/v1/boards/{quote(slug)}/jobs/{m[1]}"))
        return {**found, "description": reader.to_text(whole.get("content"))}
    except (OSError, ValueError):
        return found


def address(kind, slug, found):
    """The form of a job on a careers page."""
    if kind == "greenhouse":  # some companies show these jobs on a site of their own
        m = re.search(r"gh_jid=(\d+)", found["url"]) or re.search(r"/(\d+)/?(?:[?#]|$)", found["url"])
        return apply.apply_url({"url": f"https://job-boards.greenhouse.io/embed/job_app?for={slug}&token={m[1]}"}, []) if m else None
    return apply.apply_url({"url": found["url"]}, [])


def match(kind, slug, found, jobs):
    """{job id: form address} for the jobs of one company."""
    out, titles = {}, {plain(j["title"]) for j in jobs}
    wanted = [_with_text(kind, slug, f) for f in [f for f in found if plain(f["title"]) in titles][:40]]
    for job in jobs:
        hit = same(job, wanted)
        url = address(kind, slug, hit) if hit else None
        if url:
            out[job["id"]] = url
    return out


def waiting(store, boards_known, most=MOST):
    """{company: its jobs that have no form yet}, best score first, without companies that were looked up lately."""
    cut = (datetime.now(timezone.utc) - timedelta(days=AGAIN)).strftime("%Y-%m-%dT%H:%M:%SZ")
    out = {}
    for j in store.rows("SELECT id, title, company, url, form, source, location FROM jobs WHERE COALESCE(form,'')='' AND company<>'' AND blocked=0 "
                        "AND status IN ('inbox','shortlist','ready') AND LOWER(company) NOT IN (SELECT company FROM looked WHERE at>?) "
                        "ORDER BY status='inbox', score DESC, id DESC", (cut,)):
        if apply.apply_url(j, boards_known):
            continue
        name = j["company"].lower()
        if name in out or len(out) < most:
            out.setdefault(name, []).append(j)
    return out


def look(app, most=MOST):
    """Looks up a batch of companies. Returns how many forms were found. Each careers site gets one request at a time."""
    from .applyqueue import _boards
    store, lock, count = app.store, threading.Lock(), [0]
    todo = waiting(store, _boards(app), most)
    missing = {name: {j["id"] for j in jobs} for name, jobs in todo.items()}

    def work(kind):
        for name, jobs in todo.items():
            for slug in slugs(name):
                left = [j for j in jobs if j["id"] in missing[name]]
                found = _listed(kind, slug) if left else []
                if not found:
                    continue
                texts = {r["id"]: r["description"] for j in left for r in store.rows("SELECT id, description FROM jobs WHERE id=?", (j["id"],))}
                got = match(kind, slug, found, [{**j, "description": texts.get(j["id"], "")} for j in left])
                with lock:
                    for job_id, url in got.items():
                        if job_id in missing[name]:
                            store.run("UPDATE jobs SET form=? WHERE id=?", (url, job_id))
                            missing[name].discard(job_id)
                            count[0] += 1
                break
    threads = [threading.Thread(target=work, args=(kind,), daemon=True) for kind in LISTS]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    with store.together():
        for name in todo:
            store.run("INSERT INTO looked VALUES (?,?) ON CONFLICT(company) DO UPDATE SET at=excluded.at", (name, now()))
    return count[0]
