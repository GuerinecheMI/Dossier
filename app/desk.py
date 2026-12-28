"""What the interface needs on top of the older routes: files, lists, the Today page, bulk moves and undo.

The contract is docs/interface.md.
"""
import re
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import core
from .applyqueue import Refused, _local_day
from .db import FOLDERS, SENT, now

STATIC_ROOT = Path(__file__).resolve().parent.parent / "static"
EXTENSION = STATIC_ROOT.parent / "extension"  # its folders cv and ai are shared with the app
KINDS = {"html": "text/html", "js": "text/javascript", "css": "text/css", "svg": "image/svg+xml", "png": "image/png",
         "ico": "image/x-icon", "woff2": "font/woff2", "webmanifest": "application/manifest+json"}
PICTURES = ("image/png", "image/jpeg", "image/gif", "image/webp")
KEEP_UNDOS, MAX_BULK, STRONG, QUIET_DAYS = 50, 20000, 60, 10
# The time of a job's newest history entry. A job without history counts from when it was sent or added.
MOVED = "COALESCE((SELECT at FROM history WHERE job_id=jobs.id ORDER BY id DESC LIMIT 1), applied_at, created_at)"
NEWEST_MOVE = "moved_at DESC, (SELECT MAX(id) FROM history WHERE job_id=jobs.id) DESC, id DESC"


# ---------- files ----------

def static_file(target):
    """(bytes, type) of a plain file inside static/, or None. Takes the address exactly as the browser sent it."""
    path = {"/": "/index.html", "/favicon.ico": "/dossier.ico"}.get(target, target)
    m = re.fullmatch(r"/((?:[A-Za-z0-9_-]+/){0,3}[A-Za-z0-9_-]+\.([a-z0-9]+))", path)
    if not m or m[2] not in KINDS:
        return None
    file = (EXTENSION if re.fullmatch(r"(cv|ai)/[a-z]+\.(js|css)", m[1]) else STATIC_ROOT) / m[1]
    return (file.read_bytes(), KINDS[m[2]]) if file.is_file() else None


def logo_file(app, path):
    """(bytes, type) of a cached logo, or None."""
    m = re.fullmatch(r"/logo/([A-Za-z0-9_-]+\.[a-z]+)", path)
    found = app.logos.file(m[1]) if m and app.logos else None
    return found if found and found[1] in PICTURES else None


# ---------- lists ----------

def limit(text):
    """How many rows to return: 20000 at most, and 20000 when the number makes no sense."""
    return min(int(text) if re.fullmatch(r"[0-9]{1,9}", text or "") else 0, 20000) or 20000


def applications(store):
    folders = ("shortlist", "ready") + SENT
    jobs = store.listed(f"status IN ({','.join('?' * len(folders))})", folders, NEWEST_MOVE, extra=f"{MOVED} AS moved_at, COALESCE(notes,'')<>'' AS noted")
    return [{**j, "noted": bool(j["noted"])} for j in jobs]


def today(app):
    store, profile = app.store, app.profile

    def count(where, *args):
        return store.rows(f"SELECT COUNT(*) n FROM jobs WHERE {where}", args)[0]["n"]
    strong, letters = f"status='inbox' AND blocked=0 AND score>={STRONG}", "status='shortlist' AND COALESCE(letter,'')<>''"
    with_letter = store.listed(letters, (), "created_at, id", 5, "letter")
    talks = store.listed("status='interview'", (), NEWEST_MOVE, 5, f"{MOVED} AS moved_at")
    for j in talks:
        del j["moved_at"]
    week_ago = (datetime.now(timezone.utc) - timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "strong": store.listed(strong, (), "COALESCE(NULLIF(posted,''), substr(created_at,1,10)) DESC, score DESC, id DESC", 8),
        "strong_total": count(strong),
        "letters": [{**j, "claims": core.unsupported_claims(j["letter"], profile, j)} for j in with_letter],
        "letters_total": count(letters),
        "ready": store.listed("status='ready'", (), "approved_at, id", 5),
        "quiet": store.listed(f"status='applied' AND days>={QUIET_DAYS}", (), f"{MOVED}, id", 5,
                              f"(strftime('%s','now') - strftime('%s',{MOVED})) / 86400 AS days"),
        "interviews": talks, "read": count("1"), "read_week": count("created_at>=?", week_ago), "sent": sent_weeks(store)}


def sent_weeks(store):
    """Applications sent in each of the last 8 weeks, oldest first. Weeks start on Monday, in local time."""
    day = datetime.now().date()
    monday = day - timedelta(days=day.weekday())
    weeks = {monday - timedelta(weeks=i): 0 for i in range(7, -1, -1)}
    for r in store.rows("SELECT applied_at FROM jobs WHERE applied_at>=?", ((monday - timedelta(weeks=8)).isoformat(),)):
        sent = _local_day(r["applied_at"])
        if sent and sent - timedelta(days=sent.weekday()) in weeks:
            weeks[sent - timedelta(days=sent.weekday())] += 1
    return [{"week": w.isoformat(), "n": n} for w, n in weeks.items()]


# ---------- moves and undo ----------

def _one(store, sql, job_id):
    return next(iter(store.rows(sql, (job_id,))), None)


