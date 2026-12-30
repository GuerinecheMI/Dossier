"""How strong a resume is for one job, and better wordings for its lines, each to accept or decline.

The score is Dossier's own estimate, made of parts that each say what they looked at. No employer uses it. Suggestions come from two places:
simple rules here, which work without an AI, and the AI when the person asks for it. Nothing changes until the person accepts it.
"""
import hashlib
import json
import re

from . import core, pdf, resume, skills, writer

WEAK = re.compile(r"^(?:i was |was |been |i am |being )?(responsible for|in charge of|tasked with|duties (?:included|include|were):?|my (?:role|job|task) was(?: to)?)\b\s*|^(?:i|we) (?=[a-z]+)", re.I)
# Said as something done. Only these are turned round: a guess at an unknown verb could be wrong English.
DONE = dict(x.split(":") for x in """administering:administered analysing:analysed analyzing:analyzed answering:answered assembling:assembled auditing:audited
automating:automated building:built calibrating:calibrated checking:checked cleaning:cleaned coding:coded collecting:collected configuring:configured
coordinating:coordinated creating:created debugging:debugged delivering:delivered deploying:deployed designing:designed developing:developed diagnosing:diagnosed
documenting:documented drafting:drafted editing:edited fixing:fixed handling:handled implementing:implemented improving:improved installing:installed
integrating:integrated investigating:investigated keeping:kept leading:led maintaining:maintained making:made managing:managed measuring:measured
migrating:migrated monitoring:monitored operating:operated organising:organised organizing:organized planning:planned preparing:prepared processing:processed
producing:produced programming:programmed proofreading:proofread publishing:published recording:recorded repairing:repaired replacing:replaced researching:researched
resolving:resolved reviewing:reviewed running:ran scheduling:scheduled selling:sold sending:sent solving:solved supervising:supervised supporting:supported
teaching:taught testing:tested tracking:tracked training:trained translating:translated troubleshooting:troubleshot updating:updated upgrading:upgraded
writing:wrote""".split())
PAIRED = re.compile(r"^(\w+ing)((?:, \w+ing)*(?:,? and \w+ing)?)\b", re.I)  # "installing and configuring"
SOME = 0.4  # as many lines with a number as anybody can be expected to have


# ---------- the score ----------

def _strings(doc):
    out = [doc["headline"]]
    for s in doc["sections"]:
        out += s["paragraphs"] + [x["text"] for x in s["lines"]]
        for e in s["entries"]:
            out += [e["title"], e["text"], *e["bullets"]]
    return [x for x in out if x]


def _lines(doc):
    return [t for s in doc["sections"] if s["title"] in ("Projects", "Experience") for e in s["entries"] for t in ([e["text"]] if e["text"] else []) + e["bullets"]]


def _few(names, most=4):
    return ", ".join(names[:most]) + (f" and {len(names) - most} more" if len(names) > most else "")


def _skills(doc, job):
    levels = {name: level for level, names in skills.read_post(job).items() for name in names}
    if not levels:
        return None
    text = "\n".join(_strings(doc) + [p for s in doc["sections"] if s["title"] == "Languages" for p in s["paragraphs"]])
    here, said = set(skills.find_skills(text)), skills.spellings(job)
    near = set().union(*(skills.related(x) for x in here)) if here else set()
    got = total = 0
    shown, other, missing = [], [], []
    for name, level in levels.items():
        weight = 3 if level == "required" else 1
        total += weight
        if name in here:
            exact = [x for x in said.get(skills.meaning(name), []) if core.has_term(x, text)] or not said.get(skills.meaning(name))
            got += weight * (1 if exact else 0.8)
            (shown if exact else other).append(name)
        elif name in near:
            got += weight / 2
            shown.append(name)
        else:
            missing.append(name)
    seen = len(shown) + len(other)
    say = (f"{seen} of the {len(levels)}" if missing else f"All {len(levels)}") + " skills the post names can be seen on the page." if len(levels) > 1 else \
        f"The one skill the post names {'is' if seen else 'is not'} on the page."
    say += f" Under another name than the post's: {_few(other)}." if other else ""
    say += "" if len(levels) == 1 else f" Not there: {_few(missing)}." if missing else ""
    return got / total, say


def _headline(doc, job):
    head, wanted = doc["headline"], core.role_of(job["title"])
    if not head:
        return 0, "There is no headline. A few words that name your field help a reader place you."
    mine = core.role_of(head)
    words = {w for w in re.findall(r"[^\W\d_]{4,}", job["title"].lower()) if w not in resume.GENERIC}
    if set(mine) & set(wanted) or any(w[:6] in head.lower() for w in words):
        return 1, "Your headline names the kind of work this job is."
    if core.TECHNICAL & set(mine) and core.TECHNICAL & set(wanted):
        return 0.6, "Your headline is close to this job, but doesn't name its kind of work."
    return 0.3, "Your headline doesn't say that you do this kind of work. Change it if you do."


