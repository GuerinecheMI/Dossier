"""Getting ready for an interview about one job: likely questions with what the person can say, what to ask, and room for their own notes.

It works without an AI, from what the post asks for and what the profile shows. An AI can add questions of its own. What it proposes to say goes
through the same checks as a letter, so nobody is told to claim something they haven't done.
"""
import json
import re

from . import ai, core, skills, terms, writer
from .core import Refused

MOST = 6  # skills asked about
KEPT = 20000  # characters of notes for one question

BY_ROLE = {
    "support": [("Somebody writes: nothing works. What do you ask first?", "Ask what they see, since when, and what changed. Then say how you narrow it down."), ("Tell me about an upset customer you helped.", "")],
    "networking": [("A site has lost its connection. Walk me through what you check, in order.", "Start at the cable and work up: link, address, gateway, name lookup, then the service."), ("How do you change something on a live network without breaking it?", "Name the backup, the quiet hour, the way back and the test afterwards.")],
    "embedded": [("A device resets by itself once a day. How do you find out why?", "Name what you would log and measure first: power, watchdog, memory, then timing."), ("How do you test code that needs real hardware?", "")],
    "security": [("You see a sign-in from a country where you have nobody. What do you do?", "Contain it first, keep the traces, then find out how far it went and who has to know."), ("How do you explain a risk to somebody who isn't technical?", "")],
    "data": [("How do you know that a result is right?", "Name a check you really use: a small case done by hand, a second source, or totals that have to match."), ("Tell me about a dataset that was messier than expected.", "")],
    "software": [("Tell me about a bug that took you long to find.", "Say what you saw, what you ruled out, what it was, and what you changed so that it can't come back."), ("How do you decide that something is finished?", "")],
    "language": [("How do you handle a sentence that doesn't work in the other language?", "Bring one real example, with what you chose and why."), ("What do you do with a term you don't know?", "")],
    "video": [("Walk me through one of your films, from footage to export.", "Say what was yours and what others did."), ("How do you handle notes you disagree with?", "")],
    "design": [("Show us one piece of work and the choices behind it.", "Say who it was for, what you tried first, and why you dropped it."), ("How do you handle feedback you disagree with?", "")],
    "marketing": [("Tell me about something you published and what it brought.", "Give the number you tracked. If you didn't track any, say what you would track now."), ("How would you start here in the first month?", "")],
    "teaching": [("How do you explain something a third time?", "Bring one real example of changing the way you explained it."), ("How do you notice that somebody is lost?", "")],
    "admin": [("Three people need something at once. What do you do?", "Say how you find out what is really urgent, and what you tell the other two."), ("How do you make sure nothing is forgotten?", "")],
    "sales": [("Tell me about a no that became a yes.", ""), ("How do you prepare for a first call?", "")],
    "finance": [("The totals don't match. What do you do?", "Say what you compare first and how you narrow it down."), ("How do you make sure a deadline is met?", "")],
    "management": [("Tell me about something that was going to be late.", "Say when you noticed, who you told, and what you cut or moved."), ("How do you decide what comes first?", "")],
}
STORY = "Tell it in four steps: what was going on, what you had to do, what you did yourself, and what came of it."


# ---------- from the profile ----------

def _proof(profile):
    """[(name, the skills it shows, its lines)] for everything the person has done."""
    out = []
    for p in profile.get("projects") or []:
        lines = [p.get("summary") or ""]
        out.append((p.get("name") or "", p, lines))
    for e in profile.get("experience") or []:
        out.append((", ".join(x for x in (e.get("title"), e.get("place")) if x), e, e.get("bullets") or []))
    return [(name, {skills.canonical(s) for s in row.get("skills") or []} | set(skills.find_skills(name + "\n" + "\n".join(lines))), [x for x in lines if x]) for name, row, lines in out if name]


def _shown(skill, proof):
    """What the person can point to for a skill, the line that names it first."""
    out = []
    for name, has, lines in proof:
        if skill in has or any(skill in skills.related(x) for x in has):
            line = next((x for x in lines if skill in skills.find_skills(x)), lines[0] if lines else "")
            out.append((skill not in has, f"{name}: {line}" if line else name))
    return [text for _, text in sorted(out, key=lambda x: x[0])][:2]


def _duties(job, most=3):
    lines = [x.strip(" -•*") for kind, body in skills.sections(job.get("description")) if kind == "duties" for x in body.split("\n")]
    return [x for x in lines if 3 <= len(x.split()) <= 40 and not x.endswith(":")][:most]


