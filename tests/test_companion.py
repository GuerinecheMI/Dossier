"""The LinkedIn companion: rating, keeping, drafting. No AI and no site is ever called here."""
import json
import unittest
from unittest import mock

from app import ai, companion
from tests.test_apply import Base

POST = {"url": "https://www.linkedin.com/jobs/view/123/", "title": "Network Engineer", "company": "Northwind Telecom", "location": "Worldwide",
        "description": "We run fibre networks. You will use Python to find faults.", "emails": ["jobs@northwind.example", "x@linkedin.com", "not an address"],
        "people": [{"name": "Sara Example", "role": "Talent Partner", "url": "https://www.linkedin.com/in/sara-example/?a=1"},
                   {"name": "Elsewhere", "url": "https://evil.example/in/x"}]}


class Companion(Base):
    def post(self, path, body):
        return self.call("POST", f"/api/ext/companion/{path}", body, {"X-Dossier-Token": self.store.get("token")})

    def good(self, path, body):
        status, out = self.post(path, body)[:2]
        self.assertEqual(status, 200, out)
        return out

    def test_seeing_a_job_saves_nothing(self):
        out = self.good("see", POST)
        self.assertGreater(out["score"], 40)
        self.assertIsNone(out["job_id"])
        self.assertEqual(self.store.rows("SELECT * FROM jobs"), [])

    def test_only_linkedin_pages(self):
        self.assertEqual(self.post("see", {**POST, "url": "https://evil.example/jobs/view/1/"})[0], 400)

    def test_keeping_saves_once_with_real_people_and_addresses_only(self):
        first = self.good("keep", POST)
        again = self.good("keep", POST)
        self.assertEqual(first["job_id"], again["job_id"])
        self.assertFalse(again["new"])
        self.assertEqual([p["url"] for p in again["people"]], ["https://www.linkedin.com/in/sara-example/"])
        self.assertEqual([e["address"] for e in again["emails"]], ["jobs@northwind.example"])
        job = self.store.job(first["job_id"])
        self.assertEqual(job["status"], "shortlist")

    def test_a_plain_draft_without_ai_then_marked_sent(self):
        job_id = self.good("keep", POST)["job_id"]
        who = {"job_id": job_id, "url": "https://www.linkedin.com/in/sara-example/"}
        out = self.good("draft", who)
        self.assertNotIn("task", out)
        self.assertTrue(out["draft"]["note"].startswith("Hi Sara, I'm applying for the Network Engineer role at Northwind Telecom."))
        self.assertLessEqual(len(out["draft"]["note"]), companion.NOTE_LIMIT)
        self.assertIn("Python", out["draft"]["message"])
        self.assertEqual(out["contacted"], "")
        self.assertTrue(self.good("sent", who)["people"][0]["contacted"])
        self.assertTrue(self.good("draft", who)["contacted"])
        self.assertIn("You messaged Sara Example", [h["what"] for h in self.store.rows("SELECT what FROM history")])

    def test_no_message_to_someone_who_is_not_on_the_job(self):
        job_id = self.good("keep", POST)["job_id"]
        for who in ({"url": "https://www.linkedin.com/in/stranger/"}, {"email": "stranger@example.test"}, {}):
            self.assertEqual(self.post("draft", {"job_id": job_id, **who})[0], 400, who)

    def use_claude(self):
        self.ok("PUT", "/api/ai/key", {"who": "anthropic", "key": "sk-test-0123456789abcdefghij"})
        _, settings = self.call("GET", "/api/settings")[:2]
        settings.pop("token")
        self.ok("PUT", "/api/settings", {**settings, "ai": {**settings["ai"], "writer": "anthropic"}})

    def carry_out(self, task, reply):
        sent = []
        def fake(url, headers, body, local=False):
            sent.append(body)
            return {"content": [{"type": "text", "text": json.dumps(reply)}], "stop_reason": "end_turn"}
        with mock.patch.object(ai, "_post", fake):
            for _ in range(3):
                status, out = self.call("POST", "/api/ext/ai/run", {"id": task["id"]}, {"X-Dossier-Token": self.store.get("token")})[:2]
                if "task" not in out:
                    break
                task = out["task"]
        return status, out, sent

    def test_haiku_rates_the_job_without_contact_details(self):
        self.use_claude()
        task = self.good("fit", POST)["task"]
        status, out, sent = self.carry_out(task, {"fit": 130, "why": "Your Python fits."})
        self.assertEqual(out["result"], {"fit": 100, "why": "Your Python fits."})
        self.assertEqual(sent[0]["model"], "claude-haiku-5-5")
        for private in ("t@example.com", "+213", "Test Person", "Sara"):
            self.assertNotIn(private, json.dumps(sent))

    def test_the_ai_is_not_asked_past_the_days_allowance(self):
        self.use_claude()
        with mock.patch.object(companion, "DAILY_READS", 1):
            self.assertIn("task", self.good("fit", POST))
            self.assertEqual(self.good("fit", POST), {"limit": True})

    def test_an_ai_draft_gets_the_greeting_here_and_inventions_are_refused(self):
        self.use_claude()
        job_id = self.good("keep", POST)["job_id"]
        who = {"job_id": job_id, "url": "https://www.linkedin.com/in/sara-example/"}
        honest = {"note": "I'm applying for the Network Engineer role. I use Python.", "subject": "Network Engineer application",
                  "message": "I'm applying for the Network Engineer role. I use Python and I study telecoms, so finding faults in fibre networks is work I want. Are you the person to ask?"}
        status, out, sent = self.carry_out(self.good("draft", who)["task"], honest)
        self.assertEqual(status, 200, out)
        self.assertTrue(out["result"]["draft"]["message"].startswith("Hi Sara,\n\n"))
        self.assertNotIn("Sara", json.dumps(sent))
        status, out, _ = self.carry_out(self.good("draft", who)["task"], {**honest, "message": honest["message"] + " I led 40 engineers at Vodafone."})
        self.assertEqual(status, 422, out)


if __name__ == "__main__":
    unittest.main()
