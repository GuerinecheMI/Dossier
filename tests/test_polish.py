"""The resume score and its suggestions. Run with: python -m unittest discover tests"""
import tempfile
import unittest
from pathlib import Path

from tests.test_dossier import make
from app import polish
from app.core import Refused
from app.db import Store
from app.server import App, clean_profile

ME = clean_profile({
    "full_name": "Test Person", "email": "t@example.com", "phone": "+213 000", "city": "Algiers", "github": "https://github.com/example", "headline": "Network engineer",
    "summary": "I look after small networks.", "skills": ["Python", "Networking", "Linux"],
    "projects": [{"name": "Lab monitor", "summary": "Responsible for building a Python service that checks 24 switches in the lab", "skills": ["Python", "Networking"]},
                 {"name": "Door sensor", "summary": "A small sensor that reports when the door of the lab opens", "skills": ["ESP32"]}]})
POST = make(description="We need a network engineer.\n\nRequirements:\n- Python\n- Linux\n- Kubernetes")


class Polish(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = Store(Path(folder.name))
        self.addCleanup(self.store.con.close)
        self.store.put("profile", ME)
        self.app = App(self.store, 0)
        self.id = self.store.add_jobs([{**POST, "source": "x", "posted": ""}], ME)[0]

    def see(self):
        return polish.view(self.app, self.app.need(self.id), self.app.resume(self.id))

    def answer(self, **body):
        polish.answer(self.app, self.id, body)
        return self.see()

    def test_score_adds_up_and_says_what_is_missing(self):
        got = self.see()["score"]
        self.assertEqual(got["score"], round(100 * sum(p["got"] for p in got["parts"]) / sum(p["of"] for p in got["parts"])))
        skills = next(p for p in got["parts"] if p["name"] == "Skills from the post")
        self.assertIn("Kubernetes", skills["say"])
        self.assertLess(skills["got"], skills["of"])
        self.assertTrue(all(0 <= p["got"] <= p["of"] for p in got["parts"]))

    def test_an_empty_profile_scores_low(self):
        self.store.put("profile", clean_profile({"full_name": "Test Person"}))
        self.assertLess(self.see()["score"]["score"], 35)

    def test_a_suggestion_changes_nothing_until_accepted(self):
        was = self.app.resume(self.id)["doc"]
        offer = next(x for x in self.see()["offers"] if x["before"].startswith("Responsible for"))
        self.assertEqual(offer["after"], "Built a Python service that checks 24 switches in the lab")
        self.assertEqual((offer["by"], offer["about"]), ("rules", "Lab monitor"))
        self.assertEqual(self.app.resume(self.id)["doc"], was)
        before = self.see()["score"]["score"]
        after = self.answer(accept=[offer["id"]])
        self.assertIn("Built a Python service", str(self.app.resume(self.id)["doc"]))
        self.assertNotIn("Responsible for", str(self.app.resume(self.id)["doc"]))
        self.assertGreater(after["score"]["score"], before)
        self.assertNotIn(offer["id"], [x["id"] for x in after["offers"]])

    def test_declined_stays_away_until_asked_for(self):
        offer = self.see()["offers"][0]
        got = self.answer(decline=[offer["id"]])
        self.assertEqual((offer["id"] in [x["id"] for x in got["offers"]], got["declined"]), (False, 1))
        got = self.answer(again=True)
        self.assertEqual((offer["id"] in [x["id"] for x in got["offers"]], got["declined"]), (True, 0))

    def test_ai_suggestions_wait_too(self):
        polish.put(self.app, self.id, {"headline": "Network and Linux engineer", "summary": "", "rewrite": {}})
        offer = next(x for x in self.see()["offers"] if x["by"] == "ai")
        self.assertEqual((offer["before"], offer["after"]), ("Network engineer", "Network and Linux engineer"))
        self.answer(accept=[offer["id"]])
        self.assertEqual(self.app.resume(self.id)["doc"]["headline"], "Network and Linux engineer")

    def test_an_unknown_suggestion_is_refused(self):
        with self.assertRaises(Refused):
            self.answer(accept=["nothing"])

    def test_a_sent_resume_gets_none(self):
        self.app.job_action("POST", self.id, "status", {"status": "applied"})
        self.assertEqual(self.see()["offers"], [])

    def test_openings(self):
        for line, want in (("Responsible for installing and configuring switches", "Installed and configured switches"), ("I wrote the manual", "Wrote the manual"),
                           ("In charge of safety", "In charge of safety"), ("Responsible for juggling tasks", "Responsible for juggling tasks"), ("Built a site", "Built a site")):
            self.assertEqual(polish._opening(line), want)

    def test_a_plural_is_not_a_suggestion(self):
        job = {**POST, "description": "Requirements:\n- VLAN\n- Kubernetes"}
        self.assertEqual(polish.plain(job, [{"text": "Set up VLANs for guests", "source": "Set up VLANs for guests"}]), [])


if __name__ == "__main__":
    unittest.main()