def questions(job, profile):
    """[{"q", "group", "points"}]: "you", "skills" and "work"."""
    proof, match, company = _proof(profile), skills.compare(job, profile), job.get("company") or "this company"
    out = []

    def add(group, q, *points):
        out.append({"q": q, "group": group, "points": [p for p in points if p]})
    closest = core.evidence(job, profile)
    add("you", "Tell me about yourself.", "Keep it under two minutes: what you do now, the work closest to this job, and why you're here.", profile.get("headline"),
        closest and f"{closest[0][1]}: {closest[0][2]}")
    duties = _duties(job)
    add("you", f"Why {company}, and why this job?", "Pick one thing from the post that you'd like to do, and say what you've done that is close to it.", *[f"From the post: {x}" for x in duties[:2]])
    wanted = [(m, "have") for m in match["matched"]] + [(m, "near") for m in match["related"]] + [(m, "new") for m in match["missing"]]
    rank = {"required": 0, "preferred": 1, "mentioned": 2}
    wanted = [x for x in sorted(wanted, key=lambda x: rank[x[0]["level"]]) if skills.category(x[0]["skill"]) != "Languages" and x[0]["level"] != "mentioned"] or \
             [x for x in wanted if skills.category(x[0]["skill"]) != "Languages"]
    new = [x for x in wanted if x[1] == "new"][:2]  # the gaps are what people are least ready for, but a page of them helps nobody
    for m, how in [x for x in wanted if x[1] != "new"][:MOST - len(new)] + new:
        name, shown = core._plain(m["skill"], profile) if m["skill"] not in core.TECH and m["skill"].isalpha() else m["skill"], _shown(m["skill"], proof)
        if how == "have":
            add("skills", f"What have you done with {name}?", *shown, "" if shown else "It's among your skills, but nothing in your profile shows it. Have one real example ready.")
        elif how == "near":
            add("skills", f"How well do you know {name}?", f"You know {m['via']}, which is close. Say that, and be plain about what is new to you.", *shown[:1])
        else:
            add("skills", f"Have you worked with {name}?", "It isn't in your profile. If you haven't, say so, then say how you learned something like it.")
    for role in (core.role_of(job.get("title")) or [])[:2]:
        for q, how in BY_ROLE.get(role, ()):
            add("work", q, how or STORY)
    counted = [f"{name}: {x}" for name, _, lines in proof for x in lines if writer._numbers(x)]
    add("work", "Tell me about something that went wrong.", STORY, "Choose something real, and end with what you do differently now.")
    add("work", "What are you proudest of?", STORY, *counted[:2])
    pay, facts = terms.pay(job), profile.get("facts") or {}
    add("you", "What pay do you expect?", facts.get("pay") and f"In your profile: {facts['pay']}", pay and f"In the post: {pay['quote']}",
        "" if pay or facts.get("pay") else "Look up what this work pays before the call, and have a range ready.")
    add("you", "When can you start, and when are you available?", facts.get("start"), profile.get("availability"),
        "" if facts.get("start") or profile.get("availability") else "Have a date and your usual hours ready.")
    order = {"you": 0, "skills": 1, "work": 2}
    return sorted(out, key=lambda x: order[x["group"]])


def to_ask(job):
    """What the person may want to ask, starting with what the post leaves open."""
    text, found, out = job.get("description") or "", terms.read(job), []
    if not found["pay"]:
        out.append("What is the pay range for this job?")
    if core.is_remote(job) and not (found["hours"] and found["hours"]["from"] == "post"):
        out.append("Which hours does the team share, and in which time zone?")
    if core.is_remote(job) and core.location_fit(job.get("location_full") or job.get("location"), {}, "") == "unknown":
        out.append("From which countries can you hire, and as an employee or on a contract?")
    if not re.search(r"\b(team of|\d+ (?:people|engineers|colleagues)|report(?:s|ing)? to)\b", text, re.I):
        out.append("Who would I work with most, and who would I report to?")
    duties = _duties(job, 1)
    if duties:
        short = duties[0].rstrip(".;")
        out.append(f"The post says “{short}”. What does that look like in a normal week?" if len(short) < 110 else "What does a normal week in this job look like?")
    out += ["What should the person in this job have done after three months?", "What is the hardest part of this job right now?", "What are the next steps, and when will I hear from you?"]
    return out[:7]


# ---------- the AI ----------

GUIDE = f"""You help a person get ready for an interview about one job.

{writer.TRUTH}

Write questions that this employer is likely to ask about this job. For each one:
- "question": as the interviewer would say it, at most 25 words. Specific to the JOB POST, not one that fits every job.
- "why": one short sentence on what the interviewer wants to find out.
- "points": two or three short notes on what the person can say, each naming real work from the FACTS. Speak to the person as "you".
  If the FACTS don't show it, the only note is how to answer honestly without it.
Then "ask": three questions the person can ask that show they read the post.
Leave out questions about tell me about yourself, pay and start dates: those are already covered.

{writer.VOICE}"""


