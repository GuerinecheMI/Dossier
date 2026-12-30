"""SQLite storage. Everything lives in one file inside the data folder."""
import json
import re
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

from . import brief
from .core import score_job

FOLDERS = ("inbox", "shortlist", "ready", "applied", "interview", "offer", "rejected", "skipped")
SENT = ("applied", "interview", "offer", "rejected")
APPLY_STATES = ("queued", "filling", "submitting", "applied", "questions", "needs_you", "unsure")
PRIVATE = ("token", "token_own", "ai_keys", "mail", "companion_send", "mailbox")  # never in a backup, never taken from one, kept when one is restored
KEPT = PRIVATE + ("companies",)  # the downloaded list of companies is public, but it needn't be in a backup either
RESUME_FILE = "resume.pdf"  # the PDF uploaded for auto-apply, next to the database
SENT = ("applied", "interview", "offer", "rejected")
BATCH = 50
SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
  id INTEGER PRIMARY KEY, key TEXT UNIQUE NOT NULL, twin TEXT NOT NULL, source TEXT, title TEXT NOT NULL, company TEXT,
  url TEXT, location TEXT, location_full TEXT, job_type TEXT, posted TEXT, description TEXT,
  score INTEGER DEFAULT 0, reasons TEXT DEFAULT '[]', blocked INTEGER DEFAULT 0, status TEXT DEFAULT 'inbox',
  letter TEXT DEFAULT '', notes TEXT DEFAULT '', approved_at TEXT, applied_at TEXT, created_at TEXT NOT NULL, form TEXT DEFAULT '', brief TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS looked (company TEXT PRIMARY KEY, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS trails (job_id INTEGER PRIMARY KEY, at TEXT NOT NULL, why TEXT DEFAULT '', place TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS pages (key TEXT PRIMARY KEY, url TEXT NOT NULL, name TEXT DEFAULT '', learned INTEGER DEFAULT 0, score INTEGER DEFAULT 0,
  gone INTEGER DEFAULT 0, read_at TEXT DEFAULT '');
CREATE INDEX IF NOT EXISTS jobs_twin ON jobs(twin);
CREATE INDEX IF NOT EXISTS jobs_status ON jobs(status, blocked, score);
CREATE TABLE IF NOT EXISTS history (id INTEGER PRIMARY KEY, job_id INTEGER NOT NULL, at TEXT NOT NULL, what TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS history_job ON history(job_id, id);
CREATE TABLE IF NOT EXISTS answers (id INTEGER PRIMARY KEY, question TEXT UNIQUE NOT NULL, answer TEXT DEFAULT '', options TEXT DEFAULT '[]');
CREATE TABLE IF NOT EXISTS resumes (job_id INTEGER PRIMARY KEY, choices TEXT DEFAULT '{}', frozen TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS offers (job_id INTEGER PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS prep (job_id INTEGER PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS replies (id INTEGER PRIMARY KEY, job_id INTEGER NOT NULL, mid TEXT UNIQUE NOT NULL, at TEXT NOT NULL, sender TEXT DEFAULT '', address TEXT DEFAULT '',
  subject TEXT DEFAULT '', body TEXT DEFAULT '', kind TEXT DEFAULT 'other', seen INTEGER DEFAULT 0, hidden INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS store (name TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS applications (
  job_id INTEGER PRIMARY KEY, state TEXT NOT NULL, run TEXT DEFAULT '', reason TEXT DEFAULT '', detail TEXT DEFAULT '',
  questions TEXT DEFAULT '[]', url TEXT DEFAULT '', attempts INTEGER DEFAULT 0, created_at TEXT, updated_at TEXT, submitted_at TEXT);
"""
TABLES = {
    "jobs": ["id", "key", "twin", "source", "title", "company", "url", "location", "location_full", "job_type", "posted",
             "description", "score", "reasons", "blocked", "status", "letter", "notes", "approved_at", "applied_at", "created_at", "form", "brief"],
    "history": ["id", "job_id", "at", "what"],
    "answers": ["id", "question", "answer", "options"],
    "resumes": ["job_id", "choices", "frozen"],
    "prep": ["job_id", "data"],
    "replies": ["id", "job_id", "mid", "at", "sender", "address", "subject", "body", "kind", "seen", "hidden"],
    "store": ["name", "value"],
    "applications": ["job_id", "state", "run", "reason", "detail", "questions", "url", "attempts", "created_at", "updated_at", "submitted_at"],
}
LIST_COLUMNS = "id, source, title, company, location, job_type, posted, score, blocked, status, approved_at, applied_at, created_at, brief, reasons"
# Renamed columns, so that a plain "company" still means the job's own.
LOGO_JOIN = "LEFT JOIN (SELECT company AS logo_key, name AS logo_name FROM logos) ON logo_key=company_key(company)"


SKILLS_FOUND = "Your skills in the post: "  # as core.score_job says it


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def url_key(url):
    """Same posting, same key, whatever tracking parameters the link carries."""
    u = urlsplit(url)
    query = "&".join(sorted(p for p in u.query.split("&") if p and not re.match(r"(utm_|ref=|source=|src=)", p)))
    return (u.netloc.lower().removeprefix("www.") + u.path.rstrip("/").lower() + ("?" + query if query else ""))


def twin_key(title, company):
    return re.sub(r"[^\w]+", " ", f"{title}|{company}".lower()).strip()


class Store:
    logos = False  # True once app/logos.py has made its table
    pages = None  # what companies.greenhouse() keeps in memory

    def __init__(self, folder):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.path = self.folder / "dossier.db"
        self.lock, self.busy = threading.RLock(), False
        self.con = sqlite3.connect(self.path, check_same_thread=False)
        self.con.row_factory = sqlite3.Row
        self.con.execute("PRAGMA secure_delete=ON")
        self.con.executescript(SCHEMA)
        there = [r["name"] for r in self.con.execute("PRAGMA table_info(jobs)")]
        for column in ("form", "brief"):  # made before finder.py or brief.py
            if column not in there:
                with self.con:
                    self.con.execute(f"ALTER TABLE jobs ADD COLUMN {column} TEXT DEFAULT ''")

    def rows(self, sql, args=()):
        with self.lock:
            return [dict(r) for r in self.con.execute(sql, args)]

    @contextmanager
    def together(self):
        """One transaction for everything inside, also when nested."""
        with self.lock:
            if self.busy:
                yield
                return
            self.busy = True
            try:
                with self.con:
                    yield
            finally:
                self.busy = False

    def run(self, sql, args=()):
        with self.together():
            return self.con.execute(sql, args)

    # ----- settings and profile -----
    def get(self, name, default=None):
        found = self.rows("SELECT value FROM store WHERE name=?", (name,))
        return json.loads(found[0]["value"]) if found else default

    def put(self, name, value):
        self.run("INSERT INTO store VALUES (?,?) ON CONFLICT(name) DO UPDATE SET value=excluded.value",
                 (name, json.dumps(value, ensure_ascii=False)))

    # ----- jobs -----
    def add_jobs(self, jobs, profile, status="inbox"):
        """Adds jobs not seen before. Returns the new ids."""
        added = []
        for i in range(0, len(jobs), BATCH):  # short turns, so the page keeps answering during a big search
            added += self._add_jobs(jobs[i:i + BATCH], profile, status)
        return added

    def _add_jobs(self, jobs, profile, status):
        added = []
        with self.lock, self.con:
            for j in jobs:
                if not j.get("title") or not re.match(r"https?://", j.get("url") or ""):
                    continue
                key, twin = url_key(j["url"]), twin_key(j["title"], j.get("company", ""))
                if self.con.execute("SELECT 1 FROM jobs WHERE key=? OR (twin=? AND company<>'')", (key, twin)).fetchone():
                    continue
                score, reasons, blocked = score_job(j, profile)
                cur = self.con.execute(
                    "INSERT INTO jobs (key,twin,source,title,company,url,location,location_full,job_type,posted,description,"
                    "score,reasons,blocked,status,created_at,brief) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (key, twin, j.get("source", ""), j["title"][:300], j.get("company", "")[:200], j["url"], j.get("location", "")[:200],
                     j.get("location_full", ""), j.get("job_type", ""), j.get("posted", ""), j.get("description", "")[:60000],
                     score, json.dumps(reasons, ensure_ascii=False), int(blocked), status, now(), brief.row(j)))
                added.append(cur.lastrowid)
                self.con.execute("INSERT INTO history (job_id,at,what) VALUES (?,?,?)", (cur.lastrowid, now(), j.get("source") if "you" in j.get("source", "") else f"Found on {j.get('source')}"))
        return added

    def rescore(self, profile, current=lambda: True):
        """Scores every job again, best ones first. Stops early when current() says a newer run has taken over."""
        ids = [r["id"] for r in self.rows("SELECT id FROM jobs ORDER BY blocked, score DESC")]
        for i in range(0, len(ids), BATCH):
            part = ids[i:i + BATCH]
            jobs = self.rows(f"SELECT * FROM jobs WHERE id IN ({','.join('?' * len(part))})", part)
            scored = [(score, json.dumps(reasons, ensure_ascii=False), int(blocked), brief.row(j), j["id"])
                      for j in jobs for score, reasons, blocked in [score_job(j, profile)]]
            with self.lock, self.con:
                if not current():
                    return
                self.con.executemany("UPDATE jobs SET score=?, reasons=?, blocked=?, brief=? WHERE id=?", scored)

    def job(self, job_id):
        found = self.rows("SELECT * FROM jobs WHERE id=?", (job_id,))
        return found[0] if found else None

    def listed(self, where, args=(), order="score DESC, posted DESC, id DESC", limit=-1, extra=""):
        """Job rows as every list shows them. extra adds columns."""
        logo, join = ("COALESCE('/logo/' || NULLIF(logo_name,''), '')", LOGO_JOIN) if self.logos else ("''", "")
        found = self.rows(f"SELECT {LIST_COLUMNS}, {logo} AS logo{', ' + extra if extra else ''} FROM jobs {join} WHERE {where} "
                          f"ORDER BY {order} LIMIT ?", (*args, limit))
        for j in found:
            told, why = json.loads(j.pop("brief") or "{}"), json.loads(j.pop("reasons") or "[]")
            skills = next((r["text"][len(SKILLS_FOUND):] for r in why if r["text"].startswith(SKILLS_FOUND)), "")
            j.update(pay=told.get("pay", ""), gist=told.get("gist", ""), skills=skills.split(", ")[:3] if skills else [])
        return found

    def folder_jobs(self, folder, query="", limit=20000):
        if folder == "all":
            where, args = "1", []
        elif folder == "closed":
            where, args = "status='inbox' AND blocked=1", []
        elif folder == "inbox":
            where, args = "status='inbox' AND blocked=0", []
        else:
            where, args = "status=?", [folder]
        for word in query.split()[:8]:
            where += " AND (title LIKE ? OR company LIKE ? OR location LIKE ? OR description LIKE ?)"
            args += [f"%{word}%"] * 4
        return self.listed(where, args, limit=limit)

    def counts(self):
        out = dict.fromkeys(FOLDERS + ("closed",), 0)
        for r in self.rows("SELECT status, blocked, COUNT(*) n FROM jobs GROUP BY status, blocked"):
            out["closed" if r["status"] == "inbox" and r["blocked"] else r["status"]] += r["n"]
        return out

    def logo(self, company):
        found = self.rows("SELECT name FROM logos WHERE company=company_key(?) AND name<>''", (company or "",)) if self.logos else []
        return "/logo/" + found[0]["name"] if found else ""

    def log(self, job_id, what):
        self.run("INSERT INTO history (job_id,at,what) VALUES (?,?,?)", (job_id, now(), what))

    def set_status(self, job_id, status, what):
        self.write_status(job_id, status, what)

    def write_status(self, job_id, status, what):
        with self.together():
            self.con.execute("UPDATE jobs SET status=? WHERE id=?", (status, job_id))
            if status not in SENT:  # the approved copy only outlives the approval when it was sent
                self.con.execute("UPDATE resumes SET frozen='' WHERE job_id=?", (job_id,))
            if status == "ready":
                self.con.execute("UPDATE jobs SET approved_at=? WHERE id=?", (now(), job_id))
            if status == "applied":
                self.con.execute("UPDATE jobs SET applied_at=? WHERE id=?", (now(), job_id))
            self.log(job_id, what)

    def drop_stale(self, days=60):
        """Clears untouched jobs once they are old. Anything the user acted on stays."""
        cut = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d")
        with self.lock, self.con:
            self.con.execute("DELETE FROM jobs WHERE status='inbox' AND notes='' AND letter='' AND created_at<? "
                             "AND id NOT IN (SELECT job_id FROM applications) AND id NOT IN (SELECT job_id FROM resumes) AND id NOT IN (SELECT job_id FROM prep)", (cut,))
            for table in ("history", "resumes", "offers", "prep", "replies"):
                self.con.execute(f"DELETE FROM {table} WHERE job_id NOT IN (SELECT id FROM jobs)")

    # ----- backup -----
    def dump(self):
        tables = {t: self.rows(f"SELECT {','.join(c)} FROM {t}") for t, c in TABLES.items()}
        tables["store"] = [r for r in tables["store"] if r["name"] not in (*KEPT, "pages_upto")]
        return {"app": "dossier", "version": 1, "made_at": now(), "tables": tables}

    def load(self, data):
        if not isinstance(data, dict) or data.get("app") != "dossier" or not isinstance(data.get("tables"), dict):
            raise ValueError("That file isn't a Dossier backup")
        with self.lock, self.con:  # one transaction: a bad file changes nothing
            for table, cols in TABLES.items():
                self.con.execute(f"DELETE FROM {table}" + (f" WHERE name NOT IN {KEPT}" if table == "store" else ""))
                for r in data["tables"].get(table, []):
                    if table == "store" and r.get("name") in (*KEPT, "pages_upto"):  # without the last one, companies.learn() reads all the restored jobs
                        continue
                    if table == "jobs" and (r.get("status") not in FOLDERS or not re.match(r"https?://", r.get("url") or "")):
                        raise ValueError("The backup holds a job Dossier can't read")
                    if table == "applications" and (r.get("state") not in APPLY_STATES or not re.match(r"(https://|$)", r.get("url") or "")
                                                    or not isinstance(json.loads(r.get("questions") or "[]"), list)):
                        raise ValueError("The backup holds an application Dossier can't read")
                    self.con.execute(f"INSERT INTO {table} ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", [r.get(c) for c in cols])
            self.con.execute("DELETE FROM applications WHERE job_id NOT IN (SELECT id FROM jobs)")
            self.con.execute("DELETE FROM offers")  # they were about the jobs that were here before

    def wipe(self):
        with self.lock:
            with self.con:
                for table in (*TABLES, "looked", "trails", "pages", "offers"):
                    self.con.execute(f"DELETE FROM {table}")
            self.pages = None
            self.con.execute("VACUUM")
            (self.folder / RESUME_FILE).unlink(missing_ok=True)
