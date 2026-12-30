"""The routes behind the new interface, as docs/interface.md describes them. Run with: python -m unittest discover tests"""
import http.client
import json
import socket
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from app import desk  # noqa: E402
from app.db import Store  # noqa: E402
from app.server import make_server  # noqa: E402
from test_dossier import PROFILE, make  # noqa: E402

ROW = {"id", "source", "title", "company", "location", "job_type", "posted", "score", "blocked", "status",
       "approved_at", "applied_at", "created_at", "logo", "pay", "gist", "skills"}


def ago(**k):
    return (datetime.now(timezone.utc) - timedelta(**k)).strftime("%Y-%m-%dT%H:%M:%SZ")


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.dir.name) / "data")
        self.server = make_server(self.store, 0)
        self.port = self.server.server_address[1]
        self.server.app.port = self.port
        self.server.app.hosts = {f"127.0.0.1:{self.port}"}
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.ok("PUT", "/api/profile", PROFILE)
        self.n = 0

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.store.con.close()
        self.dir.cleanup()

    def request(self, method, path, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port)
        c.request(method, path, json.dumps(body) if body is not None else None, {"X-Dossier": "1", **(headers or {})})
        r = c.getresponse()
        data = r.read()
        c.close()
        return r, data

    def call(self, *a, **k):
        r, data = self.request(*a, **k)
        return r.status, (json.loads(data) if "json" in r.getheader("Content-Type") else data.decode())

    def ok(self, *a, **k):
        code, data = self.call(*a, **k)
        self.assertEqual(code, 200, data)
        return data

    def add(self, status="inbox", score=None, **k):
        self.n += 1
        fields = {"url": f"https://x.io/{self.n}", "company": f"Co{self.n}", "source": "X", **k}
        jid = self.store.add_jobs([make(**fields)], PROFILE, status)[0]
        if score is not None:
            self.store.run("UPDATE jobs SET score=?, blocked=0 WHERE id=?", (score, jid))
        return jid

    def set(self, jid, **k):
        for column, value in k.items():
            self.store.run(f"UPDATE jobs SET {column}=? WHERE id=?", (value, jid))

    def history_at(self, jid, at):
        self.store.run("UPDATE history SET at=? WHERE job_id=?", (at, jid))

    def snap(self, jid):
        """Everything an undo has to put back."""
        job = self.store.job(jid)
        return ([job[k] for k in ("status", "letter", "approved_at", "applied_at")],
                self.store.rows("SELECT * FROM history WHERE job_id=? ORDER BY id", (jid,)))

    def history(self, jid):
        return [r["what"] for r in self.snap(jid)[1]]