def task(app, job, by):
    row = writer._object(question=writer.TEXT, why=writer.TEXT, points={"type": "array", "items": writer.TEXT})
    return ai.add(app, "prep", by, {
        "system": GUIDE, "schema": writer._object(questions={"type": "array", "items": row}, ask={"type": "array", "items": writer.TEXT}),
        "prompt": f"FACTS:\n{writer.facts(app.profile)}\n\nJOB POST:\n{writer.post(job)}\n\nWrite 6 questions."}, job_id=job["id"])


def read(app, task, text):
    """({"questions", "ask"}, problems). A note that claims something the profile doesn't show is left out."""
    data, job, known, wrong = writer.parse(text), app.need(task["job_id"]), writer.facts(app.profile), []
    if data is None or not isinstance(data.get("questions"), list):
        return None, ["the reply couldn't be read"]
    out = {"questions": [], "ask": []}
    for row in data["questions"][:8]:
        if not isinstance(row, dict) or not str(row.get("question") or "").strip():
            continue
        points = []
        for point in (row.get("points") if isinstance(row.get("points"), list) else [])[:4]:
            point = writer.tidy(str(point))[:400]
            # A note may name what the post asks for when it says that the person doesn't have it.
            bad = [] if re.search(r"\b(haven't|have not|hasn't|don't|do not|isn't|is not|no experience|new to you|not in)\b", point) else writer.problems(point, known, job, app.profile)
            if bad:
                wrong += bad
            elif point:
                points.append(point)
        if points:
            out["questions"].append({"q": writer.tidy(str(row["question"]))[:300], "why": writer.tidy(str(row.get("why") or ""))[:300], "points": points})
    out["ask"] = [x for x in (writer.tidy(str(x))[:300] for x in (data.get("ask") if isinstance(data.get("ask"), list) else [])[:4]) if x]
    return (out if out["questions"] else None), list(dict.fromkeys(wrong))


def keep(app, task, made, wrong):
    made = max((x for x in (made, task.get("first")) if x), key=lambda x: len(x["questions"]), default=None)
    if not made:
        raise Refused("The AI's questions couldn't be used, so these are Dossier's own. Try again", 422)
    with app.store.lock:
        _save(app.store, task["job_id"], {**_saved(app.store, task["job_id"]), "ai": made})
    return {"changed": len(made["questions"])}


# ---------- keeping and showing ----------

def _saved(store, job_id):
    found = store.rows("SELECT data FROM prep WHERE job_id=?", (job_id,))
    try:
        data = json.loads(found[0]["data"]) if found else {}
    except (TypeError, ValueError):
        data = {}
    data = data if isinstance(data, dict) else {}  # it can come from a restored backup
    made, text = data.get("ai") if isinstance(data.get("ai"), dict) else {}, lambda v: v if isinstance(v, str) else ""
    rows = [r for r in (made.get("questions") if isinstance(made.get("questions"), list) else []) if isinstance(r, dict) and text(r.get("q"))]
    return {"notes": {k: v for k, v in (data.get("notes") if isinstance(data.get("notes"), dict) else {}).items() if isinstance(v, str)},
            "ai": {"questions": [{"q": r["q"], "why": text(r.get("why")), "points": [p for p in (r.get("points") if isinstance(r.get("points"), list) else []) if text(p)]} for r in rows],
                   "ask": [x for x in (made.get("ask") if isinstance(made.get("ask"), list) else []) if text(x)]}}


def _save(store, job_id, data):
    store.run("INSERT INTO prep VALUES (?,?) ON CONFLICT(job_id) DO UPDATE SET data=excluded.data", (job_id, json.dumps(data, ensure_ascii=False)))


def view(app, job):
    """{"questions": [{"q", "group", "points", "why", "note"}], "ask": [...], "ai": bool}"""
    saved, profile = _saved(app.store, job["id"]), app.profile
    rows = [{**r, "group": "ai"} for r in saved["ai"]["questions"]] + questions(job, profile)
    seen, out = set(), []
    for r in rows:
        if r["q"] not in seen:
            seen.add(r["q"])
            out.append({"why": "", **r, "note": saved["notes"].get(r["q"], "")})
    out += [{"q": q, "group": "old", "points": [], "why": "", "note": note} for q, note in saved["notes"].items() if q not in seen and note.strip()]  # the profile or the post changed, the notes stay
    return {"questions": out, "ask": saved["ai"]["ask"] + to_ask(job), "ai": bool(saved["ai"]["questions"]), "has_profile": bool(profile["full_name"])}


def save_note(app, job, body):
    q, note = body.get("q"), body.get("note")
    if not isinstance(q, str) or not q.strip() or not isinstance(note, str):
        raise Refused("Which question is this note for?", 400)
    with app.store.lock:
        saved = _saved(app.store, job["id"])
        saved["notes"][q[:500]] = note[:KEPT]
        saved["notes"] = {k: v for k, v in list(saved["notes"].items())[-200:] if v.strip()}
        _save(app.store, job["id"], saved)
