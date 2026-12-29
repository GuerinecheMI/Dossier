"""Keeps the company database up to date: which careers pages have remote jobs. GitHub runs it every day, see .github/workflows/companies.yml.

python tools/find_companies.py companies.json --known last.json    starts from the last copy and writes the new one
python tools/find_companies.py companies.json --minutes 5          a short try

It reads the same job sites and careers pages as Dossier does, with searches for all kinds of work. Nothing in here or in the file is about a person.
The program reads version, made_at and each company's name, url, jobs and places. The rest is this tool's own memory: "looked" (what was looked up on
which day without finding a page), and in a company "tried" (last read), "idle" (no remote job since) and "gone" (first day and number of runs it was missing).
"""
import argparse
import json
import os
import queue
import re
import sys
import threading
import time
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import boards, companies, finder, reader, sources  # noqa: E402

MINUTES, WORKERS, GRACE = 45, 16, 5  # time for one run, pages read side by side, seconds an answer may be late at the end
AGAIN, MOST_LOOKED = 14, 6000  # days until a name or an empty page is tried again, and how many of those the file remembers
GONE_RUNS, GONE_DAYS, IDLE_DAYS = 5, 4, 28  # a page is dropped after this many runs over this many days, or this long without a remote job
TIRED = 6  # unanswered requests in a row after which a careers site is left alone until the next run
MOST_PLACES, PLACE_LENGTH, NAME_LENGTH = 12, 80, 100

# Himalayas takes 15 searches at a time, and Remote OK the kinds of work of the first ones.
WANTS = [{"searches": s, "job_types": t, "country": "", "regions": [], "boards": [], "elsewhere": True} for s, t in (
    (["customer support", "software engineer", "graphic designer", "data analyst", "devops", "network engineer", "security engineer", "machine learning",
      "embedded", "mobile developer", "quality assurance", "technical writer", "product designer", "video editor", "illustrator"], ["part time", "contract"]),
    (["marketing", "sales", "accountant", "project manager", "product manager", "recruiter", "operations", "virtual assistant",
      "translator", "copywriter", "teacher", "nurse", "legal", "data entry", "community manager"], ["internship", "temporary"]))]


# ---------- reading, within the time there is ----------

def until(end, plan, workers=WORKERS):
    """reader.read_all, but nothing starts after `end`, and an answer that is still on its way then isn't waited for."""
    done = queue.Queue()

    def in_time(read):
        if time.monotonic() >= end:
            raise TimeoutError("No time left")
        return read()

    def pump():
        for item in reader.read_all([(name, lambda r=read: in_time(r)) for name, read in plan], workers):
            done.put(item)
    threading.Thread(target=pump, daemon=True).start()
    for _ in plan:
        try:
            yield done.get(timeout=max(0, end + GRACE - time.monotonic()))
        except queue.Empty:
            return


class Pages:
    """Reads careers pages, and tells a page that is gone from a site that doesn't answer."""

    def __init__(self):
        self.bad = Counter()

    def read(self, kind, slug, name=""):
        """("ok", jobs), ("gone", []), ("failed", []), or ("skipped", []) when the site has had enough for today."""
        if self.bad[kind] >= TIRED:
            return "skipped", []
        try:
            if kind == "greenhouse":  # without the texts, which can be many megabytes
                jobs = boards.parse_greenhouse(reader.get(f"https://boards-api.greenhouse.io/v1/boards/{quote(slug, safe='')}/jobs"), name)
            else:
                jobs = boards.fetch_board(address(kind, slug), name)
        except HTTPError as e:
            if e.code not in (404, 410):
                self.bad[kind] = TIRED if e.code == 429 else self.bad[kind] + 1
                return "failed", []
            self.bad[kind] = 0
            return "gone", []
        except OSError:
            self.bad[kind] += 1
            return "failed", []
        except Exception:  # an answer that can't be understood says nothing about the page
            return "failed", []
        self.bad[kind] = 0
        return "ok", jobs


