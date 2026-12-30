"""The LinkedIn companion: rating, keeping, drafting. No AI and no site is ever called here."""
import json
import socketserver
import threading
import unittest
from unittest import mock

from app import ai, companion, trail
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

    def job_with_people(self, n=1):
        other = {"url": f"https://www.linkedin.com/jobs/view/{n}00/", "title": f"Network Engineer {n}", "company": f"Company {n}",
                 "people": [{"name": f"Person {n}", "url": f"https://www.linkedin.com/in/person-{n}/"}], "emails": [f"jobs{n}@company.example"]}
        return {"job_id": self.good("keep", {**POST, **other})["job_id"], "url": f"https://www.linkedin.com/in/person-{n}/"}

    def test_nothing_goes_by_itself_until_turned_on(self):
        self.assertEqual(self.good("options", {})["linkedin"], False)
        self.assertEqual(self.post("claim", self.job_with_people())[0], 409)

    def test_one_message_for_each_job_and_never_twice(self):
        who = self.job_with_people()
        self.good("options", {"linkedin": True, "email": True})
        self.assertEqual(self.good("claim", who), {"ok": True})
        self.assertEqual(self.post("claim", who)[0], 409)
        self.assertEqual(self.post("claim", {"job_id": who["job_id"], "email": "jobs1@company.example"})[0], 409)
        self.good("report", {**who, "state": "sent"})
        self.assertIn("Dossier messaged Person 1", [h["what"] for h in self.store.rows("SELECT what FROM history")])

    def test_a_failed_one_is_not_retried_by_itself(self):
        who = self.job_with_people()
        self.good("options", {"linkedin": True})
        self.good("claim", who)
        out = self.good("report", {**who, "state": "failed", "why": "no button", "stop": True})
        self.assertEqual(out["people"][0]["contacted"], "")
        self.assertFalse(self.good("options", {})["linkedin"], "LinkedIn objected, so sending is off")
        self.good("options", {"linkedin": True})
        self.assertEqual(self.post("claim", who)[0], 409)

    def test_the_gap_and_the_daily_limit(self):
        self.good("options", {"linkedin": True})
        jobs = [self.job_with_people(n) for n in (1, 2, 3)]
        self.good("claim", jobs[0])
        self.assertGreater(self.good("claim", jobs[1])["wait"], 100)
        with mock.patch.object(companion, "GAP", {"linkedin": 0, "email": 0}), mock.patch.object(companion, "PER_DAY", {"linkedin": 2, "email": 2}):
            self.good("claim", jobs[1])
            self.assertEqual(self.post("claim", jobs[2])[0], 409)

    def test_a_backup_neither_holds_the_password_nor_turns_sending_on(self):
        self.store.put(companion.MAIL, {"host": "h", "port": 465, "user": "me@example.test", "password": "secret-pass"})
        self.good("options", {"linkedin": True})
        backup = json.dumps(self.store.dump())
        self.assertNotIn("secret-pass", backup)
        self.assertNotIn("companion_send", backup)

    def test_email_goes_once_with_the_resume(self):
        sent = []

        class Box:
            def send_message(self, message):
                sent.append(message)
                return {}

            def quit(self):
                pass
            close = quit
        job_id = self.job_with_people()["job_id"]
        body = {"job_id": job_id, "email": "jobs1@company.example", "subject": "Application", "body": "Hi,\n\nHello."}
        self.server.app.resume_file = lambda job: ("cv.pdf", "application/pdf", b"%PDF-1.4")
        with mock.patch.object(companion, "_smtp", lambda mail: Box()):
            self.good("mail", {"user": "me@gmail.com", "password": "abcd efgh ijkl mnop"})
            self.good("options", {"email": True})
            self.assertEqual(self.good("email", body)["state"], "sent")
            self.assertEqual(self.post("email", body)[0], 409)
        self.assertEqual(len(sent), 1)
        self.assertEqual((sent[0]["From"], sent[0]["To"]), ("me@gmail.com", "jobs1@company.example"))
        self.assertEqual([a.get_filename() for a in sent[0].iter_attachments()], ["cv.pdf"])

    def test_the_employers_address_comes_from_their_own_site(self):
        pages = {"https://northwind.example/jobs/technician": '<a href="/careers">Careers</a> <a href="/contact">Contact us</a> privacy@northwind.example someone@elsewhere.example',
                 "https://northwind.example/careers": "Write to careers@northwind.example", "https://northwind.example/contact": "info@northwind.example",
                 "https://general.example/": "hello@general.example"}

        def read(url):
            if url not in pages:
                raise OSError("404")
            return url, pages[url]
        job_id = self.good("keep", {**POST, "people": [], "emails": []})["job_id"]
        with mock.patch.object(trail, "read", read):
            out = self.good("employer", {"job_id": job_id, "links": ["https://lnkd.in/abc", "https://northwind.example/jobs/technician"]})
            self.assertEqual(out["searched"], "northwind.example")
            self.assertEqual(out["emails"], [{"address": "careers@northwind.example", "contacted": "", "site": "northwind.example"}])
            other = self.job_with_people(7)["job_id"]
            general = self.good("employer", {"job_id": other, "website": "https://general.example/"})["emails"][-1]
        self.assertTrue(general["manual"])
        self.good("options", {"email": True})
        self.assertEqual(self.post("claim", {"job_id": other, "email": "hello@general.example"})[0], 409)

    def test_only_a_companys_own_website_is_read(self):
        for url in ("https://lnkd.in/x", "https://boards.greenhouse.io/a/jobs/1", "https://127.0.0.1/", "http://localhost/", "file:///etc/passwd", "https://www.linkedin.com/company/x"):
            self.assertIsNone(companion.website(url), url)

    def test_the_ai_can_say_it_is_no_opening(self):
        self.assertEqual(companion.read_fit('{"fit": 80, "why": "x", "opening": false}')["opening"], False)

    def test_email_over_a_real_mail_connection(self):
        got = []

        class Mail(socketserver.StreamRequestHandler):
            def handle(self):
                self.wfile.write(b"220 test\r\n")
                data = False
                for line in self.rfile:
                    if data:
                        got.append(line)
                        if line == b".\r\n":
                            data = False
                            self.wfile.write(b"250 ok\r\n")
                        continue
                    word = line.split()[0].upper()
                    data = word == b"DATA"
                    self.wfile.write({b"EHLO": b"250-test\r\n250 AUTH PLAIN\r\n", b"AUTH": b"235 ok\r\n", b"DATA": b"354 go\r\n", b"QUIT": b"221 bye\r\n"}.get(word, b"250 ok\r\n"))
                    if word == b"QUIT":
                        return
        box = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Mail)
        box.daemon_threads = True
        threading.Thread(target=box.serve_forever, daemon=True).start()
        self.addCleanup(box.server_close)
        self.addCleanup(box.shutdown)
        self.server.app.resume_file = lambda job: ("cv.pdf", "application/pdf", b"%PDF-1.4")
        job_id = self.job_with_people()["job_id"]
        self.good("mail", {"user": "me@example.test", "password": "secret", "host": "127.0.0.1", "port": box.server_address[1]})
        self.good("options", {"email": True})
        out = self.good("email", {"job_id": job_id, "email": "jobs1@company.example", "subject": "Application", "body": "Hello."})
        self.assertEqual(out["state"], "sent", out)
        self.assertIn(b"To: jobs1@company.example\r\n", got)


if __name__ == "__main__":
    unittest.main()