class Static(Base):
    def setUp(self):
        super().setUp()
        root = Path(self.dir.name) / "static"
        files = {"index.html": "<p>home</p>", "css/base.css": "b{}", "js/lib/dom.js": "1", "a/b/c/deep.js": "3", "a/b/c/d/deeper.js": "4",
                 "icon.svg": "<svg/>", "app.webmanifest": "{}", "p.png": "png", "f.woff2": "font", "dossier.ico": "ico", "print.css": "p{}",
                 "notes.txt": "no", ".hidden.js": "no", ".git/x.js": "no", "base.css": "root"}
        for name, text in files.items():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text(text)
        (root.parent / "secret.js").write_text("secret")
        patch = mock.patch.object(desk, "STATIC_ROOT", root)
        patch.start()
        self.addCleanup(patch.stop)

    def test_plain_files_by_their_own_path(self):
        for path, kind, text in (
                ("/", "text/html", "<p>home</p>"), ("/index.html", "text/html", "<p>home</p>"), ("/css/base.css", "text/css", "b{}"),
                ("/js/lib/dom.js", "text/javascript", "1"), ("/a/b/c/deep.js", "text/javascript", "3"), ("/icon.svg", "image/svg+xml", "<svg/>"),
                ("/app.webmanifest", "application/manifest+json", "{}"), ("/p.png", "image/png", "png"), ("/f.woff2", "font/woff2", "font"),
                ("/favicon.ico", "image/x-icon", "ico"), ("/print.css", "text/css", "p{}"), ("/css/base.css?v=2", "text/css", "b{}")):
            r, data = self.request("GET", path)
            self.assertEqual((r.status, r.getheader("Content-Type").split(";")[0], data.decode()), (200, kind, text), path)

    def raw(self, target):
        with socket.create_connection(("127.0.0.1", self.port), timeout=5) as s:
            s.sendall(f"GET {target} HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\nConnection: close\r\n\r\n".encode("latin-1"))
            reply = b""
            while chunk := s.recv(4096):
                reply += chunk
        head, _, body = reply.partition(b"\r\n\r\n")
        return head.decode("latin-1"), body

    def test_path_tricks_are_not_found(self):
        secret = Path(self.dir.name, "secret.js").as_posix()
        for path in ("/../secret.js", "/css/../../secret.js", "/css/../base.css", "/%2e%2e/secret.js", "/%2E%2E%2Fsecret.js",
                     "/css%2fbase.css", "/css\\base.css", "/..\\secret.js", "/" + secret, "/C:/secret.js", "//css/base.css",
                     "/css//base.css", "///base.css", "/.hidden.js", "/.git/x.js", "/css/base.css\x00", "/css/base.css%00.js",
                     "/a/b/c/d/deeper.js", "/notes.txt", "/css", "/css/", "/missing.js", "/css/base.css/", "/./base.css",
                     f"http://127.0.0.1:{self.port}/base.css", "/nul.js"):
            head, body = self.raw(path)
            self.assertIn(" 404 ", head.split("\r\n")[0], path)
            self.assertIn("application/json", head, path)
            self.assertIn("error", json.loads(body), path)

    def test_only_get(self):
        self.assertEqual(self.call("POST", "/css/base.css")[0], 404)
        self.assertEqual(self.call("GET", "/css/base.css", headers={"Host": "evil.example"})[0], 403)


class Headers(Base):
    def csp(self, path):
        return self.request("GET", path)[0].getheader("Content-Security-Policy")

    def test_policy_and_frames(self):
        jid = self.add("shortlist")
        for path in ("/", "/api/state", "/nothing", "/print.css", "/print/999/cv"):
            rules = [x.strip() for x in self.csp(path).split(";")]
            # Only the page itself may ask GitHub, for the CV maker.
            connect = "connect-src 'self'" + (" https://api.github.com https://raw.githubusercontent.com" if path == "/" else "")
            for rule in ("default-src 'none'", "script-src 'self'", "style-src 'self'", "img-src 'self'", connect,
                         "font-src 'self'", "manifest-src 'self'", "frame-src 'self'", "form-action 'none'", "base-uri 'none'",
                         "frame-ancestors 'none'"):
                self.assertIn(rule, rules, path)
        for kind in ("cv", "letter"):
            for path in (f"/print/{jid}/{kind}", f"/print/0/{kind}"):
                rules = self.csp(path)
                self.assertIn("frame-ancestors 'self'", rules, path)
                self.assertNotIn("frame-ancestors 'none'", rules, path)