def address(kind, slug):
    return companies.PAGES[kind].format(quote(slug, safe=""))


def key_of(url):
    """One key for each page, whatever the spelling."""
    kind, slug = boards.read_board(url)
    return kind, slug.lower()


def mixed(items, kind_of):
    """The same items with the careers sites taking turns, because each site gets one request at a time."""
    seen, ranked = Counter(), []
    for i, item in enumerate(items):
        kind = kind_of(item)
        ranked.append((seen[kind], i, item))
        seen[kind] += 1
    return [item for _, _, item in sorted(ranked, key=lambda x: x[:2])]


def read_sites(end, notes):
    """The jobs of every job site."""
    def read(fetch, wants):
        jobs, problem = [], None
        for want in wants:
            try:
                jobs += fetch(want)
            except Exception as e:
                problem = e
        if problem and not jobs:
            raise problem
        return jobs
    # Only these two search by kind of work. The others give the same jobs whatever is asked.
    plan = [(name, lambda f=fetch, k=key: read(f, WANTS if k in ("himalayas", "remoteok") else WANTS[:1]))
            for key, (name, fetch) in sources.FEEDS.items() if key != "companies"]
    jobs, answered = [], 0
    for name, found, problem in until(end, plan):
        jobs += found
        answered += not problem
        if problem:
            notes.append(f"No answer from {name}: {problem}")
    notes.append(f"{len(jobs)} jobs from {answered} of {len(plan)} job sites")
    return jobs


# ---------- the file ----------

def valid(data):
    """The parts of a database that make sense, or None when it isn't one."""
    if not isinstance(data, dict) or data.get("version") != 1 or not isinstance(data.get("companies"), list):
        return None
    out = {}
    for c in data["companies"]:
        if isinstance(c, dict) and isinstance(c.get("url"), str) and boards.read_board(c["url"]) and isinstance(c.get("name"), str):
            out.setdefault(key_of(c["url"]), {**c, "jobs": c["jobs"] if isinstance(c.get("jobs"), int) else 0, "places": c["places"] if isinstance(c.get("places"), list) else []})
    looked = data.get("looked") if isinstance(data.get("looked"), dict) else {}
    looked = {name: day for day, names in looked.items() if days_since(day, date.today()) is not None and isinstance(names, list) for name in names if isinstance(name, str)}
    return {"companies": out, "looked": looked} if out else None


