"""The app's own browser, without starting one. tests/browser/own_browser.py does that for real."""
import json
import tempfile
import time
import unittest
from pathlib import Path

from app import applyqueue, browser
from app.db import Store
from app.server import App, clean_profile

URL = "https://job-boards.greenhouse.io/sample-co/jobs/%d"


class Fake(browser.Own):
    """Counts starts instead of starting anything."""
    on, starts, pages = False, 0, ()

    @property
    def running(self):
        return self.on

    def start(self, alone=False):
        if not self.on:
            self.on, self.alone, self.busy_at = True, alone, time.time()
            self.starts += 1
            self.pipe = self

    def targets(self):
        return [{"type": "page", "url": u} for u in self.pages]

    def stop(self):
        self.on, self.pipe = False, None


class OwnBrowser(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = Store(folder.name)
        self.addCleanup(self.store.con.close)
        self.app = App(self.store, 8799)
        self.store.put("profile", clean_profile({"full_name": "Amina Test", "first_name": "Amina", "last_name": "Test", "email": "amina@example.test", "phone": "+213 1", "city": "Algiers", "country": "Algeria", "skills": ["networking"], "education": [{"title": "Telecoms", "place": "Test School", "dates": "", "notes": ""}]}))
        self.app.browser = self.own = Fake(self.app, ("Edge", "/not/there"))

    def job(self, n=1, status="ready", score=90):
        job = self.app.add_manual({"title": f"Technician {n}", "company": f"Sample Co {n}", "url": URL % n, "description": "Networking."}, "test")["id"]
        self.store.run("UPDATE jobs SET status=?, score=? WHERE id=?", (status, score, job))
        return job

    def set(self, **changes):
        return self.app.api("PUT", "/api/apply/settings", {}, {"on": True, "mode": "send", **changes})

    def next(self, own):
        return self.app.ext("POST", "/api/ext/apply/next", {"others": True}, own)

    def test_starts_by_itself_only_to_send(self):
        self.job()
        self.own.look()
        self.assertEqual(self.own.starts, 0, "off")
        self.set(mode="check")
        self.own.look()
        self.assertEqual(self.own.starts, 0, "the person starts that")
        self.set(browser="mine")
        self.own.look()
        self.assertEqual(self.own.starts, 0, "the person's own browser does it")
        self.set(browser="own")
        self.own.look()
        self.own.look()
        self.assertEqual((self.own.starts, self.own.alone), (1, True))

    def test_nothing_to_do_opens_nothing(self):
        self.set(pick=True)
        self.job(status="inbox", score=10)
        self.own.look()
        self.assertEqual(self.own.starts, 0)
        self.job(2, status="inbox", score=95)
        self.assertTrue(self.own.wanted())
        self.app.apply_answer = time.time(), "empty"  # it looked, and none of them has a form
        self.assertFalse(self.own.wanted())
        self.job(3)
        self.assertTrue(self.own.wanted(), "an approved one doesn't wait")

    def test_the_daily_limit(self):
        self.job()
        self.set(daily=1)
        self.assertTrue(self.own.wanted())
        applyqueue._record(self.store, URL % 9, applyqueue.now())
        self.assertFalse(self.own.wanted())

    def test_closes_what_it_opened_when_done(self):
        self.job()
        self.set()
        self.own.look()
        self.set(on=False)
        self.own.busy_at -= browser.IDLE_CLOSE + 1
        self.own.pages = [self.own.base + "#/today", URL % 1]
        self.own.look()
        self.assertTrue(self.own.running, "a form is still open")
        self.own.pages = [self.own.base + "#/today"]
        self.own.look()
        self.assertFalse(self.own.running)
        self.own.start()  # opened by the person
        self.own.busy_at -= browser.IDLE_CLOSE + 1
        self.own.look()
        self.assertTrue(self.own.running)

    def test_a_closed_window_stays_closed_for_a_while(self):
        job = self.job()
        self.set()
        self.own.look()
        self.assertEqual(self.next(True)["task"]["job_id"], job)
        self.own.on = False  # closed while the form was being filled in
        self.own.look()
        self.assertEqual(applyqueue._row(self.store, job)["state"], "queued")
        self.assertEqual(self.own.starts, 1)
        self.own.closed_at -= browser.CLOSED_PAUSE + 1
        self.own.look()
        self.assertEqual(self.own.starts, 2)
        self.store.run("UPDATE applications SET state='filling', attempts=?", (browser.TRIES,))
        self.own.on = False
        self.own.look()
        row = applyqueue._row(self.store, job)
        self.assertEqual((row["state"], row["reason"]), ("needs_you", "tab_closed"))

    def test_one_browser_looks_for_work(self):
        self.job()
        self.set()
        self.assertEqual(self.next(False), {"task": None, "why": "elsewhere", "spot": "show"})
        self.assertIsNotNone(self.next(True)["task"])
        self.job(2)
        self.store.run("DELETE FROM applications")
        self.set(browser="mine")
        self.assertEqual(self.next(True)["why"], "elsewhere")
        self.assertIsNotNone(self.next(False)["task"])

    def test_when_it_cannot_start_the_extension_takes_over(self):
        self.job()
        self.set()
        self.own.error = "Edge couldn't be started"
        self.assertFalse(applyqueue.own_browser(self.app))
        self.assertEqual(self.app.api("GET", "/api/state", {}, {})["apply"]["own"]["used"], False)
        self.assertIsNotNone(self.next(False)["task"])

    def test_the_code_stays_private(self):
        self.assertNotIn(self.own.token, json.dumps(self.store.dump()))
        self.assertNotIn(self.own.token, json.dumps(self.app.api("GET", "/api/settings", {}, {})))
        self.assertEqual(browser.Own(self.app, ("Edge", "/not/there")).token, self.own.token)

    def test_the_copy_of_the_extension(self):
        with tempfile.TemporaryDirectory() as folder:
            place = Path(folder) / "extension"
            for _ in range(2):  # also over an older copy
                browser.stage(place, 8799)
            manifest = json.loads((place / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["version_name"], "app")
            self.assertIn("https://*/*", manifest["host_permissions"])
            self.assertIn("http://127.0.0.1:8799/*", manifest["host_permissions"])
            left = [f.name for f in place.rglob("*.js*") if "127.0.0.1:8765" in f.read_text(encoding="utf-8")]
            self.assertEqual(left, [])
            self.assertEqual((place / "form.js").read_bytes().replace(b"\r\n", b"\n"), (browser.EXTENSION / "form.js").read_bytes().replace(b"\r\n", b"\n"))

    def test_without_a_browser_nothing_changes(self):
        self.app.browser = None
        self.assertIsNone(self.app.api("GET", "/api/apply", {}, {})["own"])
        self.job()
        self.set()
        self.assertIsNotNone(self.next(False)["task"])


if __name__ == "__main__":
    unittest.main()