class Lists(Base):
    def test_rows_and_all_folders(self):
        ids = {self.add(s) for s in ("inbox", "shortlist", "ready", "applied", "interview", "offer", "rejected", "skipped")}
        blocked = self.add()
        self.set(blocked, blocked=1)
        jobs = self.ok("GET", "/api/jobs?folder=all")["jobs"]
        self.assertEqual({j["id"] for j in jobs}, ids | {blocked})
        self.assertEqual(set(jobs[0]), ROW)
        self.assertEqual({j["logo"] for j in jobs}, {""})
        self.assertEqual(set(self.ok("GET", "/api/jobs")["jobs"][0]), ROW)
        self.assertEqual(self.call("GET", "/api/jobs?folder=nope")[0], 404)

    def test_search_and_limit(self):
        for i in range(5):
            self.add("skipped" if i % 2 else "applied", title="Otter keeper" if i < 3 else "Clerk")
        found = self.ok("GET", "/api/jobs?folder=all&q=otter+keeper")["jobs"]
        self.assertEqual(len(found), 3)
        self.assertEqual(len(self.ok("GET", "/api/jobs?folder=all&q=otter&limit=2")["jobs"]), 2)
        self.assertEqual(len(self.ok("GET", "/api/jobs?folder=applied&limit=1")["jobs"]), 1)
        for bad in ("x", "-1", "0", "", "1.5", "99999999999999999999"):
            self.assertEqual(len(self.ok("GET", f"/api/jobs?folder=all&limit={bad}")["jobs"]), 5, bad)

    def test_the_most_a_list_returns(self):
        """One search can bring over 6,000 jobs, and none of them may go missing without a word."""
        from app import desk
        self.assertEqual([desk.limit(x) for x in ("", "junk", "99999", "20000", "7000")], [20000, 20000, 20000, 20000, 7000])

    def test_applications(self):
        self.add("inbox"), self.add("skipped")
        ids = [self.add(s) for s in ("shortlist", "ready", "applied", "interview", "offer", "rejected")]
        for days, jid in zip((6, 1, 3, 2, 5, 4), ids):
            self.history_at(jid, ago(days=days))
        self.set(ids[0], notes="Ring them", blocked=1)
        self.store.log(ids[4], "Latest")
        jobs = self.ok("GET", "/api/applications")["jobs"]
        self.assertEqual([j["id"] for j in jobs], [ids[i] for i in (4, 1, 3, 2, 5, 0)])
        self.assertEqual(set(jobs[0]), ROW | {"moved_at", "noted"})
        self.assertEqual(jobs[0]["moved_at"], self.snap(ids[4])[1][-1]["at"])
        self.assertEqual({j["id"] for j in jobs if j["noted"] is True}, {ids[0]})
        self.assertEqual(jobs[0]["noted"], False)

    def test_new_routes_keep_the_old_locks(self):
        for method, path in (("GET", "/api/today"), ("GET", "/api/applications"), ("POST", "/api/jobs/bulk"), ("POST", "/api/undo")):
            self.assertEqual(self.call(method, path, headers={"X-Dossier": ""})[0], 403)
            self.assertEqual(self.call(method, path, headers={"Origin": "https://evil.example"})[0], 403)


