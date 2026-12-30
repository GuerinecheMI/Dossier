"""The Start applying button. It shows which applications would go out next, letters included, and sends exactly the ones that were kept."""
import json
import threading
import time
from datetime import datetime, timedelta, timezone

from . import apply, applyqueue, core, desk
from .applyqueue import Refused

GOOD = 55  # the least a job has to score to be offered. The person sees every one before it goes out
SAME_COMPANY = 2  # nobody likes to get ten applications from one person on one day
MOST = 50
LIGHT = "id, url, form, source, company, title, status, letter, approved_at"


def _went_out(app, boards):
    """Every posting that was sent before, from whatever copy of it."""
    store = app.store
    sent = set(applyqueue._ledger(store))
    for j in store.rows(f"SELECT url, form, source, company FROM jobs WHERE applied_at IS NOT NULL OR status IN ({','.join('?' * len(applyqueue.SENT))})", applyqueue.SENT):
        sent |= applyqueue._posting_ids(j, boards)
    return sent


def plan(app):
    """The next applications: approved ones, then the shortlist, then the best of the rest. Looking changes nothing."""
    store, profile, boards = app.store, app.profile, applyqueue._boards(app)
    config, sent_today = applyqueue.settings(store), applyqueue._sent_today(store)
    wide = applyqueue.anywhere(app)
    left, sent, out, total, count = max(0, config["daily"] - sent_today), _went_out(app, boards), [], 0, {}
    if profile["full_name"]:
        jobs = store.rows(f"SELECT {LIGHT} FROM jobs WHERE (status='ready' OR (blocked=0 AND approved_at IS NULL AND (status='shortlist' OR (status='inbox' AND score>=?)))) "
                          "AND id NOT IN (SELECT job_id FROM applications WHERE state<>'queued') "
                          "ORDER BY status<>'ready', CASE WHEN status='ready' THEN approved_at END, status<>'shortlist', score DESC, posted DESC, id DESC", (min(GOOD, config["min_score"]),))
        for job in jobs:
            url = apply.apply_url(job, boards) or (apply.away_url(job) if wide else None)
            if not url or apply.posting_id(url) in sent:
                continue
            sent.add(apply.posting_id(url))  # the same posting can be here twice, from two job sites
            total += 1
            name = (job["company"] or "").strip().lower()
            if len(out) >= min(left, MOST) or (name and job["status"] == "inbox" and count.get(name, 0) >= SAME_COMPANY):
                continue
            whole = app.need(job["id"])
            letter = whole["letter"] or core.write_letter(whole, profile)
            if job["status"] != "ready" and core.unsupported_claims(letter, profile, whole):
                total -= 1
                continue
            count[name] = count.get(name, 0) + 1
            out.append({**store.listed("id=?", (job["id"],))[0], "url": whole["url"], "letter": letter})
    return {"jobs": out, "total": total, "left": left, "daily": config["daily"], "sent_today": sent_today, "on": config["on"], "every_day": config["pick"], "mode": config["mode"]}


def _ids(value):
    if not isinstance(value, list) or len(value) > MOST or not all(type(i) is int and 0 < i < 2 ** 63 for i in value):
        raise Refused("Choose the applications to send", 400)
    return list(dict.fromkeys(value))


