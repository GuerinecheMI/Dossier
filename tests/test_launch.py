"""The Start applying button: it shows exactly what would go out, and starts nothing else."""
import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import applyqueue, launch  # noqa: E402
from app.db import Store, now  # noqa: E402
from app.server import clean_profile, make_server  # noqa: E402

ME = clean_profile({"full_name": "Test Person", "email": "t@example.com", "country": "Portugal", "city": "Porto", "phone": "+351 1", "skills": ["Python", "Linux"],
                    "experience": [{"title": "Network Engineer", "place": "Example", "dates": "2020 to Present", "bullets": ["Ran networks"], "skills": ["Linux"]}],
                    "preferences": {"titles": ["Network Engineer"]}})


def post(n, company="", score=80, url=None, **k):
    return {"title": "Network Engineer", "company": company or f"Example {n}", "url": url or f"https://job-boards.greenhouse.io/example{n}/jobs/{1000 + n}", "location": "Worldwide",
            "description": "Python and Linux work.", "source": "Greenhouse", "wants": score, **k}


class Launch(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.server = make_server(Store(self.dir.name), 0)
        self.app, self.store = self.server.app, self.server.app.store
        self.addCleanup(self.store.con.close)
        self.addCleanup(self.server.server_close)
        self.store.put("profile", ME)

    def add(self, *jobs):
        ids = []
        for j in jobs:
            i = self.store.add_jobs([j], ME)[0]
            self.store.run("UPDATE jobs SET score=? WHERE id=?", (j["wants"], i))
            ids.append(i)
        return ids

    def next(self):
        return self.app.api("GET", "/api/next", {}, {})

    def start(self, **k):
        return self.app.api("POST", "/api/start", {}, k)

    def status(self, i):
        return self.store.job(i)["status"]

    def test_best_first_and_only_what_can_be_sent(self):
        weak, good, best = self.add(post(1, score=40), post(2, score=72), post(3, score=91))
        self.add(post(4, score=99, url="https://example.com/jobs/4", source="Example"))  # no form that Dossier can fill in
        blocked, = self.add(post(5, score=95))
        self.store.run("UPDATE jobs SET blocked=1 WHERE id=?", (blocked,))
        got = self.next()
        self.assertEqual([j["id"] for j in got["jobs"]], [best, good])
        self.assertEqual((got["total"], got["left"], got["on"], got["every_day"]), (2, 10, False, False))
        self.assertIn("Network Engineer", got["jobs"][0]["letter"])
        self.assertLessEqual({"title", "company", "score", "location", "logo", "status", "url"}, set(got["jobs"][0]))
        self.assertEqual([self.status(i) for i in (weak, good, best)], ["inbox"] * 3)  # looking changes nothing
        self.assertEqual(self.store.job(best)["letter"], "")

    def test_approved_jobs_go_first_and_waiting_ones_stay_out(self):
        a, b, c = self.add(post(1, score=90), post(2, score=60), post(3, score=80))
        self.app.approve(b, False)
        self.app.approve(c, False)
        applyqueue._queue(self.app, self.app.need(c))
        applyqueue._set(self.store, c, state="questions")
        self.assertEqual([j["id"] for j in self.next()["jobs"]], [b, a])

    def test_a_job_someone_shortlisted_comes_before_a_better_match(self):
        a, b = self.add(post(1, score=95), post(2, score=30))
        self.app.api("POST", f"/api/jobs/{b}/status", {}, {"status": "shortlist"})
        self.assertEqual([j["id"] for j in self.next()["jobs"]], [b, a])

    def test_no_company_gets_a_pile_of_applications(self):
        self.add(*(post(n, title=f"Network Engineer {n}", company="Example Giant", score=90 - n, url=f"https://jobs.lever.co/giant/00000000-0000-0000-0000-{n:012d}", source="Lever") for n in range(6)), post(9, score=60))
        got = self.next()
        self.assertEqual([j["company"] for j in got["jobs"]], ["Example Giant"] * launch.SAME_COMPANY + ["Example 9"])

    def test_a_posting_that_went_out_is_never_offered_again(self):
        old, = self.add(post(1, score=90))
        self.app.approve(old, False)
        applyqueue._queue(self.app, self.app.need(old))
        applyqueue._applied(self.app, old)
        self.add(post(1, company="Another Name", score=95, url="https://boards.greenhouse.io/other/jobs/1001"))
        self.assertEqual(self.next()["jobs"], [])

    def test_a_letter_with_something_untrue_is_left_out(self):
        i, = self.add(post(1, score=90))
        self.store.run("UPDATE jobs SET letter='I have used Kubernetes for 9 years' WHERE id=?", (i,))
        self.assertEqual(self.next()["jobs"], [])

    def test_the_daily_limit_counts_what_went_out_today(self):
        applyqueue.keep_settings(self.store, self.store.get("settings") or {}, {"daily": 3})
        ids = self.add(*(post(n, score=90 - n) for n in range(6)))
        self.app.approve(ids[0], False)
        applyqueue._queue(self.app, self.app.need(ids[0]))
        applyqueue._record(self.store, "https://job-boards.greenhouse.io/example0/jobs/1000", now())
        applyqueue._applied(self.app, ids[0])
        got = self.next()
        self.assertEqual((got["sent_today"], got["left"], len(got["jobs"]), got["total"]), (1, 2, 2, 5))

    def test_start_sends_exactly_the_chosen_ones(self):
        a, b, c = self.add(post(1, score=90), post(2, score=80), post(3, score=70))
        ready, = self.add(post(4, score=65))
        self.app.approve(ready, False)
        got = self.start(ids=[a, c], drop=[ready])
        self.assertEqual(got["approved"], 2)
        self.assertEqual([self.status(i) for i in (a, b, c, ready)], ["ready", "inbox", "ready", "shortlist"])
        self.assertTrue(self.store.job(a)["letter"])
        s = applyqueue.settings(self.store)
        self.assertEqual((s["on"], s["pick"]), (True, False))
        self.assertTrue(self.app.api("GET", "/api/apply", {}, {})["settings"]["on"])
        # What the extension would be given is the first of the chosen ones, and nothing else after them.
        claimed = [applyqueue._claim(self.app, {})["task"]["job_id"]]
        self.store.run("UPDATE applications SET state='needs_you' WHERE job_id=?", (claimed[0],))
        claimed.append(applyqueue._claim(self.app, {})["task"]["job_id"])
        self.store.run("UPDATE applications SET state='needs_you' WHERE job_id=?", (claimed[1],))
        self.assertEqual((claimed, applyqueue._claim(self.app, {})["task"]), ([a, c], None))

    def test_they_go_out_in_the_order_of_the_list(self):
        ids = self.add(post(1, score=60), post(2, score=95), post(3, score=80))
        order = [j["id"] for j in self.next()["jobs"]]
        self.assertEqual(order, [ids[1], ids[2], ids[0]])
        self.start(ids=order)
        self.assertEqual([j["id"] for j in self.next()["jobs"]], order)
        self.assertEqual(applyqueue._claim(self.app, {})["task"]["job_id"], order[0])

    def test_every_day_is_only_on_when_asked_for(self):
        a, = self.add(post(1, score=90))
        self.start(ids=[a], every_day=True)
        self.assertTrue(applyqueue.settings(self.store)["pick"])
        self.start(ids=[], every_day=False)
        self.assertFalse(applyqueue.settings(self.store)["pick"])

    def test_undo_takes_the_approvals_back(self):
        a, b = self.add(post(1, score=90), post(2, score=80))
        token = self.start(ids=[a, b])["undo"]
        self.app.api("POST", "/api/undo", {}, {"token": token})
        self.assertEqual([self.status(a), self.status(b)], ["inbox", "inbox"])

    def test_bad_requests_change_nothing(self):
        a, = self.add(post(1, score=90))
        web, = self.add(post(2, score=90, url="https://example.com/2", source="Example"))
        for body in ({"ids": "all"}, {"ids": [True]}, {"ids": [a] * 1 + list(range(1000, 1060))}, {"ids": [web]}, {"ids": [a], "drop": "x"}):
            with self.assertRaises(Exception, msg=body):
                self.start(**body)
            self.assertFalse(applyqueue.settings(self.store)["on"], body)
            self.assertEqual(self.status(a), "inbox")

    def test_a_big_inbox_answers_quickly(self):
        self.store.add_jobs([post(n, source="Greenhouse", url=f"https://careers.example.com/{n}?gh_jid={n}") for n in range(4000)], ME)
        self.add(*(post(9000 + n, score=70) for n in range(30)))
        started = time.perf_counter()
        self.assertEqual(len(self.next()["jobs"]), 10)
        self.assertLess(time.perf_counter() - started, 1.5)

    # ----- the practice copy -----
    def test_practice_sends_nothing_but_shows_how_it_goes(self):
        self.app.practice = "abc"
        ids = self.add(*(post(n, score=90 - n) for n in range(4)))
        self.start(ids=ids, pace=0)
        for _ in range(100):
            items = {i["job_id"]: i for i in self.app.api("GET", "/api/apply", {}, {})["items"]}
            if sum(i["state"] == "applied" for i in items.values()) == 3 and any(i["state"] == "questions" for i in items.values()):
                break
            time.sleep(0.05)
        asked = next(i for i in items.values() if i["state"] == "questions")
        self.app.api("POST", f"/api/apply/{asked['job_id']}/answers", {}, {"answers": [{"question": q["question"], "answer": (q["options"] or ["In January"])[0]} for q in asked["questions"]]})
        for _ in range(100):
            if all(self.status(i) == "applied" for i in ids):
                break
            time.sleep(0.05)
        self.assertEqual([self.status(i) for i in ids], ["applied"] * 4)

    def test_only_the_practice_copy_pretends(self):
        a, = self.add(post(1, score=90))
        before = threading.active_count()
        self.start(ids=[a])
        time.sleep(0.2)
        self.assertEqual(self.status(a), "ready")
        self.assertLessEqual(threading.active_count(), before)
        self.assertEqual(json.loads(json.dumps(self.next()))["on"], True)


if __name__ == "__main__":
    unittest.main()
