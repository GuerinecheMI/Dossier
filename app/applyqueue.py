"""Auto-apply queue: who is next, permission to submit, what happened, and the routes for both.

Every change of state is made while holding the store's lock, so two requests can't claim or submit the same job.
The form rules are in apply.py. The contract is docs/auto-apply.md.
"""
import base64
import hashlib
import json
import os
import re
import secrets
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from . import ai, apply, boards, companies, complete, core, writer
from .core import Refused
from .db import RESUME_FILE, now, twin_key, url_key

DEFAULTS = {"on": False, "pick": False, "others": False, "min_score": 70, "daily": 10, "wait_days": 15, "mode": "check", "browser": "own", "spot": "show"}
BROWSERS = ("own", "mine")  # the app's own browser (browser.py), or the extension in the person's browser
SPOTS = ("show", "auto", "off")  # on a job's page in the person's browser: show a button, also start by itself, or do nothing
MODES = ("check", "send")  # the person checks and submits each form in front of them, or Dossier sends in the background
MOST_DRAFTS, MOST_WAITING, MOST_OPEN = 8, 10, 5
REASONS = ("check", "captcha", "login", "code", "closed", "no_form", "no_resume", "rejected", "too_slow", "tab_closed", "error")
OVER = "This run is over"  # the extension knows these words
WAITING = ("questions", "needs_you", "unsure")
SENT = ("applied", "interview", "offer", "rejected")  # folders of jobs that already had an application
FILL_LIMIT, SUBMIT_LIMIT, SEEN_LIMIT = 600, 300, 120  # seconds
MAX_RESUME = 5_000_000
# store "apply_sent": posting id to the time submit was allowed, or "" when it no longer counts toward the day's limit
# but may have gone through. It outlives the rows and restores, so one posting is never sent twice.
# store "apply_run": what the open form was given, so a changed letter is noticed, also after a restart.


# ---------- settings ----------

def _number(value, low, high, default):
    try:
        return max(low, min(high, int(value)))
    except (TypeError, ValueError, OverflowError):
        return default


def _clean_settings(saved):
    saved = saved if isinstance(saved, dict) else {}
    return {"on": saved.get("on") is True, "pick": saved.get("pick") is True, "others": saved.get("others") is True,
            "min_score": _number(saved.get("min_score"), 0, 100, DEFAULTS["min_score"]),
            "daily": _number(saved.get("daily"), 1, 50, DEFAULTS["daily"]),
            "wait_days": _number(saved.get("wait_days"), 0, 90, DEFAULTS["wait_days"]),
            "mode": saved.get("mode") if saved.get("mode") in MODES else DEFAULTS["mode"],
            "browser": saved.get("browser") if saved.get("browser") in BROWSERS else DEFAULTS["browser"],
            "spot": saved.get("spot") if saved.get("spot") in SPOTS else DEFAULTS["spot"]}


def settings(store):
    return _clean_settings((store.get("settings") or {}).get("apply"))


def keep_settings(store, others, changes=None):
    """Saves the other settings without losing the auto-apply ones."""
    with store.lock:
        store.put("settings", {**others, "apply": _clean_settings({**settings(store), **(changes or {})})})


def whole_profile(app):
    """Nothing is sent with half a profile: a form is no place to find out that the phone number is missing."""
    if complete.gaps(app.profile)["needed"]:
        raise Refused("Finish your profile first. Forms are filled in from it", 400)


def _save_settings(app, body):
    store = app.store
    if body.get("on") is True and not settings(store)["on"]:
        whole_profile(app)
    before = own_browser(app)
    keep_settings(store, store.get("settings") or {}, {k: body[k] for k in DEFAULTS if k in body})
    if own_browser(app) != before:  # the other browser hasn't been heard from, or may do less
        app.apply_seen, app.apply_others = None, own_browser(app)
    if not settings(store)["on"]:  # the kill switch: an open form goes back in line and its run stops working
        store.run("UPDATE applications SET state='queued', run='', updated_at=? WHERE state='filling'", (now(),))


def own_browser(app):
    """Whether the app's own browser does the applying. Without one, or when it can't start, the extension does."""
    own = getattr(app, "browser", None)
    return bool(own) and own.usable and settings(app.store)["browser"] == "own"


def _boards(app):
    """Careers pages that say which Greenhouse board a company uses: the person's own, and those that were downloaded or learned."""
    own = app.settings["boards"]
    mine = {f"{b[0]}/{b[1].lower()}" for b in map(boards.read_board, own) if b}  # one page spelled in two ways would look like two companies
    return own + [url for key, url in companies.greenhouse(app.store) if key not in mine]


def form_url(app, job):
    """The address where this job's application starts, or None. Sites other than the three known ones only when the person
    turned them on and the extension has the browser's permission for them."""
    known = apply.apply_url(job, _boards(app))
    return known or (apply.away_url(job) if anywhere(app) else None)