class Today(Base):
    def test_empty(self):
        got = self.ok("GET", "/api/today")
        for name in ("strong", "letters", "ready", "quiet", "interviews"):
            self.assertEqual(got[name], [], name)
        self.assertEqual([got["strong_total"], got["letters_total"], got["read"], got["read_week"]], [0, 0, 0, 0])
        self.assertEqual([w["n"] for w in got["sent"]], [0] * 8)
        self.assertEqual(set(got), {"strong", "strong_total", "letters", "letters_total", "ready", "quiet", "interviews", "read", "read_week", "sent"})

    def test_strong(self):
        old = self.add(score=99, posted="2026-01-01")
        good = self.add(score=70, posted="2026-12-01")
        best = self.add(score=90, posted="2026-12-01")
        edge = self.add(score=60, posted="2026-12-02")
        self.add(score=59, posted="2026-12-03")
        self.add("shortlist", score=80)
        self.set(self.add(score=80), blocked=1)
        got = self.ok("GET", "/api/today")
        self.assertEqual([j["id"] for j in got["strong"]], [edge, best, good, old])
        self.assertEqual(got["strong_total"], 4)
        self.assertEqual(set(got["strong"][0]), ROW)
        for _ in range(9):
            self.add(score=65)
        got = self.ok("GET", "/api/today")
        self.assertEqual((len(got["strong"]), got["strong_total"]), (8, 13))

    def test_letters_and_ready(self):
        self.add("shortlist")  # no letter yet
        letters = [self.add("shortlist") for _ in range(6)]
        ready = [self.add("ready") for _ in range(6)]
        for i, jid in enumerate(letters):
            self.set(jid, letter="I know Docker", created_at=ago(days=20 - i))
        for i, jid in enumerate(ready):
            self.set(jid, approved_at=ago(days=1 + i))
        got = self.ok("GET", "/api/today")
        self.assertEqual([j["id"] for j in got["letters"]], letters[:5])
        self.assertEqual(got["letters_total"], 6)
        self.assertEqual(set(got["letters"][0]), ROW | {"letter", "claims"})
        self.assertEqual((got["letters"][0]["letter"], got["letters"][0]["claims"]), ("I know Docker", ["Docker"]))
        self.assertEqual([j["id"] for j in got["ready"]], ready[::-1][:5])
        self.assertEqual(set(got["ready"][0]), ROW)

    def test_quiet_and_interviews(self):
        quiet = []
        for days in (11, 30, 10, 12, 13, 14, 9):
            jid = self.add("applied")
            self.history_at(jid, ago(days=days, minutes=5))
            quiet.append(jid)
        stirred = self.add("applied")  # an old entry and a new one
        self.history_at(stirred, ago(days=40))
        self.set(stirred, applied_at=ago(days=40))
        self.store.log(stirred, "Note")
        bare = self.add("applied")  # no history, so the sent date counts
        self.store.run("DELETE FROM history WHERE job_id=?", (bare,))
        self.set(bare, applied_at=ago(days=50, minutes=5))
        talks = []
        for days in (6, 1, 3, 2, 5, 4):
            talks.append(self.add("interview"))
            self.history_at(talks[-1], ago(days=days))
        got = self.ok("GET", "/api/today")
        self.assertEqual([(j["id"], j["days"]) for j in got["quiet"]],
                         [(bare, 50), (quiet[1], 30), (quiet[5], 14), (quiet[4], 13), (quiet[3], 12)])
        self.assertEqual(set(got["quiet"][0]), ROW | {"days"})
        self.assertEqual([j["id"] for j in got["interviews"]], [talks[i] for i in (1, 3, 2, 5, 4)])
        for jid in quiet[1:6] + [bare]:
            self.set(jid, status="offer")
        self.assertEqual([j["days"] for j in self.ok("GET", "/api/today")["quiet"]], [11])
        self.set(quiet[0], status="offer")
        self.assertEqual([j["id"] for j in self.ok("GET", "/api/today")["quiet"]], [])

    def test_read_and_sent(self):
        today = datetime.now().date()
        monday = today - timedelta(days=today.weekday())

        def local(day, hour, minute):
            when = datetime(day.year, day.month, day.day, hour, minute).astimezone()
            return when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        for sent, status in ((local(monday, 0, 10), "applied"), (local(monday, 0, 20), "rejected"),
                             (local(monday - timedelta(days=1), 23, 50), "inbox"), (local(monday - timedelta(weeks=7), 12, 0), "offer"),
                             (local(monday - timedelta(weeks=8), 12, 0), "applied")):
            self.set(self.add(status), applied_at=sent)
        self.set(self.add(), created_at=ago(days=8))
        got = self.ok("GET", "/api/today")
        self.assertEqual([w["week"] for w in got["sent"]], [(monday - timedelta(weeks=i)).isoformat() for i in range(7, -1, -1)])
        self.assertEqual([w["n"] for w in got["sent"]], [1, 0, 0, 0, 0, 0, 1, 2])
        self.assertEqual((got["read"], got["read_week"]), (6, 5))


