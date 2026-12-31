"""Interview preparation. Run with: python -m unittest discover tests"""
import unittest

from tests.test_ai import ME, JOB, WithServer, gh, reply


class Prep(WithServer):
    def setUp(self):
        super().setUp()
        self.id = self.store.add_jobs([gh(1, **JOB)], ME)[0]
        self.at = f"/api/jobs/{self.id}/prep"

    def test_works_without_an_ai(self):
        got = self.ok("GET", self.at)
        self.assertTrue(got["has_profile"])
        self.assertLessEqual({"you", "skills", "work"}, {q["group"] for q in got["questions"]})
        self.assertTrue(all(q["points"] and q["q"].strip() for q in got["questions"]))
        self.assertTrue(3 <= len(got["ask"]) <= 7)
        self.assertFalse(got["ai"])

    def test_notes_stay_and_can_go(self):
        q = self.ok("GET", self.at)["questions"][0]["q"]
        self.ok("PUT", self.at, {"q": q, "note": "Start with the lab"})
        find = lambda: next(x["note"] for x in self.ok("GET", self.at)["questions"] if x["q"] == q)
        self.assertEqual(find(), "Start with the lab")
        self.ok("PUT", self.at, {"q": q, "note": ""})
        self.assertEqual(find(), "")

    def test_notes_survive_a_backup(self):
        q = self.ok("GET", self.at)["questions"][0]["q"]
        self.ok("PUT", self.at, {"q": q, "note": "Start with the lab"})
        self.assertIn("Start with the lab", str(self.store.dump()))

    def ask_ai(self, *questions, ask=()):
        self.ai(builtin="chrome")
        task = self.ok("POST", "/api/ai/start", {"kind": "prep", "job_id": self.id, "builtin": ["chrome"]})
        return self.do(task, [reply(questions=list(questions), ask=list(ask))] * 2)  # a claim is sent back once

    def test_the_ai_adds_questions_but_no_claims(self):
        self.ask_ai({"question": "How would you find a slow link?", "why": "How you search", "points": ["You haven't done this at work, so say how you'd start."]},
                    {"question": "How big was your team?", "why": "Scale", "points": ["You led a team of 40 engineers at Initech."]}, ask=["What broke last month?"])
        got = self.ok("GET", self.at)
        self.assertTrue(got["ai"])
        self.assertIn("How would you find a slow link?", [q["q"] for q in got["questions"] if q["group"] == "ai"])
        self.assertNotIn("40 engineers", str(got["questions"]))
        self.assertIn("What broke last month?", got["ask"])


if __name__ == "__main__":
    unittest.main()