def start(app, body):
    """Approves the chosen jobs, takes the dropped ones out of Ready to send, and turns auto-apply on."""
    store, ids, drop = app.store, _ids(body.get("ids")), _ids(body.get("drop") or [])
    applyqueue.whole_profile(app)
    with store.lock:
        profile, snaps, approved, at = app.profile, {}, 0, datetime.now(timezone.utc)
        jobs = [app.need(i) for i in ids]
        if any(not applyqueue.form_url(app, j) for j in jobs):
            raise Refused("Dossier can't fill in the form of one of these jobs. Look at the list again", 400)
        with store.together():
            for job in jobs + [app.need(i) for i in drop]:
                if job["status"] in applyqueue.SENT:
                    continue
                if job["id"] in ids and job["status"] != "ready":
                    snaps[job["id"]] = desk._snap(store, job)
                    if not job["letter"]:
                        store.run("UPDATE jobs SET letter=? WHERE id=?", (core.write_letter(job, profile), job["id"]))
                        store.log(job["id"], "Letter drafted")
                    app.approve(job["id"], False, "Approved by you")
                    approved += 1
                elif job["id"] not in ids and job["status"] == "ready":
                    snaps[job["id"]] = desk._snap(store, job)
                    store.set_status(job["id"], "shortlist", "Taken out of Ready to send")
            for n, job in enumerate(j for j in jobs if j["status"] not in applyqueue.SENT):
                # The queue goes by time, so each one gets the next second to keep the order of the list.
                stamp = (at + timedelta(seconds=n)).strftime("%Y-%m-%dT%H:%M:%SZ")
                applyqueue._queue(app, app.need(job["id"]))
                store.run("UPDATE jobs SET approved_at=? WHERE id=?", (stamp, job["id"]))
                store.run("UPDATE applications SET created_at=? WHERE job_id=? AND state='queued'", (stamp, job["id"]))
            changes = {"on": True, **({"mode": body["mode"]} if body.get("mode") in applyqueue.MODES else {}), **({"pick": bool(body["every_day"])} if "every_day" in body else {})}
            applyqueue._save_settings(app, changes)
        token = desk._keep(app, snaps)
    if app.practice:
        threading.Thread(target=rehearse, args=(app, body.get("pace", 1)), daemon=True).start()
    return {"approved": approved, "undo": token}


# ---------- the practice copy ----------

QUESTIONS = [{"question": "When could you start?", "type": "text", "options": [], "multiple": False, "consent": False},
             {"question": "How did you hear about this job?", "type": "radio", "options": ["Job board", "Company website", "Friend or colleague"], "multiple": False, "consent": False}]


def rehearse(app, pace=1):
    """Acts out a run, so that the practice copy can show one. It opens no form and reaches no employer."""
    store, pace, asked = app.store, pace if isinstance(pace, (int, float)) and 0 <= pace <= 3 else 1, False
    if getattr(app, "rehearsing", False):
        return
    app.rehearsing = True
    try:
        for step in range(400):
            with store.lock:
                if not applyqueue.settings(store)["on"] or applyqueue._sent_today(store) >= applyqueue.settings(store)["daily"]:
                    return
                for job in store.rows("SELECT * FROM jobs WHERE status='ready' AND id NOT IN (SELECT job_id FROM applications) ORDER BY approved_at, id"):
                    applyqueue._queue(app, job)
                queued = store.rows("SELECT job_id FROM applications WHERE state='queued' ORDER BY created_at, job_id LIMIT 1")
                if queued:
                    applyqueue._set(store, queued[0]["job_id"], state="filling")
                elif not store.rows("SELECT 1 FROM applications WHERE state='questions'"):
                    return
            time.sleep(1.8 * pace if queued else 0.05 + 0.5 * pace)
            if not queued:
                continue
            job_id = queued[0]["job_id"]
            with store.lock:
                row = applyqueue._row(store, job_id)
                if not row or row["state"] != "filling":  # paused, or taken out meanwhile
                    continue
                if step == 1 and not asked:  # one of them asks something, because that is part of how it goes
                    asked = True
                    applyqueue._stop(store, job_id, "questions", questions=json.dumps(QUESTIONS), attempts=1)
                    continue
                applyqueue._record(store, row["url"], desk.now())
                applyqueue._set(store, job_id, submitted_at=desk.now())
                applyqueue._applied(app, job_id)
    except Exception as e:  # the practice copy was closed in the middle
        print("The practice run ended:", e)
    finally:
        app.rehearsing = False


def api(app, method, path, body):
    if (method, path) == ("GET", "/api/next"):
        with app.store.lock:
            return plan(app)
    if (method, path) == ("POST", "/api/start"):
        return start(app, body)
    return None
