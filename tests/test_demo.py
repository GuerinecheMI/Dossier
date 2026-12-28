"""The invented data behind tests/demo.py. Run with: python -m unittest discover tests"""
import http.client
import json
import re
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import demo  # noqa: E402

FORM = re.compile(r"https://(?:(?:job-)?boards\.greenhouse\.io|jobs\.lever\.co|jobs\.ashbyhq\.com)/example-[a-z]+/[\w/-]+")


class Demo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        began = time.monotonic()
        cls.server, cls.address = demo.start()
        cls.seconds = time.monotonic() - began
        cls.store = cls.server.app.store

    @classmethod
    def tearDownClass(cls):
        folder = cls.store.folder
        cls.server.shutdown()
        cls.server.server_close()
        assert not folder.exists(), "the temporary folder is still there"

    def call(self, method, path, body=None):
        c = http.client.HTTPConnection(self.address.removeprefix("http://"))
        c.request(method, path, json.dumps(body) if body is not None else None, {"X-Dossier": "1"})
        r = c.getresponse()
        data = json.loads(r.read())
        c.close()
        self.assertEqual(r.status, 200, data)
        return data

    def test_quick(self):
        self.assertLess(self.seconds, 10)

    def test_folders(self):
        counts = self.call("GET", "/api/state")["counts"]
        want = {"shortlist": 4, "ready": 2, "applied": 9, "interview": 2, "offer": 1, "rejected": 3, "skipped": 6}
        self.assertEqual({k: counts[k] for k in want}, want)
        self.assertEqual(sum(counts.values()), len(demo.JOBS))
        self.assertGreaterEqual(counts["closed"], 5)
        self.assertGreaterEqual(counts["inbox"], 20)
        self.assertTrue(55 <= len(demo.JOBS) <= 65)

    def test_posts(self):
        jobs = self.store.rows("SELECT * FROM jobs")
        self.assertTrue(23 <= len({j["company"] for j in jobs} - {""}) <= 27)
        texts = [j["description"] for j in jobs]
        self.assertEqual(texts.count(""), 1)
        for j in jobs:
            if j["description"]:
                self.assertTrue(1200 <= len(j["description"]) <= 4000, (j["title"], len(j["description"])))
                self.assertNotRegex(j["description"], r"</?\w+>|&\w+;|\n{3}")
        self.assertEqual(len({t for t in texts if t}), len(jobs) - 1)
        self.assertEqual(sum(not j["company"] for j in jobs), 1)
        self.assertTrue(any(len(j["title"]) > 200 for j in jobs))
        self.assertTrue(any(re.search(r"[\u0600-\u06ff]", t) for t in texts))
        self.assertTrue(any(t and "\n" not in t for t in texts))
        self.assertTrue(any("ABOUT THE ROLE\n" in t for t in texts))
        self.assertIn("Albania, Algeria, Angola, Argentina and 103 more", [j["location"] for j in jobs])

    def test_dates(self):
        cut = (datetime.now(timezone.utc) - timedelta(days=31)).strftime("%Y-%m-%d")
        for j in self.store.rows("SELECT * FROM jobs"):
            if not j["applied_at"]:
                self.assertGreaterEqual(j["posted"], cut)
            times = [h["at"] for h in self.store.rows("SELECT at FROM history WHERE job_id=? ORDER BY id", (j["id"],))]
            self.assertEqual(times, sorted(times), j["title"])
            self.assertEqual(times[0], j["created_at"])
            self.assertLessEqual(j["posted"], j["created_at"][:10])
            self.assertLessEqual(times[-1], demo.now())
            if j["applied_at"]:
                self.assertTrue(j["created_at"] < j["approved_at"] < j["applied_at"] <= times[-1], j["title"])
                self.assertGreater(j["applied_at"], demo.ago(49.1))

    def test_quiet_and_letters(self):
        last = self.store.rows("SELECT MAX(at) at FROM history h JOIN jobs j ON j.id=h.job_id WHERE status='applied' GROUP BY j.id")
        self.assertEqual(sum(r["at"] < demo.ago(10) for r in last), 2)
        self.assertEqual(self.store.rows("SELECT COUNT(*) n FROM jobs WHERE status IN ('shortlist','ready','applied','interview','offer','rejected') AND letter=''")[0]["n"], 0)
        self.assertGreaterEqual(self.store.rows("SELECT COUNT(*) n FROM jobs WHERE notes<>''")[0]["n"], 5)

    def test_answers(self):
        answers = self.call("GET", "/api/answers")["answers"]
        waiting = [a for a in answers if not a["answer"]]
        self.assertEqual((len(answers), len(waiting)), (14, 3))
        self.assertEqual(sum(len(a["options"]) > 2 for a in waiting), 1)

    def test_auto_apply(self):
        for _ in range(2):  # reading the page tidies rows that don't fit, so they have to survive it
            view = self.call("GET", "/api/apply")
            rows = {i["state"]: i for i in view["items"]}
            self.assertEqual((len(view["items"]), set(rows)), (4, {"questions", "needs_you", "queued", "applied"}))
        self.assertFalse(view["settings"]["on"] or view["settings"]["pick"])
        self.assertEqual(rows["needs_you"]["reason"], "captcha")
        self.assertTrue(rows["needs_you"]["submitted_at"])
        self.assertEqual([(bool(q["options"]), q["consent"]) for q in rows["questions"]["questions"]], [(False, False), (True, False), (True, True)])
        self.assertEqual(self.store.job(rows["applied"]["job_id"])["status"], "applied")

    def test_nothing_real(self):
        for j in self.store.rows("SELECT url FROM jobs UNION SELECT url FROM applications"):
            self.assertTrue(j["url"].startswith("https://example.com/") or FORM.fullmatch(j["url"]), j["url"])
        everything = "\n".join(self.store.con.iterdump())
        for url in re.findall(r"https?://[^\s\"'\\<>)]+", everything):
            self.assertTrue(re.match(r"https://example\.(com|org)(/|$)|http://127\.0\.0\.1:11434", url) or FORM.match(url), url)
        for host in re.findall(r"[\w.+-]+@([\w.-]+\w)", everything):
            self.assertIn(host, ("example.com", "example.org"))
        self.assertNotRegex(Path(demo.__file__).read_text(encoding="utf-8"), "\u2014")

    def test_search_is_pretend(self):
        self.assertFalse(self.call("GET", "/api/settings")["auto"])
        self.assertFalse(self.server.app.fetch_due())
        self.call("POST", "/api/fetch", {})
        end = time.monotonic() + 15
        while self.server.app.fetching["running"] and time.monotonic() < end:
            time.sleep(0.05)
        found = self.call("GET", "/api/state")["fetching"]
        self.assertFalse(found["running"])
        self.assertEqual(sum(r["added"] for r in found["results"]), 0)

    def test_drawings(self):
        self.assertEqual(len(demo.LOGOS), 18)
        self.assertLessEqual(set(demo.LOGOS), set(demo.COMPANIES))
        drawn = {demo.draw(shapes) for shapes in demo.LOGOS.values()}
        self.assertEqual(len(drawn), 18)
        for data in drawn:
            self.assertEqual(data[:8] + data[12:24], b"\x89PNG\r\n\x1a\nIHDR" + (128).to_bytes(4, "big") * 2)

    @unittest.skipUnless(demo.logos, "app/logos.py isn't there")
    def test_logos(self):
        rows = self.store.rows("SELECT * FROM logos WHERE name<>''")
        self.assertEqual(len({r["name"] for r in rows}), 18)
        keys = {demo.logos.company_key(j["company"]) for j in self.store.rows("SELECT company FROM jobs")}
        for r in rows:
            self.assertRegex(r["name"], r"^[0-9a-f]{20}\.png$")
            self.assertTrue((self.store.folder / "logos" / r["name"]).is_file())
            self.assertIn(r["company"], keys)

    def test_refuses_real_data(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "dossier.db").write_bytes(b"")
            with self.assertRaises(ValueError):
                demo.start(data=d)
            self.assertEqual((Path(d) / "dossier.db").read_bytes(), b"")
        with self.assertRaises(ValueError):
            demo.start(port=8765)
        with self.assertRaises(ValueError):
            demo.fill(self.store)


if __name__ == "__main__":
    unittest.main()