def anywhere(app):
    config = settings(app.store)
    return (config["others"] or config["mode"] == "check") and getattr(app, "apply_others", False)


# ---------- rows ----------

def _row(store, job_id):
    found = store.rows("SELECT * FROM applications WHERE job_id=?", (job_id,))
    return found[0] if found else None


def _set(store, job_id, **changes):
    changes["updated_at"] = now()
    store.run(f"UPDATE applications SET {', '.join(k + '=?' for k in changes)} WHERE job_id=?", (*changes.values(), job_id))


def _stop(store, job_id, state, reason="", detail="", **changes):
    """Ends a run: the application now waits for the person."""
    _set(store, job_id, state=state, reason=reason, detail=detail[:500], run="", **changes)
    store.log(job_id, "Auto-apply: submit was pressed but not confirmed" if state == "unsure" else f"Auto-apply needs you ({reason})")


def _applied(app, job_id):
    _set(app.store, job_id, state="applied", reason="", detail="", run="", questions="[]")
    if app.need(job_id)["status"] not in SENT:
        app.store.set_status(job_id, "applied", "Applied by auto-apply")


def _ledger(store):
    found = store.get("apply_sent")
    return found if isinstance(found, dict) else {}


def _record(store, url, at):
    """at is a time, "" (don't count it, still block it) or None (it was not sent)."""
    ledger = _ledger(store)
    if at is None:
        ledger.pop(apply.posting_id(url), None)
    else:
        ledger[apply.posting_id(url)] = at
    store.put("apply_sent", ledger)


def _local_day(stamp):
    try:
        return datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).astimezone().date()
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _sent_today(store):
    today = datetime.now().astimezone().date()
    return sum(_local_day(at) == today for at in _ledger(store).values())


def _already_sent(app, url):
    """Whether this posting went out before, from this job or from another copy of it."""
    wanted = apply.posting_id(url)
    if wanted in _ledger(app.store):
        return True
    boards = _boards(app)
    # applied_at: once in Applied always counts, also after being approved again.
    others = app.store.rows(f"SELECT url, form, source, company FROM jobs WHERE applied_at IS NOT NULL OR status IN ({','.join('?' * len(SENT))})", SENT)
    return any(wanted in _posting_ids(j, boards) for j in others)


def _posting_ids(job, boards):
    """Also from the saved address, for a company's own site that has no form address here."""
    raw = job.get("url") or ""
    ids = {apply.posting_id(apply.apply_url(job, boards)), apply.posting_id(raw)}
    tail = re.search(r"/(\d+)/?(?:[?#]|$)", raw)
    if tail and job.get("source") == "Greenhouse":
        ids.add("greenhouse:" + tail[1])
    return ids


