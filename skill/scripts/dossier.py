"""Dossier for Claude: the parts of Dossier that are better done by a program than by an AI.

python3 dossier.py [--data folder] <command>       python3 dossier.py <command> --help

It finds and scores jobs, makes the resume files, checks texts against the person's profile, and keeps the list of what was sent.
Claude does the rest: the writing, the forms and the questions. Everything is kept in plain files in one folder, and nothing is ever sent from here.
"""
import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE if (HERE / "app").is_dir() else HERE.parent.parent))  # the packed skill has app/ beside this file, the repository two folders up
from app import apply, boards, core, docx, pdf, resume, sources, writer  # noqa: E402
from app.db import Store, now, twin_key, url_key  # noqa: E402

TEXTS = ("first_name", "last_name", "full_name", "email", "phone", "street", "postcode", "city", "region", "country", "linkedin", "github", "website",
         "headline", "intro", "summary", "availability")
GROUPS = {"experience": ("title", "place", "dates", "bullets*", "skills*"), "projects": ("name", "summary", "link", "skills*"),
          "education": ("title", "place", "dates", "notes"), "languages": ("name", "level")}
WISHES = ("titles", "keywords", "searches", "job_types", "regions", "exclude")
STATES = ("filled", "sent", "unsure", "stopped", "interview", "offer", "rejected")
SENT = ("sent", "unsure", "interview", "offer", "rejected")  # "unsure" counts, because it may have arrived
KEEP = 300  # jobs kept from searches


class Stop(Exception):
    """Something the person or Claude has to settle first."""


# ---------- the files ----------

def strings(value):
    return [x for x in (" ".join(str(v).split()) for v in (value if isinstance(value, list) else [])) if x]


def text(value):
    return "" if value is None or isinstance(value, (dict, list)) else str(value).strip()


def posting(url):
    """One posting has one id, whichever of its addresses was saved."""
    return apply.posting_id(re.sub(r"/(apply|application)/?(?=\?|$)", "", apply.plain_url(url)))


def tidy(raw):
    """A profile in the shape the rest of Dossier expects, whatever was left out."""
    raw = raw if isinstance(raw, dict) else {}
    out = {k: text(raw.get(k)) for k in TEXTS}
    out["full_name"] = out["full_name"] or " ".join(x for x in (out["first_name"], out["last_name"]) if x)
    try:
        out["years_experience"] = max(0.0, min(60.0, float(raw.get("years_experience") or 0)))
    except (TypeError, ValueError):
        out["years_experience"] = 0.0
    out["skills"] = strings(raw.get("skills"))
    for group, keys in GROUPS.items():
        rows = [r for r in (raw.get(group) if isinstance(raw.get(group), list) else []) if isinstance(r, dict)]
        rows = [{k.rstrip("*"): strings(r.get(k[:-1])) if k.endswith("*") else text(r.get(k)) for k in keys} for r in rows]
        out[group] = [r for r in rows if any(r.values())]
    said = raw.get("facts") if isinstance(raw.get("facts"), dict) else {}
    out["facts"] = {"work_in": strings(said.get("work_in")), **{k: text(said.get(k)) for k in ("pay", "start", "adult")}}
    wish = raw.get("preferences") if isinstance(raw.get("preferences"), dict) else {}
    out["preferences"] = {**{k: strings(wish.get(k)) for k in WISHES}, "elsewhere": wish.get("elsewhere") is not False}
    limits = raw.get("limits") if isinstance(raw.get("limits"), dict) else {}
    out["limits"] = {k: limits[k] if type(limits.get(k)) is int and limits[k] >= 0 else usual for k, usual in (("per_day", 10), ("company_days", 15))}
    return out