def _whole(doc, profile):
    lacks = [say for key, say in (("email", "an email address"), ("phone", "a phone number"), ("city", "your city")) if not profile.get(key)]
    if not any(profile.get(k) for k in ("linkedin", "github", "website")):
        lacks.append("a link to your work")
    if not any(s["title"] == "Summary" for s in doc["sections"]):
        lacks.append("a short summary")
    jobs = [e for s in doc["sections"] if s["title"] == "Experience" for e in s["entries"]]
    if any(not e["side"] for e in jobs):
        lacks.append("dates for every job")
    if any(not e["bullets"] for e in jobs):
        lacks.append("what you did in every job")
    return 1 - len(lacks) / 7, "Everything a recruiter looks for is there." if not lacks else "Missing: " + ", ".join(lacks) + "."


def _share(lines, good):
    return sum(map(bool, map(good, lines))) / len(lines) if lines else 0


def weak(line):
    return bool(WEAK.match(line))


def score(job, made, profile):
    """{"score": 0 to 100, "parts": [{"name", "got", "of", "say"}]}. What can't be judged is left out, not counted against anybody."""
    doc, lines, parts = made["doc"], _lines(made["doc"]), []

    def add(name, of, found):
        if found:
            parts.append({"name": name, "of": of, "got": round(of * max(0, min(1, found[0]))), "say": found[1]})
    add("Skills from the post", 40, _skills(doc, job))
    add("Headline", 10, _headline(doc, job))
    if lines:
        counted, openers = [x for x in lines if writer._numbers(x)], [x for x in lines if weak(x)]
        add("Numbers", 15, (_share(lines, writer._numbers) / SOME, f"{len(counted)} of your {len(lines)} lines say how many, how much or how long."
                            + ("" if len(counted) >= SOME * len(lines) else " Add a number where you know it.")))
        long = [x for x in lines if not 5 <= len(x.split()) <= 35]
        add("Clear lines", 15, (1 - (len(openers) + len(long)) / len(lines), "Your lines start with what you did and are easy to read." if not openers + long else
                                " ".join(x for x in (openers and f"{len(openers)} could start with what you did.", long and f"{len(long)} {'is' if len(long) == 1 else 'are'} very short or very long.") if x)))
    else:
        add("Numbers", 15, (0, "There are no lines about your work yet."))
        add("Clear lines", 15, (0, "Add projects or jobs to your profile, with a line on what you did."))
    add("Complete", 15, _whole(doc, profile))
    try:
        pages = pdf.page_count(doc)
        add("Length", 5, (1 if pages < 3 else 0, f"{pages} page{'s' if pages > 1 else ''}." + (" Two is as much as most people read." if pages > 2 else "")))
    except pdf.Unsupported:  # another alphabet: the length isn't known
        pass
    return {"score": round(100 * sum(p["got"] for p in parts) / sum(p["of"] for p in parts)), "parts": parts}


# ---------- suggestions without an AI ----------

def _opening(line):
    """The line said as something done, or the line as it is."""
    m = WEAK.match(line)
    if not m:
        return line
    rest = line[m.end():]
    if m[1]:
        verbs = PAIRED.match(rest)
        if not verbs:
            return line
        said = [w.lower() for w in re.findall(r"\w+ing\b", verbs[0])]
        if any(w not in DONE for w in said):
            return line
        rest = re.sub(r"\w+ing\b", lambda v: DONE[v[0].lower()], verbs[0]) + rest[verbs.end():]
    elif rest.split(" ")[0].lower() not in DONE.values():
        return line
    return rest[:1].upper() + rest[1:]


def _wording(line, post):
    """The line with skills named as the post names them, and those names."""
    changed = []
    for _, at, words in reversed(skills._scan_skills(line)):
        new = post.wording(words)
        apart = abs(len(re.sub(r"\W", "", new)) - len(re.sub(r"\W", "", words)))
        if apart > 1 and not core.has_term(new, line) and not re.search(r"[\w-]$", line[:at]):
            line = line[:at] + new + line[at + len(words):]
            changed.append(new)
    return line, changed[::-1]