class Moves(Base):
    def undo(self, token):
        return self.ok("POST", "/api/undo", {"token": token})["restored"]

    def check(self, jid, path, body, status):
        before = self.snap(jid)
        job = self.ok("POST", f"/api/jobs/{jid}/{path}", body)
        self.assertEqual(job["status"], status)
        self.assertIn("history", job)
        self.assertTrue(job["undo"])
        self.assertNotEqual(self.snap(jid), before)
        self.assertEqual(self.undo(job["undo"]), 1)
        self.assertEqual(self.snap(jid), before)
        self.assertEqual(self.call("POST", "/api/undo", {"token": job["undo"]})[0], 410)

    def test_undo_shortlist_skip_approve_applied(self):
        jid = self.add()
        self.history_at(jid, ago(days=3))
        self.check(jid, "status", {"status": "shortlist"}, "shortlist")
        self.check(jid, "status", {"status": "skipped"}, "skipped")
        self.ok("POST", f"/api/jobs/{jid}/status", {"status": "shortlist"})
        self.check(jid, "approve", {}, "ready")
        self.ok("POST", f"/api/jobs/{jid}/approve", {})
        self.check(jid, "status", {"status": "applied"}, "applied")

    def test_no_change_no_history_no_token(self):
        jid = self.add("shortlist")
        for status in ("shortlist", "applied"):
            self.ok("POST", f"/api/jobs/{jid}/status", {"status": status})
            before = self.snap(jid)
            self.assertEqual(self.ok("POST", f"/api/jobs/{jid}/status", {"status": status})["undo"], "")
            self.assertEqual(self.snap(jid), before)
        self.assertEqual(self.call("POST", f"/api/jobs/{jid}/approve", {})[0], 400)  # sent already
        self.ok("POST", f"/api/jobs/{jid}/status", {"status": "shortlist"})
        self.ok("POST", f"/api/jobs/{jid}/approve", {})
        before = self.snap(jid)
        self.assertEqual(self.ok("POST", f"/api/jobs/{jid}/approve", {})["undo"], "")
        self.assertEqual(self.snap(jid), before)
        self.assertEqual(self.ok("POST", "/api/jobs/bulk", {"ids": [jid], "status": "rejected"})["moved"], 1)
        self.assertEqual(self.ok("POST", "/api/jobs/bulk", {"ids": [jid], "status": "rejected"}), {"moved": 0, "undo": ""})

    def test_unknown_tokens(self):
        for body in ({"token": "nope"}, {"token": ""}, {}, {"token": ["x"]}, {"token": 5}):
            code, data = self.call("POST", "/api/undo", body)
            self.assertEqual(code, 410, body)
            self.assertTrue(data["error"])

    def test_only_the_newest_50_are_kept(self):
        jid = self.add()
        tokens = [self.ok("POST", f"/api/jobs/{jid}/status", {"status": ("offer", "rejected")[i % 2]})["undo"] for i in range(51)]
        self.assertEqual(self.call("POST", "/api/undo", {"token": tokens[0]})[0], 410)
        self.assertEqual(self.undo(tokens[1]), 1)

    def test_bulk(self):
        a, b, c, d = self.add(), self.add(), self.add("shortlist"), self.add("applied")
        self.set(b, letter="Mine")
        before = [self.snap(j) for j in (a, b, c, d)]
        got = self.ok("POST", "/api/jobs/bulk", {"ids": [a, a, b, c, d, 999999], "status": "shortlist"})
        self.assertEqual(got["moved"], 3)  # c was there already, 999999 is gone
        self.assertIn("Network Engineer", self.store.job(a)["letter"])
        self.assertEqual(self.store.job(b)["letter"], "Mine")
        self.assertEqual(self.history(a)[-2:], ["Letter drafted", "Moved to Shortlist"])
        self.assertEqual(self.history(b)[-1], "Moved to Shortlist")
        self.assertEqual(self.snap(c), before[2])
        self.assertEqual(self.undo(got["undo"]), 3)
        self.assertEqual([self.snap(j) for j in (a, b, c, d)], before)
        self.assertEqual(self.call("POST", "/api/undo", {"token": got["undo"]})[0], 410)
        got = self.ok("POST", "/api/jobs/bulk", {"ids": [a, b], "status": "applied"})
        self.assertTrue(self.store.job(a)["applied_at"])
        self.assertEqual(self.history(a)[-1], "Marked as applied")
        self.store.run("DELETE FROM jobs WHERE id=?", (a,))
        self.assertEqual(self.undo(got["undo"]), 1)
        self.assertEqual(self.snap(b), before[1])

    def test_bulk_without_a_name_writes_no_letter(self):
        self.ok("PUT", "/api/profile", {})
        jid = self.add()
        self.ok("POST", "/api/jobs/bulk", {"ids": [jid], "status": "shortlist"})
        self.assertEqual(self.store.job(jid)["letter"], "")

    def test_bulk_refusals(self):
        jid = self.add()
        before = self.snap(jid)
        for body in ({"ids": [jid], "status": "ready"}, {"ids": [jid], "status": "nope"}, {"ids": [jid]}, {"status": "skipped"},
                     {"ids": jid, "status": "skipped"}, {"ids": [str(jid)], "status": "skipped"}, {"ids": [True], "status": "skipped"},
                     {"ids": [10 ** 30], "status": "skipped"}, {"ids": list(range(1, 20002)), "status": "skipped"}):
            self.assertEqual(self.call("POST", "/api/jobs/bulk", body)[0], 400, body)
        self.assertEqual(self.snap(jid), before)

    def test_bulk_is_all_or_nothing(self):
        a, b = self.add(), self.add()
        before = [self.snap(a), self.snap(b)]
        real, seen = self.store.write_status, []

        def breaks(*args):
            if seen:
                raise RuntimeError("disk")
            seen.append(1)
            real(*args)

        with mock.patch.object(self.store, "write_status", breaks):
            self.assertEqual(self.call("POST", "/api/jobs/bulk", {"ids": [a, b], "status": "shortlist"})[0], 500)
        self.assertEqual([self.snap(a), self.snap(b)], before)

    def test_500_jobs_are_quick(self):
        ids = self.store.add_jobs([make(url=f"https://x.io/b{i}", company=f"B{i}", description="Python and networking. " * 40) for i in range(500)], PROFILE)
        start = time.perf_counter()
        got = self.ok("POST", "/api/jobs/bulk", {"ids": ids, "status": "shortlist"})
        self.assertLess(time.perf_counter() - start, 5)
        self.assertEqual(got["moved"], 500)
        start = time.perf_counter()
        self.assertEqual(self.undo(got["undo"]), 500)
        self.assertLess(time.perf_counter() - start, 5)

    def frozen(self, jid):
        return [r["frozen"] for r in self.store.rows("SELECT frozen FROM resumes WHERE job_id=?", (jid,))]

    def test_resume_copies_follow_the_move(self):
        a, b = self.add("shortlist"), self.add("shortlist")
        got = self.ok("POST", "/api/jobs/bulk", {"ids": [a, b], "status": "applied"})
        self.assertTrue(all(self.frozen(j)[0] for j in (a, b)))
        self.undo(got["undo"])
        self.assertEqual(self.frozen(a), [])
        self.ok("POST", f"/api/jobs/{a}/approve", {})
        copy = self.frozen(a)
        token = self.ok("POST", f"/api/jobs/{a}/status", {"status": "skipped"})["undo"]
        self.assertEqual(self.frozen(a), [""])
        self.undo(token)
        self.assertEqual(self.frozen(a), copy)

    def test_undo_leaves_what_auto_apply_sent(self):
        jid = self.add("shortlist")
        token = self.ok("POST", f"/api/jobs/{jid}/approve", {})["undo"]
        self.store.run("INSERT INTO applications (job_id, state, submitted_at) VALUES (?,'applied',?)", (jid, ago(minutes=0)))
        self.store.set_status(jid, "applied", "Applied by auto-apply")
        before = self.snap(jid)
        self.assertEqual(self.undo(token), 0)
        self.assertEqual(self.snap(jid), before)

    def test_undoing_an_early_move_drops_later_ones(self):
        jid = self.add()
        first = self.ok("POST", f"/api/jobs/{jid}/status", {"status": "shortlist"})["undo"]
        later = self.ok("POST", f"/api/jobs/{jid}/status", {"status": "skipped"})["undo"]
        self.undo(first)
        self.assertEqual(self.call("POST", "/api/undo", {"token": later})[0], 410)

    def test_wipe_and_restore_forget_tokens(self):
        jid = self.add()
        backup = self.ok("GET", "/api/backup")
        token = self.ok("POST", f"/api/jobs/{jid}/status", {"status": "skipped"})["undo"]
        self.ok("POST", "/api/restore", backup)
        self.assertEqual(self.call("POST", "/api/undo", {"token": token})[0], 410)
        token = self.ok("POST", f"/api/jobs/{jid}/status", {"status": "skipped"})["undo"]
        self.ok("POST", "/api/wipe", {"confirm": "delete everything"})
        self.assertEqual(self.call("POST", "/api/undo", {"token": token})[0], 410)

    def test_letter_edits_do_not_pile_up(self):
        jid = self.add("shortlist")

        def edit(text):
            self.ok("PUT", f"/api/jobs/{jid}/letter", {"letter": text})

        edit("one")
        self.history_at(jid, ago(minutes=50))
        first = self.snap(jid)[1][-1]
        edit("two")
        last = self.snap(jid)[1][-1]
        self.assertEqual(self.history(jid).count("Letter edited"), 1)
        self.assertEqual(last["id"], first["id"])
        self.assertGreater(last["at"], first["at"])
        self.history_at(jid, ago(minutes=61))
        edit("three")
        self.assertEqual(self.history(jid).count("Letter edited"), 2)
        self.store.log(jid, "Something else")
        edit("four")
        self.assertEqual(self.history(jid).count("Letter edited"), 3)