def load(path):
    try:
        return valid(json.loads(Path(path).read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return None


def days_since(day, today):
    """Days from a YYYY-MM-DD to today, or None when it isn't a date."""
    try:
        return (today - date.fromisoformat(day)).days
    except (TypeError, ValueError):
        return None


def what_is_there(jobs):
    """The number of remote jobs, and the places they name most."""
    remote = [j for j in jobs if reader.REMOTE.search(j["location_full"] + " " + j["title"])]  # the same rule as sources.fetch_companies
    count = Counter(j["location_full"][:PLACE_LENGTH].strip(" ,;") for j in remote)
    del count[""]
    return {"jobs": len(remote), "places": sorted(sorted(count, key=lambda p: (-count[p], p))[:MOST_PLACES])}


def new_company(name, kind, slug, jobs, today):
    """An entry for a page that was just read, or None when it has no remote job."""
    own = Counter(j["company"] for j in jobs if j["company"]).most_common(1)  # some pages give their company's name themselves
    there = what_is_there(jobs)
    name = " ".join((own[0][0] if own else name or boards.title_of(slug)).split())[:NAME_LENGTH]
    return {"name": name, "url": address(kind, slug), **there, "tried": today.isoformat()} if there["jobs"] else None


def refused(new, old):
    """Why this copy must not replace the last one, or an empty string."""
    now, before = (sum(c["jobs"] > 0 for c in x.values()) for x in (new, old))
    if not now:
        return "No company with a remote job was found"
    return f"Only {now} companies with remote jobs, where the last copy had {before}" if now * 2 < before or len(new) * 2 < len(old) else ""


# ---------- one run ----------

def settle(known, answers, today):
    """Takes in what the known pages said. Returns the keys of the pages to drop."""
    drop = []
    for kind in {k[0] for k in answers}:
        mine = {k: a for k, a in answers.items() if k[0] == kind}
        good = [k for k, (state, _) in mine.items() if state == "ok"]
        gone = [k for k, (state, _) in mine.items() if state == "gone"]
        had = [k for k in good if known[k]["jobs"]]
        if len(had) >= 3 and not any(mine[k][1] for k in had):
            good = []  # every page empty at once is a change of the site, not of the companies
        for k in good:
            c, there = known[k], what_is_there(mine[k][1])
            c.update(there)
            c.pop("gone", None)
            if there["jobs"]:
                c.pop("idle", None)
            elif days_since(c.setdefault("idle", today.isoformat()), today) is None:
                c["idle"] = today.isoformat()
            elif days_since(c["idle"], today) >= IDLE_DAYS:
                drop.append(k)
        if len(gone) > len(good):
            continue  # more pages missing than there: the site is in trouble, so this run doesn't count
        for k in gone:
            old = known[k].get("gone")
            since, runs = old if isinstance(old, list) and len(old) == 2 and isinstance(old[1], int) and days_since(old[0], today) is not None else (today.isoformat(), 0)
            known[k]["gone"] = [since, runs + 1]
            if runs + 1 >= GONE_RUNS and days_since(since, today) >= GONE_DAYS:
                drop.append(k)
    return drop


def linked(jobs):
    """{page key: (kind, slug, company)} for the careers pages these jobs link to."""
    out = {}
    own = companies.pages_in([{**j, "description": ""} for j in jobs])
    for url, name in [*own.items(), *companies.pages_in(jobs).items()]:
        kind, slug = boards.read_board(url)
        if url not in own:  # a page that is only named in a text can be another company's
            bare, names = re.sub(r"[^a-z0-9]", "", slug.lower()), finder.slugs(name)
            name = name if names and (names[0] in bare or bare in names[0]) else ""
        out.setdefault((kind, slug.lower()), (kind, slug, name))
    return out


def look_up(pages, todo, end):
    """Looks for companies by name, as finder.look does. Returns ([(name, kind, slug, jobs)], names that were looked up everywhere)."""
    found, done, matched = [], {kind: [] for kind in finder.LISTS}, set()

    def work(kind):
        for name, jobs in todo:
            if time.monotonic() >= end:
                return
            for slug in finder.slugs(name) if name not in matched else []:
                state, there = pages.read(kind, slug, name)
                if state == "skipped":
                    return
                if there and finder.match(kind, slug, there, jobs):  # without a job in common it may be a namesake's page
                    matched.add(name)
                    found.append((name, kind, slug, there))
                    break
            done[kind].append(name)
    for _ in until(end, [(kind, lambda k=kind: work(k)) for kind in done]):
        pass
    asked = [set(list(names)) for kind, names in done.items() if pages.bad[kind] < TIRED]
    return list(found), set.intersection(*asked) if asked else set()


def update(old, minutes, today, notes):
    """The new {page key: company} and {name or page: day it was looked up}."""
    start = time.monotonic()
    by = lambda share: start + minutes * 60 * share
    known, pages = {k: dict(c) for k, c in old["companies"].items()}, Pages()
    looked = {name: day for name, day in old["looked"].items() if 0 <= days_since(day, today) < AGAIN}
    jobs = read_sites(by(0.3), notes)

    # The pages in the file, longest unread first, so that all get their turn even when there is no time for all.
    turns = mixed(sorted(known, key=lambda k: (str(known[k].get("tried", "")), k)), lambda k: k[0])
    answers = {k: a for k, a, problem in until(by(0.7), [(k, lambda k=k: pages.read(k[0], boards.read_board(known[k]["url"])[1], known[k]["name"])) for k in turns]) if not problem}
    for k, (state, _) in answers.items():
        if state != "skipped":
            known[k]["tried"] = today.isoformat()
    drop = settle(known, answers, today)
    for k in drop:
        looked[known.pop(k)["url"]] = today.isoformat()
    states = Counter(state for state, _ in answers.values())
    notes.append(f"{len(old['companies'])} known pages: {states['ok']} read, {states['gone']} missing, {len(old['companies']) - states['ok'] - states['gone']} without an answer or left for the next run, {len(drop)} dropped")

    # Pages that jobs link to.
    links = linked(jobs)
    fresh = mixed([k for k, (kind, slug, _) in links.items() if k not in known and k not in drop and address(kind, slug) not in looked], lambda k: k[0])
    added = 0
    for k, answer, problem in until(by(0.85), [(k, lambda k=k: pages.read(*links[k])) for k in fresh]):
        state, there = ("failed", []) if problem else answer
        kind, slug, name = links[k]
        company = new_company(name, kind, slug, there, today) if state == "ok" else None
        if company:
            known[k] = company
            added += 1
        elif state in ("ok", "gone"):
            looked[address(kind, slug)] = today.isoformat()
    notes.append(f"{len(links)} careers pages linked from jobs, {len(fresh)} of them new, {added} added")

    # Companies that no link was found for, those with most jobs first.
    have = {finder.plain(c["name"]) for c in known.values()} | {finder.plain(name) for _, _, name in links.values()}
    todo = {}
    for j in jobs:
        name = finder.plain(j["company"])
        if name not in have and name not in looked and finder.slugs(j["company"]):
            todo.setdefault(name, []).append({**j, "id": j["url"]})
    names = {name: some[0]["company"] for name, some in todo.items()}
    order = sorted(todo, key=lambda n: (-len(todo[n]), n))
    found, asked = look_up(pages, [(names[n], sorted(todo[n], key=lambda j: -len(j["description"]))[:8]) for n in order], by(1))
    added = 0
    for name, kind, slug, there in found:
        company = new_company(name, kind, slug, there, today)
        if company and (kind, slug.lower()) not in known:
            known[kind, slug.lower()] = company
            added += 1
    looked.update({finder.plain(name): today.isoformat() for name in asked})
    notes.append(f"{len(todo)} company names without a page, {len(asked)} looked up, {len(found)} found, {added} added")
    return known, looked


def as_file(known, looked, made_at):
    days = {}
    for name, day in sorted(looked.items(), key=lambda x: (x[1], x[0]), reverse=True)[:MOST_LOOKED]:
        days.setdefault(day, []).append(name)
    data = {"version": 1, "made_at": made_at, "companies": sorted(known.values(), key=lambda c: (c["name"].lower(), c["url"])),
            "looked": {day: sorted(names) for day, names in sorted(days.items())}}
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description="Updates the company database.")
    ap.add_argument("out")
    ap.add_argument("--known", help="the last companies.json")
    ap.add_argument("--minutes", type=float, default=MINUTES, help=f"time for the whole run, {MINUTES} unless given")
    args = ap.parse_args(argv)
    notes, now, start = [], datetime.now(timezone.utc), time.monotonic()
    old = load(args.known) if args.known else None
    if not old:
        print("The last copy can't be used, so this starts from nothing" if args.known else "No last copy, so this starts from nothing")
        old = {"companies": {}, "looked": {}}
    known, looked = update(old, args.minutes, now.date(), notes)
    for note in notes:
        print(" ".join(note.split()))
    problem = refused(known, old["companies"])
    if problem:
        print(f"Nothing written. {problem}", file=sys.stderr)
        return 1
    text, out = as_file(known, looked, now.strftime("%Y-%m-%dT%H:%M:%SZ")), Path(args.out)
    part = out.with_name(out.name + ".part")
    part.write_text(text, encoding="utf-8")
    os.replace(part, out)
    print(f"{len(known)} companies with {sum(c['jobs'] for c in known.values())} remote jobs, {len(text.encode()) // 1024} KB, in {time.monotonic() - start:.0f} seconds")
    return 0


if __name__ == "__main__":
    sys.exit(main())