def _tidy(app):
    """Expires stale runs and drops rows that no longer apply. Call with the lock held."""
    store = app.store

    def before(seconds):
        return (datetime.now(timezone.utc) - timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%SZ")
    for r in store.rows("SELECT job_id FROM applications WHERE state='filling' AND COALESCE(updated_at,'')<?", (before(FILL_LIMIT),)):
        _stop(store, r["job_id"], "needs_you", "too_slow", "The form wasn't finished in 10 minutes")
    for r in store.rows("SELECT job_id FROM applications WHERE state='submitting' AND COALESCE(updated_at,'')<?", (before(SUBMIT_LIMIT),)):
        _stop(store, r["job_id"], "unsure", detail="No confirmation was seen")
    # Taken out of Ready to send, so there is nothing left to do. A row that may have been sent stays.
    store.run("DELETE FROM applications WHERE state IN ('queued','filling','questions','needs_you') AND submitted_at IS NULL "
              "AND job_id NOT IN (SELECT id FROM jobs WHERE status='ready')")
    # Answered on the Saved answers page instead of in the pop-up. The limit on attempts rules out a loop of opening the form.
    waiting = store.rows("SELECT job_id, questions FROM applications WHERE state='questions' AND attempts<5")
    if waiting:
        answers = store.rows("SELECT question, answer FROM answers WHERE answer<>''")
        for r in waiting:
            pending = json.loads(r["questions"] or "[]")
            if pending and all(_fits(q, apply.saved(q["question"], answers, exact=q.get("consent") or q.get("type") == "checkbox"))
                               for q in pending):
                _set(store, r["job_id"], state="queued", questions="[]")
    store.run(f"UPDATE applications SET state='applied', run='' WHERE state IN ('needs_you','unsure') AND submitted_at IS NOT NULL "
              f"AND job_id IN (SELECT id FROM jobs WHERE status IN ({','.join('?' * len(SENT))}))", SENT)


# ---------- the resume ----------

def resume_info(app):
    if callable(getattr(app, "resume_file", None)):
        return {"kind": "tailored", "name": ""}
    if (app.store.folder / RESUME_FILE).exists():
        return {"kind": "uploaded", "name": app.store.get("apply_resume_name") or RESUME_FILE}
    return {"kind": "none", "name": ""}


def _resume(app, job_id):
    """(name, mime, bytes) to attach, or None. The made-for-this-job one comes first, then the uploaded PDF."""
    make = getattr(app, "resume_file", None)
    if callable(make):
        try:
            name, mime, data = make(job_id, "pdf")
            if data:
                return name, mime, data
        except Exception as e:  # the upload is the fallback
            print("Couldn't make the resume:", e)
    path = app.store.folder / RESUME_FILE
    if path.exists():
        return app.store.get("apply_resume_name") or RESUME_FILE, "application/pdf", path.read_bytes()
    return None


def _upload_resume(app, body):
    text = re.sub(r"^data:[^,]*,", "", str(body.get("data") or ""))
    if len(text) > MAX_RESUME * 4 // 3 + 100:
        raise Refused("The resume is over 5 MB", 400)
    try:
        data = base64.b64decode(text, validate=True)
    except ValueError:
        raise Refused("That file can't be read", 400)
    if not data.startswith(b"%PDF") or len(data) > MAX_RESUME:
        raise Refused("The resume has to be a PDF of at most 5 MB", 400)
    name = re.split(r"[\\/]", str(body.get("name") or ""))[-1]
    name = re.sub(r'[\x00-\x1f<>:"|?*]', "", name).strip(". ")[:100] or "resume"
    temp = app.store.folder / (RESUME_FILE + ".part")
    temp.write_bytes(data)
    os.replace(temp, app.store.folder / RESUME_FILE)
    app.store.put("apply_resume_name", name if name.lower().endswith(".pdf") else name + ".pdf")


# ---------- the queue ----------

def _queue(app, job):
    url = form_url(app, job)
    if url:
        app.store.run("INSERT OR IGNORE INTO applications (job_id,state,url,attempts,created_at,updated_at) VALUES (?,'queued',?,0,?,?)",
                      (job["id"], url, now(), now()))


def recent_companies(store, days):
    """Companies that got an application, or have one under way, in the last so many days. Dossier doesn't pick another job there by itself."""
    if not days:
        return set()
    since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    found = store.rows("SELECT company FROM jobs WHERE applied_at>=? OR id IN (SELECT job_id FROM applications WHERE COALESCE(submitted_at, updated_at, created_at)>=? "
                       "AND (submitted_at IS NOT NULL OR state<>'needs_you' OR reason IN ('check','captcha','login','code')))", (since, since))
    return {apply._plain_name(r["company"]) for r in found} - {""}


def _polish(app, job):
    """Tasks for a letter and a resume written for this job, when the person lets their own AI do that unseen. Once per job."""
    who, done = ai.chosen(app), app.ai_prepared
    if job["id"] in done or not ai.unseen(app, who):
        return []
    done.add(job["id"])
    edited = app.store.rows("SELECT 1 FROM resumes WHERE job_id=? AND choices<>'{}'", (job["id"],))
    own = writer.own_words(job["description"])  # the employer wants no AI in what the person writes
    kinds = ([] if job["letter"] or own else ["letter"]) + ([] if edited else ["cv"])  # what the person wrote or chose stays
    return [ai.prepare(app, kind, job, who) for kind in kinds]


def _pick(app, config):
    """Approves the best unqueued job from Inbox or Shortlist. True if there is one now, or a list of AI tasks to do first."""
    store, profile = app.store, app.profile
    if getattr(app, "rescoring", None) is not None:  # the scores still belong to the old profile
        return False
    # Without a resume every pick would end up waiting, so none are made.
    if not profile["full_name"] or resume_info(app)["kind"] == "none" \
            or store.rows("SELECT 1 FROM applications WHERE state='needs_you' AND reason='no_resume'"):
        return False
    # approved_at: a job the person has since taken back is not approved again.
    jobs = store.rows("SELECT * FROM jobs WHERE status IN ('inbox','shortlist') AND blocked=0 AND score>=? AND approved_at IS NULL "
                      "AND id NOT IN (SELECT job_id FROM applications) ORDER BY score DESC, posted DESC, id DESC", (config["min_score"],))
    recent = recent_companies(store, config["wait_days"])
    full = sum(i["state"] in WAITING for i in _listed(app)) >= MOST_WAITING
    for job in jobs:
        url = form_url(app, job)
        if not url or apply._plain_name(job["company"]) in recent or _already_sent(app, url):
            continue
        if full and not apply.apply_url(job, _boards(app)):  # unknown sites need the person more often, so they don't pile up
            continue
        tasks = _polish(app, job)
        if tasks:
            return tasks
        letter = job["letter"] or core.write_letter(job, profile)
        if core.unsupported_claims(letter, profile, job):
            continue
        try:
            app.save_letter(job, letter, "Letter drafted by auto-apply")
            app.approve(job["id"], False, "Approved by auto-apply")
        except Exception as e:  # one job that can't be approved must not stop the rest
            print("Auto-apply couldn't approve a job:", e)
            continue
        _queue(app, app.need(job["id"]))
        return True
    return False


def _claim(app, body):
    got = _next(app, body)
    app.apply_answer = time.time(), got.get("why", "")
    return {**got, "spot": settings(app.store)["spot"]}


def _next(app, body):
    store, config = app.store, settings(app.store)
    app.apply_others = body.get("others") is True

    def none(why):
        return {"task": None, "why": why}
    if not config["on"]:
        return none("off")
    if complete.gaps(app.profile)["needed"]:
        return none("profile")
    if store.rows("SELECT 1 FROM applications WHERE state IN ('filling','submitting')"):
        return none("busy")
    for job in store.rows("SELECT * FROM jobs WHERE status='ready' AND id NOT IN (SELECT job_id FROM applications) ORDER BY approved_at, id"):
        _queue(app, job)
    check = config["mode"] == "check"
    opened = len(store.rows("SELECT 1 FROM applications WHERE state='needs_you' AND reason='check'"))
    if _sent_today(store) + (opened if check else 0) >= config["daily"]:
        return none("limit")
    if check and opened >= MOST_OPEN:
        return none("check")
    while True:
        queued = store.rows("SELECT * FROM applications WHERE state='queued' ORDER BY created_at, job_id LIMIT 1")
        if not queued:
            picked = config["pick"] and not check and _pick(app, config)
            if isinstance(picked, list):
                return {**none("writing"), "tasks": picked}
            if picked:
                continue
            return none("empty")
        row, job = queued[0], app.need(queued[0]["job_id"])
        url = form_url(app, job)
        if not url:
            store.run("DELETE FROM applications WHERE job_id=?", (job["id"],))
        elif _already_sent(app, url):
            _stop(store, job["id"], "needs_you", "error", "This posting was already sent, or may have been. Check before applying again")
        else:
            return {"task": _open(app, job, row, url, check, not apply.apply_url(job, _boards(app)))}


def _open(app, job, row, url, check, other):
    """Starts a run for a job in line, and returns what the extension has to know."""
    run = secrets.token_urlsafe(12)
    app.store.run("DELETE FROM store WHERE name='apply_run'")
    _set(app.store, job["id"], state="filling", run=run, url=url, reason="", detail="", questions="[]", attempts=(row["attempts"] or 0) + 1)
    app.ai_runs = {run: {"drafts": {}, "aliases": {}}}  # one form at a time, so one is enough
    return {"check": check, "job_id": job["id"], "run": run, "url": url, "title": job["title"], "company": job["company"], "other": other}


# ---------- a job on the page the person is looking at ----------

def _here(app, body):
    """The extension saw a job with a way to apply. Says what to show there, and with "begin" starts applying in that very tab.
    Nothing is kept until then."""
    store, config, begin = app.store, settings(app.store), body.get("begin") is True
    at = str(body.get("at") or "")[:2000]
    known = apply.apply_url({"url": at}, [])
    url = known or apply.other_url({"url": at})
    post = {k: str(body.get(k) or "") for k in ("title", "company", "url", "location", "job_type", "posted", "description")}
    if not url or not post["title"].strip():
        raise Refused("There is no job to apply to on this page", 400)
    if config["spot"] == "off" and body.get("asked") is not True:
        return {"show": False, "spot": "off"}
    found = store.rows("SELECT * FROM jobs WHERE key=? OR (twin=? AND company<>'')", (url_key(post["url"]), twin_key(post["title"], post["company"])))
    job, profile = (found[0] if found else None), app.profile
    score, _, blocked = (job["score"], None, job["blocked"]) if job else core.score_job(post, profile)
    sent = bool(job) and job["status"] in SENT
    maybe = not sent and _already_sent(app, url)  # a form for it was open before, or it went out as another copy
    ready = not complete.gaps(profile)["needed"]
    send = config["on"] and config["mode"] == "send" and _sent_today(store) < config["daily"]
    if not begin:
        return {"show": not sent, "spot": config["spot"], "sent": sent, "maybe": maybe, "ready": ready, "score": score, "blocked": bool(blocked), "send": send,
                # By itself only on the four application sites: any other page could pose as a job to get at the person's details.
                "auto": config["spot"] == "auto" and bool(known) and ready and not sent and not maybe and not blocked and score >= config["min_score"]}
    whole_profile(app)
    if sent or maybe and body.get("sure") is not True:
        raise Refused("You already applied for this job, or may have")
    if store.rows("SELECT 1 FROM applications WHERE state IN ('filling','submitting')"):
        raise Refused("Dossier is busy with another form. Try again in a moment")
    job = app.need(job["id"] if job else app.add_manual(post, "Saved by you from " + urlsplit(at).hostname)["id"])
    tasks = _polish(app, job)
    if tasks:
        return {"tasks": tasks}
    if not job["letter"]:
        letter = core.write_letter(job, profile)
        if not core.unsupported_claims(letter, profile, job):
            app.save_letter(job, letter, "Letter drafted by Dossier")
    if job["status"] != "ready":
        app.approve(job["id"], False, "You started applying on its page")
    if maybe:
        _record(store, url, None)
    store.run("DELETE FROM applications WHERE job_id=?", (job["id"],))
    store.run("INSERT INTO applications (job_id,state,url,attempts,created_at,updated_at) VALUES (?,'queued',?,0,?,?)", (job["id"], url, now(), now()))
    return {"task": _open(app, app.need(job["id"]), {"attempts": 0}, url, not send, not known)}


def _running(app, body, *states):
    try:
        row = _row(app.store, int(body.get("job_id")))
    except (TypeError, ValueError, OverflowError):
        row = None
    if not row or not row["run"] or row["run"] != body.get("run") or row["state"] not in states:
        raise Refused(OVER)
    return row


def _seal(letter):
    return hashlib.sha256((letter or "").encode("utf-8", "replace")).hexdigest()


def _details(app):
    """Everything of the person's that an open form may have been filled from."""
    path = app.store.folder / RESUME_FILE
    answers = app.store.rows("SELECT question, answer FROM answers WHERE answer<>'' ORDER BY question")
    text = json.dumps([app.profile, answers], sort_keys=True, ensure_ascii=False)
    resume = hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else ""
    return _seal(text + resume)


def _given(app, row):
    """What match() handed to this run, or None."""
    found = app.store.get("apply_run")
    return found if isinstance(found, dict) and found.get("run") == row["run"] else None


def _tasks(app, row, job, fields, questions, builtin, unread=False):
    """What the AI can do about these open questions, before they go to the person."""
    run, tasks, profile, style = app.ai_runs.get(row["run"]), [], app.profile, app.settings["ai"]["style"]
    if run is None:
        return []
    by = ai.engine(app, "fields", builtin, unread)
    labels = [apply.clean_label(f.get("label")) for f in fields if f.get("required") and f.get("type") in ("text", "email", "tel", "url")]
    labels = [x for x in dict.fromkeys(labels) if x in questions and writer.may_be_field(x)][:30]
    if by and labels:
        tasks.append(ai.add(app, "fields", by, writer.fields_task(labels), labels=labels, run=run))
    by = ai.engine(app, "answer", builtin)
    if by and not writer.own_words(job["description"]):
        for q in [q for q in questions.values() if writer.may_draft(q)][:MOST_DRAFTS]:
            tasks.append(ai.add(app, "answer", by, writer.answer_task(q, job, profile, style), job_id=job["id"], q=q, run=run))
    return tasks


def _around(body, fields):
    """Every field on the page, in order. The new ones alone don't show which school or job they belong to."""
    seen = [f for f in (body.get("around") if isinstance(body.get("around"), list) else [])[:300] if isinstance(f, dict) and "id" in f]
    return seen if {str(f["id"]) for f in fields} <= {str(f["id"]) for f in seen} else fields


def _match(app, body):
    store = app.store
    row = _running(app, body, "filling")
    job = app.need(row["job_id"])
    fields = body.get("fields")
    fields = [f for f in (fields if isinstance(fields, list) else [])[:300] if isinstance(f, dict) and "id" in f]
    run = app.ai_runs.get(row["run"]) or {"drafts": {}, "aliases": {}}
    resume = _resume(app, job["id"]) if any(f.get("type") == "file" for f in fields) else None
    plan = apply.plan_form(fields, app.profile, store.rows("SELECT question, answer FROM answers WHERE answer<>''"), job["letter"], job,
                           {"name": resume[0], "type": resume[1]} if resume else None, run["aliases"], run["drafts"], _around(body, fields))
    if plan["stop"]:
        _stop(store, job["id"], "needs_you", *plan["stop"])
        raise Refused(plan["stop"][1])
    if plan["questions"] and not body.get("drafted"):
        tasks = _tasks(app, row, job, fields, {q["question"]: q for q in plan["questions"]}, body.get("builtin"), unread=True)
        if tasks:
            _set(store, job["id"], state="filling")  # the time limit starts again
            return {"values": {}, "files": {}, "questions": [], "tasks": tasks}
    if plan["questions"]:
        for q in plan["questions"]:
            store.run("INSERT OR IGNORE INTO answers (question, options) VALUES (?,?)", (q["question"], json.dumps(q["options"], ensure_ascii=False)))
        _set(store, job["id"], state="questions", run="", questions=json.dumps(plan["questions"], ensure_ascii=False))
        store.log(job["id"], "Auto-apply has questions for you")
        return {"values": {}, "files": {}, "questions": plan["questions"]}
    for question, answer in plan["written"].items():  # kept where the person can read and change it
        store.run("INSERT INTO answers (question,answer) VALUES (?,?) ON CONFLICT(question) DO UPDATE SET answer=excluded.answer WHERE answer=''",
                  (question, answer))
        store.log(job["id"], f"AI answered: {question[:200]}")
    store.put("apply_run", {"run": row["run"], "letter": _seal(job["letter"]), "details": _details(app)})
    return {"values": plan["values"], "files": plan["files"], "questions": []}


def _send_file(app, body):
    row = _beside(app, body)
    job, kind = app.need(row["job_id"]), body.get("kind")
    given = _given(app, row)
    found = None
    if kind == "resume":
        found = _resume(app, job["id"])
    elif kind == "letter" and job["letter"]:
        if given and given["letter"] != _seal(job["letter"]):
            raise Refused("The letter changed while the form was open")
        found = apply.LETTER_FILE["name"], apply.LETTER_FILE["type"], job["letter"].encode("utf-8", "replace")
    if not found:
        raise Refused("There is no such file", 404)
    return {"name": found[0], "type": found[1], "data": base64.b64encode(found[2]).decode()}


def _beside(app, body):
    """The row of a form that the person is about to check, or has open and wants filled in further."""
    try:
        return _running(app, body, "filling")
    except Refused:
        job_id = body.get("job_id")
        row = _row(app.store, job_id) if type(job_id) is int else None
        if not row or not body.get("run") or (app.store.get("apply_left") or {}).get(str(job_id)) != body["run"] or row["state"] != "needs_you":
            raise
        return {**row, "run": body["run"]}


def _assist(app, body):
    """Like match, for a form the person checks and submits. Nothing is asked in Dossier: what's missing is marked on the page."""
    store, row = app.store, _beside(app, body)
    job, fields = app.need(row["job_id"]), body.get("fields")
    fields = [f for f in (fields if isinstance(fields, list) else [])[:300] if isinstance(f, dict) and "id" in f]
    if row["run"] not in app.ai_runs:
        app.ai_runs = {row["run"]: {"drafts": {}, "aliases": {}}}
    run = app.ai_runs[row["run"]]
    resume = _resume(app, job["id"]) if any(f.get("type") == "file" for f in fields) else None
    plan = apply.assist_form(fields, app.profile, store.rows("SELECT question, answer FROM answers WHERE answer<>''"), job["letter"], job,
                             {"name": resume[0], "type": resume[1]} if resume else None, run["aliases"], run["drafts"], _around(body, fields))
    if plan["questions"] and not body.get("drafted"):
        tasks = _tasks(app, row, job, fields, {q["question"]: q for q in plan["questions"]}, body.get("builtin"))
        if tasks:
            return {"tasks": tasks}
    return {k: plan[k] for k in ("values", "files", "guesses", "drafted")}


def _closed(app, body):
    """The person closed the tab of a form before the site confirmed anything."""
    row = _beside(app, body)
    if row["reason"] == "check":
        _stop(app.store, row["job_id"], "unsure", detail="You closed the form before the site confirmed it")
    return {}


def _button(app, body):
    """A task to find the button that opens the form or its next step, when no button has a name the extension knows."""
    row, job = _running(app, body, "filling"), None
    texts = [str(t)[:120] for t in body.get("texts") or [] if str(t).strip() and not writer.HANDS_OFF.search(str(t))][:40]
    by = ai.engine(app, "button", body.get("builtin"))
    if not by or not texts or body.get("purpose") not in writer.PURPOSES:
        return {"tasks": []}
    job = app.need(row["job_id"])
    return {"tasks": [ai.add(app, "button", by, writer.button_task(texts, body["purpose"], job), texts=texts)]}


def _landed(app, row, body):
    """Where the form of another site turned out to be. The guard against sending twice looks at that address."""
    at = str(body.get("url") or "")[:2000]
    if apply.apply_url({"url": row["url"]}, []) or not apply.other_url({"url": at}):
        return row
    at = apply.apply_url({"url": at}, []) or apply.plain_url(at)
    _set(app.store, row["job_id"], url=at)
    return {**row, "url": at}


def _submitting(app, body):
    store = app.store
    row = _landed(app, _running(app, body, "filling"), body)
    job, config, given = app.need(row["job_id"]), settings(store), _given(app, row)
    if not given:
        raise Refused("The form hasn't been matched")

    def later(why):
        _set(store, job["id"], state="queued", run="")
        raise Refused(why)
    if not config["on"]:
        later("Auto-apply is off")
    if job["status"] != "ready":
        later("The job is no longer in Ready to send")
    if given["letter"] != _seal(job["letter"]):
        later("The letter changed while the form was open")
    if given.get("details") != _details(app):
        later("Your details changed while the form was open")
    if _sent_today(store) >= config["daily"]:
        later("Today's limit is reached")
    if _already_sent(app, row["url"]):
        _stop(store, job["id"], "needs_you", "error", "This posting was already sent, or may have been")
        raise Refused("This posting was already sent")
    at = now()
    _record(store, row["url"], at)  # written before permission is given: a crash in between must not allow a second send
    _set(store, job["id"], state="submitting", submitted_at=at)
    return {"ok": True}


def _result(app, body):
    store = app.store
    row = _landed(app, _running(app, body, "filling", "submitting"), body)
    job_id, result = row["job_id"], body.get("result")
    if result not in ("applied", "needs_you", "unsure"):
        raise Refused("Unknown result", 400)
    reason = body.get("reason") if body.get("reason") in REASONS else "error"
    detail = str(body.get("detail") or "")[:500]
    if result != "applied":  # the tab stays open, and the person may finish there
        left = store.get("apply_left") or {}
        store.put("apply_left", dict([*((k, v) for k, v in left.items() if k != str(job_id)), (str(job_id), row["run"])][-50:]))
    if row["state"] == "filling":
        if result == "needs_you" and (reason == "check" or body.get("filled") is True and reason == "captcha"):
            _record(store, row["url"], "")  # the person can send it from the tab at any moment
            _stop(store, job_id, "needs_you", reason, detail, submitted_at=now())
        elif result == "needs_you":
            _stop(store, job_id, "needs_you", reason, detail)
        else:  # nobody allowed a submit, yet something may have gone out
            at = now()
            _record(store, row["url"], at)
            _stop(store, job_id, "unsure", detail=detail, submitted_at=at)
    elif result == "applied":
        _applied(app, job_id)
    elif result == "needs_you" and reason == "rejected":
        _record(store, row["url"], None)
        _stop(store, job_id, "needs_you", reason, detail, submitted_at=None)
    elif result == "needs_you" and reason in ("captcha", "code"):
        _record(store, row["url"], "")  # doesn't count toward the limit, but blocks other copies
        _stop(store, job_id, "needs_you", reason, detail)
    else:
        _stop(store, job_id, "unsure", detail=detail)
    return {}


def _finished(app, body):
    """The person finished the form in the tab that was left open, and the site confirmed it."""
    store, job_id = app.store, body.get("job_id")
    left, row = store.get("apply_left") or {}, _row(store, job_id) if type(job_id) is int else None
    if not row or not body.get("run") or left.get(str(job_id)) != body["run"] or row["state"] not in ("needs_you", "unsure"):
        raise Refused(OVER)
    at = now()
    _record(store, row["url"], at)
    _set(store, job_id, submitted_at=at)
    _applied(app, job_id)
    store.put("apply_left", {k: v for k, v in left.items() if k != str(job_id)})
    return {}


# ---------- what the person does ----------

def _fits(q, answer):
    if not answer:
        return False
    if q.get("options"):
        return apply.choose(answer, q["options"], q.get("multiple")) is not None
    return apply.typed(answer, q.get("type")) is not None

def _answers(app, row, body):
    store = app.store
    if row["state"] != "questions":
        raise Refused("There are no questions waiting for this job", 400)
    pending = json.loads(row["questions"] or "[]")
    sent = body.get("answers")
    given = {str(a.get("question")): str(a.get("answer") or "").strip()[:4000] for a in (sent if isinstance(sent, list) else []) if isinstance(a, dict)}

    new = {q["question"]: given[q["question"]] for q in pending if given.get(q["question"])}
    for q in pending:
        if q["question"] in new and not _fits(q, new[q["question"]]):
            raise Refused("Pick one of the choices for: " + q["question"][:200] if q.get("options")
                          else "That answer doesn't fit: " + q["question"][:200], 400)
    for question, answer in new.items():
        store.run("INSERT INTO answers (question,answer) VALUES (?,?) ON CONFLICT(question) DO UPDATE SET answer=excluded.answer",
                  (question, answer))
    known = {a["question"]: a["answer"] for a in store.rows("SELECT question, answer FROM answers WHERE answer<>''")}
    left = [q for q in pending if not (q["question"] in known and _fits(q, known[q["question"]]))]
    _set(store, row["job_id"], state="questions" if left else "queued", questions=json.dumps(left, ensure_ascii=False))


def _action(app, job_id, action, body):
    store = app.store
    row = _row(store, job_id)
    if not row:
        raise Refused("That job isn't in auto-apply", 404)
    state = row["state"]
    if action == "answers":
        _answers(app, row, body)
    elif action == "retry":
        if state not in ("needs_you", "unsure"):
            raise Refused("It can't be tried again from here", 400)
        maybe_sent = state == "unsure" or bool(row["submitted_at"])
        if maybe_sent and body.get("not_sent") is not True:
            raise Refused("It may have been sent. Check first, then confirm that it wasn't", 400)
        if app.need(job_id)["status"] != "ready":
            raise Refused("Approve this job again first", 400)
        if maybe_sent:
            _record(store, row["url"], None)
        _set(store, job_id, state="queued", run="", reason="", detail="", submitted_at=None)
    elif action == "sent":
        if state not in ("needs_you", "unsure"):
            raise Refused("It can't be marked as sent from here", 400)
        at = row["submitted_at"] or now()
        _record(store, row["url"], at)
        _set(store, job_id, submitted_at=at)
        _applied(app, job_id)
    elif action == "skip":
        if state in ("applied", "submitting"):
            raise Refused("It has been sent, or is being sent", 400)
        if row["submitted_at"]:
            _set(store, job_id, run="")  # kept, hidden, so that it is never sent again by accident
        else:
            store.run("DELETE FROM applications WHERE job_id=?", (job_id,))
        store.set_status(job_id, "skipped", "Skipped in auto-apply")
    else:
        raise Refused("Not found", 404)


def _listed(app):
    """Rows with their job, without the ones skipped but kept as a guard."""
    return app.store.rows(
        "SELECT a.job_id, j.title, j.company, a.url, a.state, a.reason, a.detail, a.questions, a.updated_at, a.submitted_at "
        "FROM applications a JOIN jobs j ON j.id=a.job_id "
        "WHERE NOT (j.status='skipped' AND a.submitted_at IS NOT NULL AND a.state IN ('needs_you','unsure'))")


def _extension(app):
    seen = getattr(app, "apply_seen", None)
    return {"seen_at": datetime.fromtimestamp(seen, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if seen else "",
            "ok": own_browser(app) or bool(seen) and time.time() - seen < SEEN_LIMIT, "others": bool(getattr(app, "apply_others", False))}


def own_view(app):
    """The app's own browser for the interface, or None where there is none."""
    own = getattr(app, "browser", None)
    return {**own.view(), "used": own_browser(app)} if own and own.path else None


def _view(app):
    items = _listed(app)
    for item in items:
        item["questions"] = json.loads(item["questions"] or "[]")
    items.sort(key=lambda i: (i["state"] in WAITING, i["updated_at"] or "", i["job_id"]), reverse=True)
    return {"settings": settings(app.store), "sent_today": _sent_today(app.store), "extension": _extension(app),
            "resume": resume_info(app), "items": items[:500], "own": own_view(app)}


def summary(app):
    """The "apply" part of GET /api/state."""
    with app.store.lock:
        _tidy(app)
        items = _listed(app)
        active = next((i for i in items if i["state"] in ("filling", "submitting")), None)
        return {"on": settings(app.store)["on"], "waiting": sum(i["state"] in WAITING for i in items),
                "active": {k: active[k] for k in ("job_id", "title", "company")} if active else None,
                "extension_ok": _extension(app)["ok"], "own": own_view(app)}


# ---------- routes ----------

def api(app, method, path, body):
    with app.store.lock:
        _tidy(app)
        if (method, path) == ("GET", "/api/apply"):
            return _view(app)
        if (method, path) == ("PUT", "/api/apply/settings"):
            _save_settings(app, body)
            return _view(app)
        if (method, path) == ("PUT", "/api/apply/resume"):
            _upload_resume(app, body)
            return _view(app)
        if (method, path) == ("DELETE", "/api/apply/resume"):
            (app.store.folder / RESUME_FILE).unlink(missing_ok=True)
            app.store.run("DELETE FROM store WHERE name='apply_resume_name'")
            return _view(app)
        m = re.fullmatch(r"/api/apply/(\d{1,15})/(answers|retry|sent|skip)", path)
        if method == "POST" and m:
            _action(app, int(m[1]), m[2], body)
            return _view(app)
        raise Refused("Not found", 404)


def ext(app, method, path, body, own=False):
    """own: it comes from the app's own browser, not from the extension in the person's browser."""
    routes = {"next": _claim, "match": _match, "file": _send_file, "button": _button, "submitting": _submitting, "result": _result,
              "finished": _finished, "assist": _assist, "closed": _closed, "here": _here}
    handler = routes.get(path.removeprefix("/api/ext/apply/"))
    if method != "POST" or not handler:
        raise Refused("Not found", 404)
    if handler is _claim and own != own_browser(app):  # one browser looks for work, so that forms don't open in the other
        return {"task": None, "why": "elsewhere", "spot": settings(app.store)["spot"]}
    with app.store.lock:
        app.apply_seen = time.time()
        _tidy(app)
        return handler(app, body)


# ---------- restore ----------

def restore(app, data):
    """Loads a backup without ever making it possible to send something twice, and leaves auto-apply off."""
    store = app.store
    with store.lock:
        current = _ledger(store)
        store.load(data)
        store.put("apply_sent", {**_ledger(store), **current})
        store.run("DELETE FROM store WHERE name='apply_run'")
        # A form that was open when the backup was made may have been sent afterwards.
        for r in store.rows("SELECT job_id, url, updated_at, submitted_at FROM applications WHERE state IN ('filling','submitting')"):
            at = r["submitted_at"] or r["updated_at"] or now()
            _stop(store, r["job_id"], "unsure", detail="Restored from a backup while this form was open. Check whether it was sent",
                  submitted_at=at)
            if apply.posting_id(r["url"]) not in _ledger(store):
                _record(store, r["url"], at)  # other copies of the posting wait too
        keep_settings(store, store.get("settings") or {}, {"on": False})