class FakeLogos:
    def __init__(self, store):
        self.calls = []
        store.con.create_function("company_key", 1, lambda name: (name or "").lower())
        store.run("CREATE TABLE IF NOT EXISTS logos (company PRIMARY KEY, url, name, tried_at)")

    def note(self, found):
        self.calls.append("note")
        raise OSError("no")

    def fill(self):
        self.calls.append("fill")

    def clear(self):
        self.calls.append("clear")

    def file(self, name):
        return {"a1.png": (b"png", "image/png"), "a1.svg": (b"<svg/>", "image/svg+xml")}.get(name)


class LogoHooks(Base):
    def setUp(self):
        patch = mock.patch("app.server.logos", mock.Mock(Logos=FakeLogos))
        patch.start()
        self.addCleanup(patch.stop)
        super().setUp()

    def test_rows_and_file(self):
        self.add(company="Acme"), self.add(company="Tried"), self.add(company="New")
        self.store.run("INSERT INTO logos VALUES ('acme','','a1.png',''), ('tried','','','')")
        jobs = self.ok("GET", "/api/jobs?q=e")["jobs"]
        self.assertEqual({j["company"]: j["logo"] for j in jobs}, {"Acme": "/logo/a1.png", "Tried": "", "New": ""})
        self.assertEqual(set(jobs[0]), ROW)
        self.ok("GET", "/api/today"), self.ok("GET", "/api/applications")
        r, data = self.request("GET", "/logo/a1.png")
        self.assertEqual((r.status, data, r.getheader("Content-Type"), r.getheader("Cache-Control")),
                         (200, b"png", "image/png", "private, max-age=31536000, immutable"))
        for path in ("/logo/a1.svg", "/logo/none.png", "/logo/../a1.png", "/logo/"):
            self.assertEqual(self.request("GET", path)[0].status, 404, path)

    def test_search_and_wipe(self):
        app = self.server.app
        with mock.patch("app.sources.read_all", lambda plan: [("X", [make()], "")]), mock.patch("builtins.print"):
            app._fetch()
        end = time.time() + 5
        while "fill" not in app.logos.calls and time.time() < end:
            time.sleep(.01)
        self.assertEqual(app.fetching["results"][0]["error"], "")
        self.ok("POST", "/api/wipe", {"confirm": "delete everything"})
        self.assertEqual(app.logos.calls, ["note", "fill", "clear"])


if __name__ == "__main__":
    unittest.main()