class Desk:
    def __init__(self, folder):
        self.folder = Path(folder).expanduser()

    def read(self, name, empty):
        path = self.folder / name
        if not path.exists():
            return empty
        try:
            found = json.loads(path.read_text(encoding="utf-8"))
        except ValueError as e:
            raise Stop(f"{path} isn't valid JSON: {e}")
        if type(found) is not type(empty):
            raise Stop(f"{path} should hold a {'list' if isinstance(empty, list) else 'JSON object'}")
        return found

    def write(self, name, value):
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self.folder / name
        part = path.with_name(name + ".part")
        part.write_text(json.dumps(value, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        part.replace(path)
        return path

    @property
    def profile(self):
        found = self.read("profile.json", {})
        if not found:
            raise Stop(f"There is no profile in {self.folder}. Make one first, as references/profile.md explains")
        return tidy(found)

    def job(self, ref):
        jobs = self.read("jobs.json", {})
        if ref not in jobs:
            raise Stop(f"No job {ref}. `jobs` lists them, `add` adds one")
        return jobs[ref]

    def add(self, found, profile):
        """Scores jobs and keeps them. Returns their ids, best first."""
        jobs, ids = self.read("jobs.json", {}), []
        twins = {twin_key(j["title"], j["company"]): i for i, j in jobs.items()}
        for j in found:
            if not j.get("title") or not re.match(r"https?://", j.get("url") or ""):
                continue
            ref = hashlib.sha256(url_key(j["url"]).encode()).hexdigest()[:8]
            ref = ref if ref in jobs else twins.get(twin_key(j["title"], j["company"]), ref)
            old = jobs.get(ref, {})
            row = {k: j.get(k) or old.get(k) or "" for k in ("source", "title", "company", "url", "location", "location_full", "job_type", "posted", "description")}
            score, reasons, blocked = core.score_job(row, profile)
            jobs[ref] = {**row, "score": score, "reasons": reasons, "blocked": blocked, "found_at": old.get("found_at") or now()}
            twins[twin_key(row["title"], row["company"])] = ref
            ids.append(ref)
        ids = sorted(dict.fromkeys(ids), key=lambda i: (jobs[i]["blocked"], -jobs[i]["score"]))
        used = {a["job"] for a in self.read("applications.json", [])}
        order = sorted(jobs, key=lambda i: (i not in used, i not in ids[:50], jobs[i]["blocked"], -jobs[i]["score"]))
        self.write("jobs.json", {i: jobs[i] for i in order[:max(KEEP, len(used))]})
        return ids


def show(desk, ids, most, each=0):
    """each: how many of one company to show, so that a company with a hundred openings doesn't fill the list."""
    jobs, state = desk.read("jobs.json", {}), {a["job"]: a["state"] for a in desk.read("applications.json", [])}
    shown, seen = [], {}
    for i in ids:
        name = (jobs.get(i) or {}).get("company", "").lower()
        if i in jobs and not jobs[i]["blocked"] and len(shown) < most and not (each and name and seen.get(name, 0) >= each):
            seen[name] = seen.get(name, 0) + 1
            shown.append(i)
    for i in shown:
        j = jobs[i]
        print(f"\n{i}  {j['score']}/100  {j['title']}  |  {j['company'] or 'company not named'}  |  {j['location'] or 'place not given'}" + (f"  |  {state[i]}" if i in state else ""))
        print("   " + "; ".join(f"{r['points']:+d} {r['text']}" if r["points"] else r["text"] for r in j["reasons"]))
        print("   " + j["url"])
    hidden = sum(1 for i in ids if i in jobs and jobs[i]["blocked"])
    print(f"\n{len(shown)} shown of {len(ids)}." + (f" {hidden} are closed to this person or hold an excluded word." if hidden else ""))


# ---------- commands ----------

def restore(desk, args):
    """The profile, answers and sent applications out of a backup from the Dossier app or extension."""
    try:
        data = json.loads(Path(args.file).read_text(encoding="utf-8"))
        tables = data["tables"] if data.get("app") == "dossier" else None
        store = {r["name"]: json.loads(r["value"]) for r in tables["store"] if r["name"] in ("profile",)}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        raise Stop("That isn't a Dossier backup. In Dossier it's under Settings, Save a backup")
    if (desk.folder / "profile.json").exists() and not args.replace:
        raise Stop(f"{desk.folder} already has a profile. Add --replace to overwrite it")
    desk.write("profile.json", tidy(store.get("profile")))
    answers = [{"question": a["question"], "answer": a["answer"]} for a in tables.get("answers", []) if a.get("answer")]
    desk.write("answers.json", answers)
    jobs, sent = desk.read("jobs.json", {}), desk.read("applications.json", [])
    known = {a["posting"] for a in sent}
    states = {"applied": "sent", "interview": "interview", "offer": "offer", "rejected": "rejected"}
    doubtful = {a["job_id"] for a in tables.get("applications", []) if a.get("state") in ("unsure", "submitting")}  # may have arrived
    for j in tables.get("jobs", []):
        state = states.get(j.get("status")) or ("unsure" if j.get("id") in doubtful else None)
        if state and j.get("url") and posting(j["url"]) not in known:
            ref = hashlib.sha256(url_key(j["url"]).encode()).hexdigest()[:8]
            sent.append({"job": ref, "title": j["title"], "company": j.get("company") or "", "url": j["url"], "posting": posting(j["url"]), "state": state, "at": j.get("applied_at") or j.get("created_at") or now(), "note": "From Dossier"})
    desk.write("applications.json", sent)
    desk.write("jobs.json", jobs)
    print(f"Took over the profile, {len(answers)} answers and {len(sent)} earlier applications into {desk.folder}")


def profile(desk, args):
    """What the profile holds and what is still missing."""
    p = desk.profile
    needed = [("full_name", "their name"), ("email", "an email address"), ("phone", "a phone number"), ("city", "the city they live in"), ("country", "the country they live in"), ("skills", "their skills")]
    missing = [why for key, why in needed if not p[key]]
    if not p["experience"] and not p["projects"]:
        missing.append("past jobs or projects")
    if not p["preferences"]["titles"]:
        missing.append("the job titles they want (preferences.titles)")
    ask = [why for key, why in (("work_in", "countries where they may work without a visa (facts.work_in)"), ("pay", "the pay they expect (facts.pay)"),
                                ("start", "when they can start, or their notice period (facts.start)"), ("adult", "whether they are 18 or older (facts.adult)")) if not p["facts"][key]]
    print(writer.facts(p))
    print(f"\nLooking for: {', '.join(p['preferences']['titles']) or 'not said'}")
    print("MISSING, needed before applying: " + ("; ".join(missing) or "nothing"))
    print("FORMS OFTEN ASK, only the person can say: " + ("; ".join(ask) or "all answered"))


def find(desk, args):
    """Reads the job sites and careers pages Dossier knows, and scores what they list."""
    p = desk.profile
    wish = p["preferences"]
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) if sys.version_info >= (3, 10) else tempfile.TemporaryDirectory() as temp:
        store = Store(temp)
        want = {"searches": wish["searches"] or wish["titles"], "job_types": wish["job_types"], "country": p["country"], "regions": wish["regions"],
                "elsewhere": wish["elsewhere"], "boards": args.board, "store": store, "practice": False}
        plan = [(name, lambda f=f: f(want)) for key, (name, f) in sources.FEEDS.items() if sources.LOCAL.get(key, p["country"]) == p["country"]]
        for b in args.board:
            if not sources.read_board(b):
                raise Stop(f"{b} isn't a careers page Dossier can read. It works with {sources.KNOWN}")
            plan.append((sources.read_board(b)[1], lambda b=b: sources.fetch_board(b)))
        rows = []
        reading = threading.Thread(target=lambda: [rows.append(row) for row in sources.read_all(plan)], daemon=True)  # so a slow site costs only itself
        reading.start()
        reading.join(args.seconds)
        got = list(rows)
        store.con.close()
    found = [j for _, jobs, _ in got for j in jobs]
    quiet = [name for name, _, error in got if error]
    late = sorted({name for name, _ in plan} - {name for name, _, _ in got})
    if quiet:
        print(f"{len(quiet)} of {len(plan)} sources couldn't be reached from here: {', '.join(quiet)}")
    if late:
        print(f"Not finished after {args.seconds} seconds: {', '.join(late)}. A larger --seconds waits longer")
    if not found:
        raise Stop("Nothing could be read. This place may have no access to the job sites. Search the web for jobs instead, and put the good ones in with `add`")
    show(desk, desk.add(found, p), args.most, 3)


def add(desk, args):
    """Adds one job by its address. The text comes from the careers page when Dossier can read it, or else from --text."""
    row, found = {"title": args.title, "company": args.company, "location": args.location, "source": "Added", "url": args.url, "job_type": "", "posted": "", "location_full": ""}, None
    board = boards.read_board(args.url)
    if args.text:
        row["description"] = Path(args.text).read_text(encoding="utf-8")
    elif board:
        try:
            found = next((j for j in boards.fetch_board(args.url) if posting(j["url"]) == posting(args.url)), None)
        except Exception as e:
            print(f"The careers page couldn't be read ({type(e).__name__}: {e})")
    if found:
        row = {**found, **{k: v for k, v in (("title", args.title), ("company", args.company), ("location", args.location)) if v}}
    if not re.match(r"https?://", args.url) or not row["title"] or not row.get("description"):
        raise Stop("Open the page, save the job's full text in a file, and add it with --title, --company, --location and --text")
    ref = desk.add([row], desk.profile)[0]
    show(desk, [ref], 1)
    if desk.job(ref)["blocked"]:
        print(f"{ref}  {row['title']}: " + "; ".join(r["text"] for r in desk.job(ref)["reasons"] if not r["points"]))


def jobs(desk, args):
    """Lists the jobs kept so far, or prints one with its full text."""
    if args.job:
        j = desk.job(args.job)
        print(f"{j['title']} at {j['company']}, {j['location_full'] or j['location'] or 'place not given'}\n{j['url']}\n")
        if writer.own_words(j["description"]):
            print("THE EMPLOYER ASKS FOR ANSWERS WITHOUT AI. Tell the person, and let them write the answers and the letter themselves.\n")
        print(j["description"])
        return
    kept = desk.read("jobs.json", {})
    show(desk, sorted(kept, key=lambda i: (kept[i]["blocked"], -kept[i]["score"])), args.most)


def cv(desk, args):
    """Makes the PDF and Word resume for a job. Claude's own wording goes in with --edit and is checked line by line."""
    p, j = desk.profile, desk.job(args.job) if args.job != "general" else None
    choices, bad = {}, []
    made = resume.build(j, p)
    lines = writer.cv_lines(made, p)
    if args.edit:
        raw = Path(args.edit).read_text(encoding="utf-8")
        choices, bad = writer.read_cv(raw, j or {}, p, lines)
        if choices is None:
            raise Stop("--edit takes a JSON file: {\"headline\": \"\", \"summary\": \"\", \"lines\": [{\"n\": 1, \"text\": \"\"}], \"hide\": [], \"show\": []}")
        items = made["notes"]["kept"] + made["notes"]["left_out"]
        for key in ("hide", "show"):
            wanted = strings((writer.parse(raw) or {}).get(key))
            choices[key] = [x["id"] for x in items if x["name"] in wanted]
            bad += [f"{key}: there is no “{w}” in the profile" for w in wanted if w not in {x["name"] for x in items}]
        made = resume.build(j, p, choices)
    odd = resume.check_facts(made["doc"], p, choices)
    if odd:
        raise Stop("These parts of the resume can't be traced to the profile: " + "; ".join(map(str, odd)))
    folder = desk.folder / "files"
    folder.mkdir(parents=True, exist_ok=True)
    for ext, render in (("pdf", pdf.render), ("docx", docx.render)):
        try:
            data = render(made["doc"])
        except pdf.Unsupported:
            print("The PDF can't show this alphabet, so use the Word file")
            continue
        path = folder / resume.filename(j, p, ext)
        path.write_bytes(data)
        print(path)
    notes = made["notes"]
    if notes["compare"]:
        c = notes["compare"]
        for title, key in (("In both the post and the profile", "matched"), ("Close to what the post asks", "related"), ("Asked for, not in the profile", "missing")):
            if c[key]:
                print(f"{title}: " + ", ".join(f"{m['skill']} ({m['level']})" for m in c[key]))
    if notes["left_out"]:
        print("Left out: " + "; ".join(f"{x['name']} ({x['why']})" for x in notes["left_out"]))
    for tip in notes["tips"]:
        print("Tip: " + tip)
    if bad:
        print("\nNOT USED, because the profile doesn't back it up or doesn't have it. Change these and run it again:\n- " + "\n- ".join(bad))
    if not args.edit:
        print(f"\nHeadline: {made['doc']['headline'] or '(none)'}\nLines that may be reworded with --edit:")
        for n, line in enumerate(lines, 1):
            print(f"{n}. [{line['about']}] {line['text']}")


def check(desk, args):
    """Lists what a letter or an answer claims that the profile doesn't back up."""
    p, j = desk.profile, desk.job(args.job)
    words = Path(args.file).read_text(encoding="utf-8")
    if not words.strip():
        raise Stop("That file is empty")
    # A greeting, a signature, contact details and what the person answered earlier are theirs to say.
    own = "\n".join([writer.facts(p), *(p[k] for k in TEXTS[:13]), *(text(a.get("answer")) for a in desk.read("answers.json", []) if isinstance(a, dict))])
    wrong = writer.problems(words, own, j, p)
    print(f"{len(words.split())} words, {len(words.strip())} characters")
    if wrong:
        raise Stop("NOT IN THE PROFILE: " + "; ".join(wrong) + "\nFine only where the text says the person hasn't done it, or speaks of the company's own work. "
                   "Otherwise reword it, or ask the person whether it's true and add it to the profile first")
    print("Nothing in it goes beyond the profile")


def _company(name):
    return re.sub(r"\W+|\b(inc|llc|ltd|gmbh|sas|bv|plc|corp)\b", "", (name or "").lower())


def before(desk, args):
    """Whether this job may be applied to now. Run it before opening a form, and again before sending it."""
    j, limits, sent = desk.job(args.job), desk.profile["limits"], [a for a in desk.read("applications.json", []) if a["state"] in SENT]
    same = next((a for a in sent if a["posting"] == posting(j["url"]) or a["job"] == args.job), None)
    if same:
        raise Stop(f"STOP: already applied on {same['at'][:10]} (marked {same['state']}). Never send it twice")
    stamp = lambda **ago: (datetime.now(timezone.utc) - timedelta(**ago)).strftime("%Y-%m-%dT%H:%M:%SZ")
    today = [a for a in sent if a["at"] >= stamp(hours=24)]
    if len(today) >= limits["per_day"]:
        raise Stop(f"STOP: {len(today)} applications in the last 24 hours, and the person's limit is {limits['per_day']}")
    near = next((a for a in sent if _company(j["company"]) and _company(a["company"]) == _company(j["company"]) and a["at"] >= stamp(days=limits["company_days"])), None)
    if near:
        raise Stop(f"ASK FIRST: they applied to {near['company']} on {near['at'][:10]} for {near['title']}. Send this one only if the person says so")
    if any(re.search(r"(^|\.)" + re.escape(site) + "$", (re.match(r"https?://([^/:]+)", j["url"]) or [0, ""])[1]) for site in ("linkedin.com", "indeed.com", "glassdoor.com", "ziprecruiter.com")):
        raise Stop("STOP: this site bans automation and could close the person's account. Look for the same job on the company's own careers page")
    print(f"Go ahead. {len(today)} of {limits['per_day']} sent in the last 24 hours")


def record(desk, args):
    """Notes what became of an application."""
    j, rows = desk.job(args.job), desk.read("applications.json", [])
    old = next((a for a in rows if a["job"] == args.job), None)
    if old and old["state"] in SENT and args.state in ("filled", "stopped"):
        raise Stop(f"It's already marked {old['state']}")
    at = old["at"] if old and old["state"] in SENT else now()  # an interview doesn't change the day it was sent
    row = {"job": args.job, "title": j["title"], "company": j["company"], "url": j["url"], "posting": posting(j["url"]), "state": args.state, "at": at, "note": args.note or (old or {}).get("note", "")}
    desk.write("applications.json", [a for a in rows if a["job"] != args.job] + [row])
    print(f"{j['title']} at {j['company']}: {args.state}")


def applications(desk, args):
    """Lists the applications, newest first."""
    rows = sorted(desk.read("applications.json", []), key=lambda a: a["at"], reverse=True)
    for a in rows:
        print(f"{a['at'][:10]}  {a['state']:<9}  {a['job']}  {a['title']}  |  {a['company']}" + (f"  |  {a['note']}" if a["note"] else ""))
    print(f"{len(rows)} in all")


def main(argv=None):
    top = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    top.add_argument("--data", default="dossier-data", help="the person's Dossier folder (default: dossier-data)")
    menu = top.add_subparsers(dest="command", required=True)

    def command(name, run, *options):
        sub = menu.add_parser(name, help=run.__doc__, description=run.__doc__)
        for names, settings in options:
            sub.add_argument(*names.split(), **settings)
        sub.set_defaults(run=run)
    one, most = ("job", {"help": "the job's id"}), ("--most", {"type": int, "default": 20})
    command("restore", restore, ("file", {}), ("--replace", {"action": "store_true"}))
    command("profile", profile)
    command("find", find, ("--seconds", {"type": int, "default": 100}), most, ("--board", {"action": "append", "default": [], "help": "also read this careers page"}))
    command("add", add, ("url", {}), *((f"--{k}", {"default": ""}) for k in ("title", "company", "location")), ("--text", {"help": "a file with the job's text"}))
    command("jobs", jobs, ("job", {"nargs": "?"}), most)
    command("resume", cv, ("job", {"help": "the job's id, or: general"}), ("--edit", {"help": "a JSON file with new wording"}))
    command("check", check, one, ("file", {}))
    command("before", before, one)
    command("record", record, one, ("state", {"choices": STATES}), ("--note", {"default": ""}))
    command("applications", applications)
    args = top.parse_args(argv)
    try:
        args.run(Desk(args.data), args)
    except BrokenPipeError:
        raise
    except (Stop, OSError) as e:
        print(e)
        return 1
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")  # Windows consoles
    try:
        code = main()
        sys.stdout.flush()
    except BrokenPipeError:  # whoever read the output has seen enough
        code = 0
    os._exit(code)  # a site that is still being read must not hold this up
