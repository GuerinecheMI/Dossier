"""Local web server. Listens on 127.0.0.1 only."""
import base64
import hashlib
import hmac
import html
import json
import os
import re
import secrets
import threading
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from . import ai, apply, applyqueue, brief, companies, companion, complete, core, desk, docx, facts, finder, launch, newcomer, pdf, polish, prep, replies, resume, skills, sources, terms, trail
from .db import FOLDERS, SENT, now

try:
    from . import logos
except ImportError:  # company logos are optional
    logos = None

CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; font-src 'self'; manifest-src 'self'; "
       "frame-src 'self'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'")
APP_CSP = CSP.replace("connect-src 'self'", "connect-src 'self' https://api.github.com https://raw.githubusercontent.com")  # the page itself, for the CV maker
PRINT_CSP = CSP.replace("frame-ancestors 'none'", "frame-ancestors 'self'")  # the interface shows these pages in a frame

TEXT_FIELDS = ("first_name", "last_name", "full_name", "email", "phone", "street", "postcode", "city", "region", "country", "linkedin", "github", "website",
               "headline", "intro", "summary", "availability", "years_experience")
GROUPS = {
    "experience": ("title", "place", "dates", "bullets*", "skills*"),
    "projects": ("name", "summary", "link", "skills*"),
    "education": ("title", "place", "dates", "notes"),
    "languages": ("name", "level"),
}
PREFS = ("titles", "keywords", "searches", "job_types", "regions", "exclude")
FETCH_EVERY = timedelta(hours=12)
RESUME_KINDS = {"pdf": "application/pdf", "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}
DEFAULT_SETTINGS = {"auto": True, "feeds": {k: k not in sources.LOCAL for k in sources.FEEDS}, "boards": [],
                    "ai": ai.DEFAULTS}


class Problem(Exception):
    def __init__(self, message, code=400):
        super().__init__(message)
        self.code = code


def _str(v, limit=4000):
    return str(v if v is not None else "").strip()[:limit]


def _list(v):
    return [x for x in (_str(i, 1000) for i in (v if isinstance(v, list) else [])) if x][:200]


def _json(text):
    try:
        return json.loads(text or "null")
    except ValueError:
        return None


def clean_profile(raw):
    raw = raw if isinstance(raw, dict) else {}
    out = {k: _str(raw.get(k)) for k in TEXT_FIELDS}
    try:
        out["years_experience"] = max(0.0, min(60.0, float(out["years_experience"] or 0)))
    except ValueError:
        out["years_experience"] = 0.0
    out["skills"] = _list(raw.get("skills"))
    for group, keys in GROUPS.items():
        items = []
        for item in (raw.get(group) or [])[:50]:
            if isinstance(item, dict):
                row = {k.rstrip("*"): _list(item.get(k.rstrip("*"))) if k.endswith("*") else _str(item.get(k)) for k in keys}
                if any(row.values()):
                    items.append(row)
        out[group] = items
    said = raw.get("facts") if isinstance(raw.get("facts"), dict) else {}
    out["facts"] = {"work_in": _list(said.get("work_in")), **{k: _str(said.get(k)) for k in facts.FIELDS}}
    prefs = raw.get("preferences") if isinstance(raw.get("preferences"), dict) else {}
    out["preferences"] = {**{k: _list(prefs.get(k)) for k in PREFS}, "elsewhere": prefs.get("elsewhere") is not False}
    return out


def scoring_rules():
    return hashlib.sha256(b"".join(Path(m.__file__).read_bytes() for m in (core, skills, brief))).hexdigest()


def is_loopback(url):
    u = urlsplit(url)
    return u.scheme == "http" and u.hostname in ("127.0.0.1", "localhost", "::1")


def clean_settings(raw):
    raw = raw if isinstance(raw, dict) else {}
    feeds, wanted = raw.get("feeds") or {}, ai.clean(raw.get("ai"))
    boards = _list(raw.get("boards"))
    for b in boards:
        if not sources.read_board(b):
            raise Problem(f"“{b}” isn't a careers page Dossier can read. It works with {sources.KNOWN}")
    if not is_loopback(wanted["url"]):
        raise Problem("The AI address has to be on this computer, for example http://127.0.0.1:11434")
    typed = (raw.get("ai") or {}).get("relay") if isinstance(raw.get("ai"), dict) else ""
    if typed and not wanted["relay"]:
        raise Problem("The relay's address starts with https://, for example https://dossier-relay.your-name.workers.dev")
    return {"auto": bool(raw.get("auto", True)), "feeds": {k: bool(feeds.get(k, k not in sources.LOCAL)) for k in sources.FEEDS}, "boards": list(dict.fromkeys(boards)),
            "ai": wanted}


class App:
    def __init__(self, store, port):
        self.store, self.port, self.stop = store, port, lambda: None
        self.hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        self.fetching = {"running": False, "step": "", "results": [], "total": 0, "finished_at": store.get("last_fetch", "")}
        self.fetch_lock = threading.Lock()
        self.ai_tasks, self.ai_runs, self.ai_prepared = {}, {}, set()  # what the AI is working on, see ai.py
        self.undos = {}  # token to the jobs of a move as they were, oldest first
        self.logos = logos.Logos(store) if logos else None
        store.logos = bool(self.logos)
        self.rescoring = None  # the running thread, if any
        self.browser = None  # the app's own browser, see browser.py. dossier.py sets it
        self.practice, self.trial, self.watch, self.asked = "", None, newcomer.Watch(), time.time()
        if store.get("profile") is None:
            seed = store.folder / "seed.json"
            data = json.loads(seed.read_text(encoding="utf-8")) if seed.exists() else {}
            store.put("profile", clean_profile(data.get("profile")))
            for a in data.get("answers", []):
                store.run("INSERT OR IGNORE INTO answers (question, answer) VALUES (?,?)", (_str(a["question"]), _str(a["answer"])))
            if data.get("settings"):
                store.put("settings", clean_settings(data["settings"]))
        if not store.get("token"):
            store.put("token", secrets.token_urlsafe(18))

    # ----- shared -----
    @property
    def profile(self):
        return self.store.get("profile") or clean_profile({})

    @property
    def settings(self):
        saved = self.store.get("settings") or {}
        local = {k: country == self.profile["country"] for k, country in sources.LOCAL.items()}  # on for whoever lives there
        return {**DEFAULT_SETTINGS, **saved, "feeds": {**DEFAULT_SETTINGS["feeds"], **local, **(saved.get("feeds") or {})},
                "ai": ai.clean(saved.get("ai"))}

    def need(self, job_id):
        job = self.store.job(int(job_id))
        if not job:
            raise Problem("That job is no longer here", 404)
        return job

    def view(self, job_id):
        job, profile = self.need(job_id), self.profile
        job["reasons"] = json.loads(job["reasons"])
        job["match"] = skills.compare(job, profile)
        job["missing"] = [m["skill"] for m in job["match"]["missing"]]
        job["claims"] = core.unsupported_claims(job["letter"], profile, job)
        job["history"] = self.store.rows("SELECT at, what FROM history WHERE job_id=? ORDER BY id DESC", (job["id"],))
        job["logo"], job["terms"] = self.store.logo(job["company"]), terms.read(job)
        away = job["form"] and apply.other_url({"url": job["form"]})
        job["form"] = apply.apply_url(job, applyqueue._boards(self)) or away or ""
        job["brief"] = brief.summary(job)
        job.pop("key"), job.pop("twin"), job.pop("location_full")
        return job

    # ----- finding jobs -----
    def fetch_due(self):
        """True when automatic search is on and the last one is over 12 hours old."""
        if not self.settings["auto"] or self.fetching["running"] or not self.profile["full_name"]:
            return False
        try:
            last = datetime.strptime(self.store.get("last_fetch", ""), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            return True
        return datetime.now(timezone.utc) - last >= FETCH_EVERY

    def rescore(self, wait=1.5):
        """Scores every job again in the background. Thousands of jobs take a while, a few are done before this returns."""
        def work():
            me, rules = threading.current_thread(), scoring_rules()
            try:
                self.store.rescore(self.profile, lambda: self.rescoring is me)
                with self.store.lock:
                    if self.rescoring is me:
                        self.store.put("rules", rules)
            finally:  # an error must not leave it marked as running. The next start scores again
                with self.store.lock:
                    if self.rescoring is me:
                        self.rescoring = None
        with self.store.lock:
            self.store.put("rules", "")  # if Dossier stops halfway, the next start does it again
            self.rescoring = thread = threading.Thread(target=work, daemon=True)
        thread.start()
        thread.join(wait)

    def start_timer(self):
        def loop():
            newcomer.sweep()
            if self.store.get("rules") != scoring_rules():  # the scoring code changed since the last start
                self.rescore()
            time.sleep(5)
            while True:
                try:
                    if self.fetch_due():
                        self.start_fetch()
                except Exception as e:  # keep the timer alive whatever happens
                    print("Automatic search failed:", e)
                try:
                    if not self.fetching["running"]:
                        self.look_for_forms()
                except Exception as e:
                    print("Looking for application forms failed:", e)
                if replies.due(self):  # an error there is kept for the Replies page
                    replies.look(self)
                time.sleep(600)
        threading.Thread(target=loop, daemon=True).start()

    def look_for_forms(self):
        for look in (finder.look, trail.look):
            some = False
            try:
                while look(self):
                    some = True
                    if self.fetching["running"]:
                        break
            finally:
                if some:
                    self.learn()

    def learn(self):
        """The careers pages behind the jobs are for the next search, so a failure there never stops this one."""
        try:
            companies.learn(self.store)
        except Exception as e:
            print("Learning companies from jobs failed:", e)

    def start_fetch(self):
        with self.fetch_lock:
            if self.fetching["running"]:
                return
            self.fetching = {"running": True, "step": "Starting", "results": [], "total": 0, "finished_at": self.fetching["finished_at"]}
        threading.Thread(target=self._fetch, daemon=True).start()

    def _fetch(self):
        try:
            profile, settings = self.profile, self.settings
            prefs = profile["preferences"]
            want = {"searches": prefs["searches"] or prefs["titles"], "job_types": prefs["job_types"], "country": profile["country"],
                    "regions": prefs["regions"], "elsewhere": prefs.get("elsewhere", True), "boards": settings["boards"],
                    "store": self.store, "practice": bool(self.practice)}
            plan = [(name, lambda f=fetch: f(want)) for key, (name, fetch) in sources.FEEDS.items() if settings["feeds"].get(key)]
            plan += [(sources.read_board(b)[1], lambda b=b: sources.fetch_board(b)) for b in settings["boards"]]
            self.fetching.update(step=f"Reading {len(plan)} sources", total=len(plan))
            for name, found, error in sources.read_all(plan):
                row = {"name": name, "found": len(found), "added": 0, "error": error, "note": getattr(found, "note", "")}
                try:
                    row["added"] = len(self.store.add_jobs(found, profile))
                except Exception as e:  # one broken source must not stop the others
                    row["error"] = f"{type(e).__name__}: {e}"[:200]
                self._logos("note", found)
                self.fetching["results"].append(row)
                self.fetching["step"] = f"Read {name}, {len(self.fetching['results'])} of {len(plan)}"
            self.learn()  # before the oldest jobs go
            self.store.drop_stale()
            self.store.put("last_fetch", now())
        finally:
            self.fetching.update(running=False, step="", finished_at=now())
        if self.logos:
            threading.Thread(target=self._logos, args=("fill",), daemon=True).start()

    def _logos(self, action, *args):
        """Logos are decoration, so a failure there never stops a search."""
        try:
            if self.logos:
                getattr(self.logos, action)(*args)
        except Exception as e:
            print("Company logos failed:", e)

    # ----- local AI -----
    def ollama(self, path, payload=None, timeout=5):
        base = self.settings["ai"]["url"]
        if not is_loopback(base):
            raise Problem("The AI address has to be on this computer")
        req = urllib.request.Request(base + path, data=json.dumps(payload).encode() if payload else None,
                                     headers={"Content-Type": "application/json"})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
        with opener.open(req, timeout=timeout) as r:
            return json.loads(r.read())

    def draft(self, job_id):
        job, profile = self.need(job_id), self.profile
        if not profile["full_name"]:
            raise Problem("Fill in your profile first. Letters are written from it")
        self.save_letter(job, core.write_letter(job, profile), "Letter drafted")

    def save_letter(self, job, letter, what):
        with self.store.lock:
            job = self.need(job["id"])  # it may have been approved while the letter was being written
            if letter == job["letter"]:
                return
            self.store.run("UPDATE jobs SET letter=? WHERE id=?", (letter[:20000], job["id"]))
            desk.log_edit(self.store, job["id"], what)
            if job["status"] == "ready":  # an approval covers the text that was approved, not a later one
                self.store.set_status(job["id"], "shortlist", "Moved back to Shortlist because the letter changed")
            elif job["status"] == "inbox":
                self.store.set_status(job["id"], "shortlist", "Moved to Shortlist")

    # ----- resumes -----
    def resume(self, job_id, keep=False):
        """The tailored resume for a job, or the general one for job 0. An approved or sent job keeps the copy it had then.
        keep=True stores the copy now, for the moment a job is approved or marked as sent."""
        with self.store.lock:
            job, profile = (self.need(job_id) if job_id else None), self.profile
            saved = self.store.rows("SELECT choices, frozen FROM resumes WHERE job_id=?", (job["id"],)) if job else []
            choices = resume.clean_choices(_json(saved[0]["choices"])) if saved else {}
            made = resume.clean_made(_json(saved[0]["frozen"])) if saved and job["status"] in ("ready",) + SENT else None
            fixed = made is not None
            if not made:
                made = resume.build(job, profile, choices)
                made["files"] = {kind: resume.filename(job, profile, kind) for kind in RESUME_KINDS}
                # A job sent before copies were kept has none, and today's profile isn't proof of what was sent.
                if job and profile["full_name"] and (keep or job["status"] == "ready"):
                    fixed = True
                    self.store.run("INSERT INTO resumes (job_id, choices, frozen) VALUES (?,?,?) ON CONFLICT(job_id) DO UPDATE SET frozen=excluded.frozen",
                                   (job["id"], json.dumps(choices, ensure_ascii=False), json.dumps(made, ensure_ascii=False)))
            return {**made, "choices": choices, "approved": fixed}

    def resume_view(self, job_id):
        """The resume with its score and the suggestions that wait for an answer."""
        with self.store.lock:
            job, made = self.need(job_id), self.resume(job_id)
            return {**made, "status": job["status"], **polish.view(self, job, made)}

    def resume_file(self, job_id, kind="pdf"):
        """(file name, type, bytes). Falls back to Word when the PDF fonts can't show every letter of a name or word."""
        if kind not in RESUME_KINDS:
            raise Problem("A resume can be a PDF or a Word file")
        if not self.profile["full_name"]:
            raise Problem("Fill in your profile first. Resumes are made from it")
        made = self.resume(job_id)
        if kind == "pdf":
            try:
                return made["files"]["pdf"], RESUME_KINDS["pdf"], pdf.render(made["doc"])
            except pdf.Unsupported:
                pass
        return made["files"]["docx"], RESUME_KINDS["docx"], docx.render(made["doc"])

    def approve(self, job_id, claims_ok=False, what="Approved by you"):
        with self.store.lock:
            job = self.need(job_id)
            if job["status"] in SENT:
                raise Problem("This application was already sent")
            claims = core.unsupported_claims(job["letter"], self.profile, job)
            if claims and not claims_ok:
                raise Problem("The letter mentions things your profile doesn't: " + ", ".join(claims))
            self.store.set_status(job_id, "ready", what)
            self.resume(job_id, keep=True)  # the copy being approved, whatever changes in the profile later

    def save_choices(self, job_id, raw, what="Resume edited"):
        with self.store.lock:
            job = self.need(job_id)
            if job["status"] in SENT:
                raise Problem("This application was already sent, so its resume stays as it was")
            text = json.dumps(resume.clean_choices(raw), ensure_ascii=False)
            saved = self.store.rows("SELECT choices FROM resumes WHERE job_id=?", (job_id,))
            if text == (saved[0]["choices"] if saved else "{}"):
                return
            self.store.run("INSERT INTO resumes (job_id, choices) VALUES (?,?) ON CONFLICT(job_id) DO UPDATE SET choices=excluded.choices, frozen=''",
                           (job_id, text))
            self.store.log(job_id, what)
            if job["status"] == "ready":
                self.store.set_status(job_id, "shortlist", "Moved back to Shortlist because the resume changed")

    # ----- routes for the page -----
    def api(self, method, path, query, body):
        s = self.store
        if path == "/api/apply" or path.startswith("/api/apply/"):
            return applyqueue.api(self, method, path, body)
        if path.startswith("/api/browser/") and self.browser:
            return self.browser.api(method, path, body)
        if (method, path) == ("PUT", "/api/ai/key"):
            return ai.save_key(self, body)
        if path.startswith("/api/ai/"):
            return ai.api(self, method, path.removeprefix("/api/ai/"), body)
        for part in (desk, launch, newcomer, replies):
            found = part.api(self, method, path, body)
            if found is not None:
                return found
        if (method, path) == ("GET", "/api/state"):
            return {"counts": s.counts(), "fetching": self.fetching, "rescoring": self.rescoring is not None, "has_profile": bool(self.profile["full_name"]),
                    "open_questions": s.rows("SELECT COUNT(*) n FROM answers WHERE answer=''")[0]["n"], "ai": bool(ai.chosen(self)) or bool(self.settings["ai"]["builtin"]), "writes": ai.chosen(self),
                    "apply": applyqueue.summary(self), "practice": self.practice, "gaps": complete.gaps(self.profile), "replies": replies.unread(s)}
        if (method, path) == ("GET", "/api/jobs"):
            folder = query.get("folder", "inbox")
            if folder not in FOLDERS + ("closed", "all"):
                raise Problem("No such folder", 404)
            return {"jobs": s.folder_jobs(folder, query.get("q", ""), desk.limit(query.get("limit")))}
        if (method, path) == ("POST", "/api/jobs"):
            return self.add_manual(body, "Added by you")
        if (method, path) == ("POST", "/api/fetch"):
            self.start_fetch()
            return {}
        if path == "/api/profile":
            if method == "PUT":
                s.put("profile", clean_profile(body))
                self.rescore()
            return self.profile
        if path == "/api/settings":
            if method == "PUT":
                applyqueue.keep_settings(s, clean_settings(body))
            return {**self.settings, "ai_view": ai.view(self), "feed_names": {k: v[0] for k, v in sources.FEEDS.items()}, "token": s.get("token"), "data_path": str(s.path),
                    "extension_path": str(Path(__file__).resolve().parent.parent / "extension")}
        if (method, path) == ("GET", "/api/models"):
            try:
                return {"models": [m["name"] for m in self.ollama("/api/tags").get("models", [])]}
            except (OSError, ValueError):
                raise Problem("No answer from Ollama. Start it, then try again", 502)
        if path == "/api/answers":
            if method == "POST":
                question = _str(body.get("question"), 2100)  # auto-apply keeps consent texts whole
                if not question:
                    raise Problem("Type the question first")
                s.run("INSERT INTO answers (question,answer) VALUES (?,?) ON CONFLICT(question) DO UPDATE SET answer=excluded.answer",
                      (question, _str(body.get("answer"))))
            return {"answers": [{**a, "options": json.loads(a["options"])} for a in s.rows("SELECT * FROM answers ORDER BY answer<>'', question")]}
        m = re.fullmatch(r"/api/answers/(\d+)", path)
        if m and method == "DELETE":
            s.run("DELETE FROM answers WHERE id=?", (int(m[1]),))
            return {}
        if (method, path) == ("GET", "/api/backup"):
            return s.dump()
        if (method, path) == ("POST", "/api/restore"):
            try:
                applyqueue.restore(self, body)
            except (ValueError, KeyError, TypeError, AttributeError) as e:
                raise Problem(str(e) or "That backup can't be read")
            except Exception:
                raise Problem("That backup can't be read. Nothing was changed")
            self.undos.clear()
            s.put("profile", clean_profile(self.profile))
            try:
                applyqueue.keep_settings(s, clean_settings(self.settings))
            except Problem:
                applyqueue.keep_settings(s, DEFAULT_SETTINGS)
            return {}
        if (method, path) == ("POST", "/api/quit"):
            threading.Timer(0.3, self.stop).start()  # after this reply has gone out
            return {"pid": os.getpid()}
        if (method, path) == ("POST", "/api/wipe"):
            if body.get("confirm") != "delete everything":
                raise Problem("Type “delete everything” to confirm")
            if self.logos:
                self.logos.clear()
            s.wipe()
            self.undos.clear()
            (s.folder / "seed.json").unlink(missing_ok=True)
            s.put("profile", clean_profile({}))
            s.put("token", secrets.token_urlsafe(18))
            if self.browser:
                threading.Timer(0.5, self.browser.renew).start()  # after this reply, because the page may be open in there
            return {}
        m = re.fullmatch(r"/api/jobs/(\d+)(?:/(\w+))?", path)
        if m:
            return self.job_action(method, int(m[1]), m[2], body)
        raise Problem("Not found", 404)

    def job_action(self, method, job_id, action, body):
        job = self.need(job_id)
        if action == "resume" and method in ("GET", "PUT"):
            if method == "PUT":
                self.save_choices(job_id, body)
            return self.resume_view(job_id)
        if action == "offers" and method == "POST":
            polish.answer(self, job_id, body)
            return self.resume_view(job_id)
        if action == "prep" and method in ("GET", "PUT"):
            if method == "PUT":
                prep.save_note(self, job, body)
            return prep.view(self, job)
        if method == "GET" and not action:
            pass
        elif method == "POST" and action == "draft":
            self.draft(job_id)
        elif method == "PUT" and action == "letter":
            self.save_letter(job, _str(body.get("letter"), 20000), "Letter edited")
        elif method == "PUT" and action == "notes":
            self.store.run("UPDATE jobs SET notes=? WHERE id=?", (_str(body.get("notes"), 20000), job_id))
        elif method == "POST" and action == "approve":
            token = desk.approve(self, job_id, bool(body.get("claims_ok")))
            return {**self.view(job_id), "undo": token}
        elif method == "POST" and action == "status":
            _, token = desk.move(self, [job_id], body.get("status"))
            return {**self.view(job_id), "undo": token}
        else:
            raise Problem("Not found", 404)
        return self.view(job_id)

    def add_manual(self, body, what, status="shortlist"):
        job = sources.job(_str(body.get("source"), 60) or what, _str(body.get("title"), 300), _str(body.get("company"), 200),
                          _str(body.get("url"), 2000), _str(body.get("location"), 200), _str(body.get("job_type"), 60),
                          _str(body.get("posted"), 40), _str(body.get("description"), 60000))
        if not job["title"] or not re.match(r"https?://", job["url"]):
            raise Problem("A job needs a title and a link that starts with http")
        added = self.store.add_jobs([job], self.profile, status)
        if added:
            return {"id": added[0], "new": True}
        from .db import twin_key, url_key
        found = self.store.rows("SELECT id FROM jobs WHERE key=? OR twin=?", (url_key(job["url"]), twin_key(job["title"], job["company"])))
        return {"id": found[0]["id"], "new": False}

    # ----- routes for the browser extension -----
    def ext(self, method, path, body, own=False):
        s = self.store
        if path.startswith("/api/ext/apply/"):
            return applyqueue.ext(self, method, path, body, own)
        if path.startswith("/api/ext/ai/"):
            return ai.api(self, method, path.removeprefix("/api/ext/ai/"), body)
        if path.startswith("/api/ext/companion/"):
            return companion.api(self, method, path.removeprefix("/api/ext/companion/"), body)
        if path == "/api/ext/profile" and method in ("GET", "PUT"):  # the CV page of the extension
            if method == "PUT":
                if not isinstance(body.get("full_name"), str) or not isinstance(body.get("preferences"), dict):
                    raise Problem("That profile isn't complete, so nothing was changed")
                return self.api("PUT", "/api/profile", {}, body)
            return self.profile
        if (method, path) == ("GET", "/api/ext/jobs"):
            return {"jobs": s.rows("SELECT id, title, company, url FROM jobs WHERE status='ready' ORDER BY approved_at DESC")}
        if (method, path) == ("POST", "/api/ext/match"):
            letter = ""
            if body.get("job_id"):
                job = self.need(body["job_id"])
                if job["status"] != "ready":
                    raise Problem("Approve this job in Dossier first")
                letter = job["letter"]
            fields = [f for f in (body.get("fields") or [])[:300] if isinstance(f, dict) and "id" in f]
            values, unknown = core.match_fields(fields, self.profile, s.rows("SELECT question, answer FROM answers WHERE answer<>''"), letter)
            for q in unknown[:40]:
                s.run("INSERT OR IGNORE INTO answers (question, options) VALUES (?,?)", (q["question"], json.dumps(q["options"], ensure_ascii=False)))
            return {"values": values, "unknown": [q["question"] for q in unknown]}
        if (method, path) == ("POST", "/api/ext/resume"):
            if self.need(body.get("job_id") or 0)["status"] != "ready":
                raise Problem("Approve this job in Dossier first")
            name, mime, data = self.resume_file(int(body["job_id"]), body.get("format", "pdf"))
            return {"name": name, "mime": mime, "data": base64.b64encode(data).decode()}
        if (method, path) == ("POST", "/api/ext/save"):
            return self.add_manual(body, "Saved from your browser")
        if (method, path) == ("POST", "/api/ext/applied"):
            job = self.need(body.get("job_id") or 0)
            if job["status"] != "ready":
                raise Problem("That job isn't in Ready to send")
            s.set_status(job["id"], "applied", "Marked as applied")
            return {}
        raise Problem("Not found", 404)

    # ----- printable pages -----
    def print_page(self, job_id, kind):
        job, made, e = (self.need(job_id) if job_id else None), self.resume(job_id), html.escape
        doc = made["doc"]
        who = doc["name"] or "Your name"

        def linked(c):
            return f"<a href='{e(c['url'])}'>{e(c['text'])}</a>" if re.match(r"(https?://|mailto:)", c["url"]) else e(c["text"])

        def tag(name, text, cls=""):
            return f"<{name}{f' class={chr(39)}{cls}{chr(39)}' if cls else ''}>{text}</{name}>" if text else ""

        def entry(x):
            return ("<div class='entry'><div class='top'>" + tag("h3", e(x["title"])) + tag("span", e(x["side"])) + "</div>" + tag("p", e(x["sub"]), "sub")
                    + tag("p", e(x["text"])) + tag("ul", "".join(tag("li", e(b)) for b in x["bullets"])) + "</div>")

        body = tag("h1", e(who)) + tag("p", " | ".join(linked(c) for c in doc["contact"]), "contact")
        if kind == "letter":
            body += "".join(tag("p", e(x), "para") for x in (job["letter"] if job else "").split("\n\n"))
        else:
            body += tag("p", e(doc["headline"]), "headline")
            for s in doc["sections"]:
                body += "<section>" + tag("h2", e(s["title"])) + "".join(tag("p", e(p)) for p in s.get("paragraphs", []))
                body += "".join(tag("p", (f"<b>{e(x['label'])}:</b> " if x["label"] else "") + e(x["text"])) for x in s.get("lines", []))
                body += "".join(entry(x) for x in s.get("entries", [])) + "</section>"
        title = doc["title"] if kind == "cv" else f"{who} - Letter" + (f" - {job['company'] or job['title']}" if job else "")
        tip = "Press Ctrl+P and choose “Save as PDF”."
        if kind == "cv":
            tip = f"<a href='/resume/{int(job_id)}.pdf'>Download PDF</a> or <a href='/resume/{int(job_id)}.docx'>Word file</a>"
        return (f"<!DOCTYPE html><html lang='en'><meta charset='utf-8'><title>{e(title)}</title><link rel='stylesheet' href='/print.css'>"
                f"<body><div class='bar'>{tip}</div><main>{body}</main></body></html>")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def make_handler(app):
    class Handler(BaseHTTPRequestHandler):
        server_version, sys_version = "Dossier", ""

        def log_message(self, *a):
            pass

        def reply(self, code, data, kind="application/json", save_as="", cache="no-store", csp=CSP):
            raw = data if isinstance(data, bytes) else (json.dumps(data, ensure_ascii=False) if kind == "application/json" else data).encode()
            self.send_response(code)
            self.send_header("Content-Type", kind if save_as or kind.startswith(("image/", "font/")) else kind + "; charset=utf-8")
            if save_as:
                self.send_header("Content-Disposition", f'attachment; filename="{save_as}"')
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", cache)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            self.send_header("Content-Security-Policy", csp)
            self.end_headers()
            self.wfile.write(raw)

        def handle_any(self):
            try:
                # A strange Host header means another site has pointed its name at this server.
                if self.headers.get("Host", "").lower() not in app.hosts:
                    raise Problem("Open Dossier at http://127.0.0.1:%d" % app.port, 403)
                app.asked = time.time()
                url = urlsplit(self.path)
                method, path = self.command, url.path
                query = {k: v[0] for k, v in parse_qs(url.query).items()}
                # The address as it was sent: self.path has already been tidied up.
                found = desk.static_file(self.requestline.split()[1].split("?")[0]) if method == "GET" else None
                if found:
                    return self.reply(200, *found, csp=APP_CSP if found[1] == "text/html" else CSP)
                found = desk.logo_file(app, path) if method == "GET" else None
                if found:
                    return self.reply(200, *found, cache="private, max-age=31536000, immutable")
                m = re.fullmatch(r"/print/(\d+)/(cv|letter)", path)
                if method == "GET" and m:
                    return self.reply(200, app.print_page(int(m[1]), m[2]), "text/html", csp=PRINT_CSP)
                m = re.fullmatch(r"/resume/(\d+)\.(pdf|docx)", path)
                if method == "GET" and m:
                    name, kind, data = app.resume_file(int(m[1]), m[2])
                    return self.reply(200, data, kind, name)
                if not path.startswith("/api/"):
                    raise Problem("Not found", 404)
                size = int(self.headers.get("Content-Length") or 0)
                if size > 60_000_000:
                    raise Problem("Too much data at once", 413)
                raw = self.rfile.read(size) if size else b""
                own = False
                if path.startswith("/api/ext/"):
                    token = self.headers.get("X-Dossier-Token", "").encode()
                    own = bool(app.browser) and hmac.compare_digest(token, app.browser.token.encode())
                    if not own and not hmac.compare_digest(token, app.store.get("token").encode()):
                        raise Problem("Wrong pairing code. Copy it again from Dossier, Settings", 401)
                else:
                    # Other websites can't send this header without permission, which is never given.
                    origin = self.headers.get("Origin")
                    if self.headers.get("X-Dossier") != "1" or (origin and urlsplit(origin).netloc not in app.hosts):
                        raise Problem("Not allowed", 403)
                body = json.loads(raw) if raw else {}
                if not isinstance(body, dict):
                    raise Problem("Bad request")
                self.reply(200, app.ext(method, path, body, own) if path.startswith("/api/ext/") else app.api(method, path, query, body))
            except (Problem, applyqueue.Refused) as e:
                self.reply(e.code, {"error": str(e)})
            except (json.JSONDecodeError, UnicodeDecodeError, ValueError):
                self.reply(400, {"error": "Bad request"})
            except (BrokenPipeError, ConnectionResetError):
                pass
            except Exception as e:
                self.reply(500, {"error": f"Something broke inside Dossier: {type(e).__name__}: {e}"})

        do_GET = do_POST = do_PUT = do_DELETE = handle_any

    return Handler


class _Server(ThreadingHTTPServer):
    request_queue_size = 128  # the page asks for some 30 files at once, and Windows refuses what doesn't fit in line
    allow_reuse_address = os.name != "nt"  # on Windows this would let two Dossiers have the port at once


def make_server(store, port):
    app = App(store, port)
    server = _Server(("127.0.0.1", port), make_handler(app))
    server.daemon_threads = True
    server.app = app
    app.stop = server.shutdown
    if not port:  # any free one
        app.port = server.server_address[1]
        app.hosts = {f"127.0.0.1:{app.port}", f"localhost:{app.port}"}
    return server