def plain(job, lines):
    """[{"line", "new", "why"}] from rules alone: the same facts, said better."""
    post, out = resume.Post(resume._job(job)), []
    for line in lines:
        started = _opening(line["text"])
        new, names = _wording(started, post)
        if new == line["text"] or writer.problems(new, line["source"], {"title": "", "company": "", "description": ""}):
            continue
        why = ([f"Uses the post's own word: {', '.join(names)}"] if names else []) + (["Starts with what you did"] if started != line["text"] else [])
        out.append({"line": line["text"], "new": new, "why": ". ".join(why)})
    return out


# ---------- what is waiting for an answer ----------

def _kept(store, job_id):
    found = store.rows("SELECT data FROM offers WHERE job_id=?", (job_id,))
    try:
        data = json.loads(found[0]["data"]) if found else {}
    except ValueError:
        data = {}
    return {"ai": data.get("ai") or {}, "declined": data.get("declined") or []}


def _keep(store, job_id, data):
    store.run("INSERT INTO offers VALUES (?,?) ON CONFLICT(job_id) DO UPDATE SET data=excluded.data", (job_id, json.dumps(data, ensure_ascii=False)))


def put(app, job_id, made):
    """Remembers what the AI wrote, for the person to go through. {"headline", "summary", "rewrite"}, as writer.read_cv returns it."""
    with app.store.lock:
        _keep(app.store, job_id, {**_kept(app.store, job_id), "ai": made})


def offers(app, job, made):
    """[{"id", "kind", "about", "before", "after", "why", "by"}] that the person hasn't answered, and how many they declined."""
    from .db import SENT
    if job["status"] in SENT or not made["doc"]["name"]:
        return [], 0
    kept, profile, choices = _kept(app.store, job["id"]), app.profile, made["choices"]
    lines = writer.cv_lines(resume.build(job, profile, {**choices, "rewrite": {}}), profile, short=True)
    taken, ai, found = choices.get("rewrite") or {}, kept["ai"], []
    summary = next((" ".join(s["paragraphs"]) for s in made["doc"]["sections"] if s["title"] == "Summary"), "")

    def add(kind, about, key, before, after, why, by):
        if after and " ".join(after.split()) != before:
            mark = hashlib.sha256("\0".join((kind, key, after)).encode()).hexdigest()[:12]
            found.append({"id": mark, "kind": kind, "about": about, "key": key, "before": before, "after": after, "why": why, "by": by})
    add("headline", "Headline", "", made["doc"]["headline"], ai.get("headline"), "Fits this job more closely", "ai")
    add("summary", "Summary", "", summary, ai.get("summary"), "Fits this job more closely", "ai")
    written = ai.get("rewrite") or {}
    ruled = {x["line"]: x for x in plain(job, lines)}
    for line in {x["text"]: x for x in lines}.values():
        text = line["text"]
        if text in written:
            add("line", line["about"], text, taken.get(text, text), written[text], "Written for this job", "ai")
        elif text in ruled and text not in taken:
            add("line", line["about"], text, text, ruled[text]["new"], ruled[text]["why"], "rules")
    left = [x for x in found if x["id"] not in kept["declined"]]
    return left, len(found) - len(left)


def answer(app, job_id, body):
    """Accepts and declines suggestions. {"accept": [ids], "decline": [ids], "again": true to see the declined ones once more}."""
    with app.store.lock:
        job, made, kept = app.need(job_id), app.resume(job_id), _kept(app.store, job_id)
        yes, no = ([x for x in (body.get(k) if isinstance(body.get(k), list) else []) if isinstance(x, str)][:200] for k in ("accept", "decline"))
        if body.get("again") is True:
            _keep(app.store, job_id, {**kept, "declined": []})
        waiting = {x["id"]: x for x in offers(app, job, made)[0]}
        if any(x not in waiting for x in yes + no):
            raise core.Refused("The resume changed in the meantime. Look at the suggestions again")
        if no:
            _keep(app.store, job_id, {**kept, "declined": list(dict.fromkeys(kept["declined"] + no))[-500:]})
        if yes:
            choices = {**made["choices"], "rewrite": dict(made["choices"].get("rewrite") or {})}
            for x in map(waiting.get, yes):
                if x["kind"] == "line":
                    choices["rewrite"][x["key"]] = x["after"]
                else:
                    choices[x["kind"]] = x["after"]
            app.save_choices(job_id, choices, "Resume suggestion accepted" if len(yes) == 1 else f"{len(yes)} resume suggestions accepted")


def view(app, job, made):
    """What the resume tab shows next to the resume itself."""
    left, declined = offers(app, job, made)
    return {"score": score(job, made, app.profile), "offers": [{k: v for k, v in x.items() if k != "key"} for x in left], "declined": declined}