def _snap(store, job):
    """What an undo needs to put a job back."""
    return {"job": {k: job[k] for k in ("key", "status", "letter", "approved_at", "applied_at")},
            "last": _one(store, "SELECT id, at FROM history WHERE job_id=? ORDER BY id DESC LIMIT 1", job["id"]) or {"id": 0, "at": ""},
            "resume": _one(store, "SELECT choices, frozen FROM resumes WHERE job_id=?", job["id"]), "submitted": _submitted(store, job["id"])}


def _submitted(store, job_id):
    return (_one(store, "SELECT submitted_at FROM applications WHERE job_id=?", job_id) or {}).get("submitted_at")


def _keep(app, snaps):
    """Remembers a move and returns its token, or "" when nothing moved."""
    if not snaps:
        return ""
    token = secrets.token_urlsafe(12)
    app.undos[token] = snaps
    while len(app.undos) > KEEP_UNDOS:
        del app.undos[next(iter(app.undos))]
    return token


def move(app, ids, status):
    """Moves jobs in one transaction. Returns (how many moved, undo token). Jobs already there or gone are left out."""
    store, snaps = app.store, {}
    if status not in FOLDERS or status == "ready":
        raise Refused("Can't move it there", 400)
    what = {"applied": "Marked as applied", "inbox": "Moved back to Inbox"}.get(status, f"Moved to {status.title()}")
    with store.lock:
        with store.together():
            profile = app.profile
            for job_id in dict.fromkeys(ids):
                job = store.job(job_id)
                if not job or job["status"] == status:
                    continue
                snaps[job_id] = _snap(store, job)
                if status == "shortlist" and not job["letter"] and profile["full_name"]:
                    store.run("UPDATE jobs SET letter=? WHERE id=?", (core.write_letter(job, profile), job_id))
                    store.log(job_id, "Letter drafted")
                if status in SENT and job["status"] not in SENT:
                    app.resume(job_id, keep=True)  # the copy that was sent, whatever changes in the profile later
                store.write_status(job_id, status, what)
        return len(snaps), _keep(app, snaps)


def approve(app, job_id, claims_ok):
    """Approves a job and returns its undo token. Approving twice changes nothing."""
    with app.store.lock:
        job = app.need(job_id)
        if job["status"] == "ready":
            return ""
        snaps = {job_id: _snap(app.store, job)}
        with app.store.together():
            app.approve(job_id, claims_ok, "Approved by you")
        return _keep(app, snaps)


def bulk(app, body):
    ids = body.get("ids")
    if not isinstance(ids, list) or not all(type(i) is int and 0 < i < 2 ** 63 for i in ids):
        raise Refused("Choose the jobs to move", 400)
    if len(ids) > MAX_BULK:
        raise Refused(f"Move at most {MAX_BULK} jobs at once", 400)
    moved, token = move(app, ids, body.get("status"))
    return {"moved": moved, "undo": token}


def undo(app, token):
    """Puts the jobs of one move back as they were. A job that auto-apply has submitted since then stays put."""
    store, restored = app.store, 0
    with store.lock:
        snaps = app.undos.get(token) if isinstance(token, str) else None
        if snaps is None:
            raise Refused("That can't be undone any more", 410)
        with store.together():
            for job_id, old in snaps.items():
                if _submitted(store, job_id) not in (None, old["submitted"]):
                    continue
                j = old["job"]
                if not store.run("UPDATE jobs SET status=?, letter=?, approved_at=?, applied_at=? WHERE id=? AND key=?",
                                 (j["status"], j["letter"], j["approved_at"], j["applied_at"], job_id, j["key"])).rowcount:
                    continue
                store.run("DELETE FROM history WHERE job_id=? AND id>?", (job_id, old["last"]["id"]))
                store.run("UPDATE history SET at=? WHERE job_id=? AND id=?", (old["last"]["at"], job_id, old["last"]["id"]))
                store.run("DELETE FROM resumes WHERE job_id=?", (job_id,))
                if old["resume"]:
                    store.run("INSERT INTO resumes (job_id, choices, frozen) VALUES (?,?,?)", (job_id, old["resume"]["choices"], old["resume"]["frozen"]))
                restored += 1
        tokens = list(app.undos)
        for later in tokens[tokens.index(token) + 1:]:  # later moves of these jobs no longer happened
            app.undos[later] = {k: v for k, v in app.undos[later].items() if k not in snaps}
            if not app.undos[later]:
                del app.undos[later]
        del app.undos[token]
    return {"restored": restored}


def log_edit(store, job_id, what):
    """Adds to the history. Letter edits within an hour of each other share one entry."""
    with store.lock:
        last = _one(store, "SELECT id, at, what FROM history WHERE job_id=? ORDER BY id DESC LIMIT 1", job_id)
        hour_ago = (datetime.now(timezone.utc) - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        if last and what == last["what"] == "Letter edited" and last["at"] >= hour_ago:
            store.run("UPDATE history SET at=? WHERE id=?", (now(), last["id"]))
        else:
            store.log(job_id, what)


# ---------- routes ----------

def api(app, method, path, body):
    """The reply, or None when the route isn't one of these."""
    if (method, path) == ("GET", "/api/applications"):
        return {"jobs": applications(app.store)}
    if (method, path) == ("GET", "/api/today"):
        with app.store.lock:
            return today(app)
    if (method, path) == ("POST", "/api/jobs/bulk"):
        return bulk(app, body)
    if (method, path) == ("POST", "/api/undo"):
        return undo(app, body.get("token"))
    return None
