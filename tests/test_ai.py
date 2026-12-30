"""The AI: its guidelines, the checks on what it writes, the keys, and its part in auto-apply. No AI is ever called here."""
import io
import json
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import ai, apply, core, resume, writer  # noqa: E402
from app.server import clean_profile  # noqa: E402
from tests.test_apply import Base, field, gh  # noqa: E402

ME = clean_profile({
    "full_name": "Amina Test", "first_name": "Amina", "last_name": "Test", "email": "amina@example.test", "phone": "+213 555 00 00 00", "city": "Algiers",
    "country": "Algeria", "github": "https://github.com/amina", "headline": "Network and embedded engineer", "intro": "I study telecoms in Algiers",
    "summary": "Telecoms student who builds network tools.", "availability": "Available 20 hours a week", "years_experience": 1,
    "skills": ["Python", "Linux", "Wireshark", "OSPF", "ESP32"],
    "projects": [{"name": "Packetlight", "summary": "A tool that reads packets on a small network and warns about port scans. Tested with 12 devices.", "skills": ["Python", "Linux"]},
                 {"name": "Door sensor", "summary": "An ESP32 board that turns door movements into messages.", "skills": ["ESP32"]}],
    "experience": [{"title": "Lab assistant", "place": "University of Algiers", "dates": "2025 to 2026", "bullets": ["Helped 30 students set up routers and check OSPF routes", "Was responsible for keeping the lab's Linux machines updated"]}],
    "education": [{"title": "Telecommunications", "place": "University of Algiers", "dates": "2023 to 2026"}], "languages": [{"name": "Arabic", "level": "native"}, {"name": "English", "level": "C1"}]})
JOB = {"title": "Network Technician", "company": "Northwind Telecom", "location": "Worldwide",
       "description": "We run fibre networks for small towns in Kenya. You will use Python and Wireshark to find faults. Ansible is a plus."}
KEY = "sk-test-0123456789abcdefghij"
GOOD = ("I like finding out why a network misbehaves, and that is most of this job. I built Packetlight, a Python tool that reads packets on a small network "
        "and warns about port scans, and I tested it with 12 devices. In the lab I helped students check OSPF routes. Your fibre networks for small towns "
        "in Kenya need the same patient work.")


def reply(**data):
    return json.dumps(data)


class Checks(unittest.TestCase):
    def wrong(self, text):
        return writer.problems(text, writer.facts(ME), JOB)

    def test_honest_text_passes(self):
        self.assertEqual(self.wrong(GOOD), [])
        self.assertEqual(self.wrong("I'd like to join Northwind Telecom as a Network Technician. I use Wireshark and Linux."), [])

    def test_inventions_are_caught(self):
        for text, what in (("I used Ansible every day.", "Ansible"), ("I tested it with 40 devices.", "40"), ("I led the lab.", "led"),
                           ("I worked at Vodafone for a while.", "Vodafone"), ("I have five projects like this.", "5"), ("I hold a CCNA.", "CCNA"),
                           ("I am a senior engineer.", "senior"), ("I'm passionate about networks.", "passionate"), ("Dear [Hiring Manager], hello.", "a placeholder"),
                           ("See https://evil.example/x for more.", "https://evil.example/x"), ("I improved speed by 20 percent.", "percent")):
            self.assertIn(what, self.wrong(text), text)

    def test_the_post_lends_no_skills(self):
        self.assertIn("Ansible", self.wrong("As the post asks, I know Ansible well."))

    def test_the_posts_word_for_the_same_thing_is_backed(self):
        me = clean_profile({"skills": ["JS", "k8s", "Postgres", "Zabbix"], "headline": "Web developer", "experience": [
            {"title": "Support agent", "place": "Harbour Net", "dates": "March 2021 - April 2024", "bullets": ["Customer service by phone", "Fixed routers in 200 homes"]}]})
        wrong = lambda text: writer.problems(text, writer.facts(me), JOB, me)
        for text in ("I write JavaScript.", "I deployed it on Kubernetes.", "I use PostgreSQL.", "I did Customer Support by phone.", "I helped clients.", "I did Network Troubleshooting in 200 homes.",
                     "I did network monitoring with Zabbix.", "I have three years of experience in customer support.", "I haven't used Ansible yet.", "Your clients live in small towns."):
            self.assertEqual(wrong(text), [], text)
        for text, what in (("I write TypeScript.", "TypeScript"), ("I know Docker.", "Docker"), ("I use MySQL.", "MySQL"), ("I use Nagios.", "Nagios"), ("I managed the support team.", "manag"),
                           ("I have four years of experience in customer support.", "four years"), ("I have 3 years of JavaScript.", "3 years"), ("I have 200 years of experience.", "200 years"),
                           ("There is no project where I haven't used Ansible.", "Ansible"), ("I haven't used Ansible much.", "Ansible"), ("I'm a network engineer.", "network engineer"),
                           ("I ran it in production.", "production")):
            self.assertIn(what, wrong(text), text)

    def test_a_word_that_only_looks_alike_backs_nothing(self):
        me = "Experience with custom cables. I found bugs in a product. A special project. I go to university."
        for text, what in (("I am an expert.", "expert"), ("I served customers.", "customers"), ("It ran in production.", "production"), ("I founded a club.", "founded"),
                           ("I am a specialist.", "specialist"), ("I use Go daily.", "Go")):
            self.assertIn(what, writer.problems(text, me, JOB), text)
        self.assertEqual(writer.problems("I cut errors by 20 percent.", "Cut errors by 20%", JOB), [])

    def test_the_post_lends_no_employers_or_products(self):
        job = {**JOB, "description": "Barclays is one of our clients. We use Zuora."}
        for text, what in (("I worked at Barclays.", "Barclays"), ("I use Zuora daily.", "Zuora"), ("I worked for Northwind Telecom.", "Northwind Telecom")):
            self.assertIn(what, writer.problems(text, writer.facts(ME), job, ME), text)
        self.assertEqual(writer.problems("Your Zuora setup interests me, and so does your work for Barclays.", writer.facts(ME), job, ME), [])

    def test_the_draft_lends_no_skills(self):
        job = {**JOB, "title": "Docker Engineer"}
        draft = core.write_letter(job, ME)
        self.assertEqual(writer.read_letter(reply(letter=GOOD + " I know Docker."), job, ME, draft)[1], ["Docker"])
        self.assertEqual(writer.read_letter(reply(letter=GOOD + "\n\nAmina Test"), job, ME, draft)[1], [])

    def test_the_ai_is_told_to_use_the_posts_words(self):
        for guide in (writer.ANSWER, writer.LETTER, writer.CV):
            self.assertIn(writer.WORDING, guide)
            self.assertIn(writer.TRUTH, guide)

    def test_contact_details_never_go_to_an_ai(self):
        job = {**JOB, "id": 1}
        made = resume.build(job, ME)
        tasks = [writer.letter_task(job, ME, "Hi", ""), writer.cv_task(job, ME, made, writer.cv_lines(made, ME)),
                 writer.answer_task({"question": "Why us?", "type": "textarea", "options": []}, job, ME), writer.fields_task(["Vorname"])]
        for t in tasks:
            for private in (ME["email"], ME["phone"], "amina"):
                self.assertNotIn(private, (t["system"] + t["prompt"]).lower())

    def test_tidy(self):
        self.assertEqual(writer.tidy('"I built it — in Python."'), "I built it, in Python.")
        self.assertEqual(writer.tidy("2025–2026"), "2025–2026")


class Questions(unittest.TestCase):
    def q(self, question, type="textarea", options=(), **k):
        return {"question": question, "type": type, "options": list(options), "multiple": False, "consent": False, **k}

    def test_what_the_ai_may_draft(self):
        for text in ("Why do you want to join us?", "Describe a project you are proud of", "What interests you about this role?"):
            self.assertTrue(writer.may_draft(self.q(text)), text)
        for text in ("What is your expected salary?", "Do you need visa sponsorship?", "Gender", "What is your notice period?", "Passport number",
                     "Were you referred by an employee?", "I agree to the terms", "Have you ever been convicted?", "What is your nationality?"):
            self.assertFalse(writer.may_draft(self.q(text)), text)
        self.assertFalse(writer.may_draft(self.q("I have read it", consent=True)))
        self.assertFalse(writer.may_draft(self.q("Why do you want to work here? Please do not use AI to write your answer.")))

    def test_employers_that_want_no_ai(self):
        for text in ("Please don’t use ChatGPT to answer these questions.", "AI-generated applications will be rejected.", "Write your letter without AI assistance, please.",
                     "Do not submit AI written responses"):
            self.assertTrue(writer.own_words(text), text)
        for text in ("You will use AI tools every day", "Experience with ChatGPT and other LLMs", "AI-generated content is allowed", "We don't use AI to screen people", "Never stop learning about AI", "", None):
            self.assertFalse(writer.own_words(text), text)

    def test_only_prose_or_quoted_facts_go_unseen(self):
        self.assertTrue(writer.sure(self.q("Why us?"), GOOD, ME))
        self.assertFalse(writer.sure(self.q("English level", "select", ["B2", "C1"]), "C1", ME))
        self.assertTrue(writer.sure(self.q("Your current field", "text"), "Telecommunications", ME))
        self.assertFalse(writer.sure(self.q("Your current field", "text"), "Electrical engineering", ME))

    def test_reading_answers(self):
        q = self.q("Why us?")
        self.assertEqual(writer.read_answer(reply(known=True, answer=GOOD), q, JOB, ME), (GOOD, []))
        self.assertEqual(writer.read_answer(reply(known=False, answer="?"), q, JOB, ME), ("", []))
        self.assertTrue(writer.read_answer("I can't", q, JOB, ME)[1])
        pick = self.q("English level", "select", ["B2", "C1"])
        self.assertEqual(writer.read_answer(reply(known=True, answer="C1"), pick, JOB, ME), ("C1", []))
        self.assertTrue(writer.read_answer(reply(known=True, answer="C2"), pick, JOB, ME)[1])

    def test_fields(self):
        labels = ["Rufname", "E-Mail des Vorgesetzten", "Referrer's email"]
        got = writer.read_fields(reply(fields=[{"n": 1, "asks": "first_name"}, {"n": 3, "asks": "email"}, {"n": 9, "asks": "email"}, {"n": 2, "asks": "none"}]), labels)
        self.assertEqual(got, {"Rufname": "first_name"})
        f = [field("a", "Rufname"), field("b", "Kontakt", "email")]
        plan = apply.plan_form(f, ME, [], "", JOB, None, {"Rufname": "first_name", "Kontakt": "phone"})
        self.assertEqual(plan["values"], {"a": "Amina"})
        self.assertEqual([q["question"] for q in plan["questions"]], ["Kontakt"], "a phone number never lands in an email field")

    def test_buttons_that_do_more_than_open_are_never_pressed(self):
        texts = ["Bewerbung starten", "Sign in with Google", "Submit application", "Pay now"]
        self.assertEqual(writer.read_button(reply(n=1), texts), "Bewerbung starten")
        for n in (0, 2, 3, 4, 9, "1", None):
            self.assertEqual(writer.read_button(reply(n=n), texts), "", n)


class Cv(unittest.TestCase):
    def setUp(self):
        self.made = resume.build(JOB, ME)
        self.lines = writer.cv_lines(self.made, ME)

    def at(self, start):
        return next(i for i, x in enumerate(self.lines, 1) if x["text"].startswith(start))

    def test_good_lines_are_used_and_the_rest_stays(self):
        lab, linux, glove = self.at("Helped 30"), self.at("Was responsible"), self.at("An ESP32")
        got, bad = writer.read_cv(reply(headline="Network engineer", summary="Telecoms student in Algiers who builds network tools in Python and tests them on Linux.", lines=[
            {"n": lab, "text": "Helped 30 students configure routers and verify OSPF routes"},
            {"n": linux, "text": "Kept the lab's Linux machines updated with Python scripts"},  # Python isn't in this entry
            {"n": glove, "text": "Built a glove that types"}]), JOB, ME, self.lines)
        self.assertEqual(got["headline"], "Network engineer")
        self.assertIn("summary", got)
        self.assertEqual(list(got["rewrite"].values()), ["Helped 30 students configure routers and verify OSPF routes", "Built a glove that types"])
        self.assertTrue(any("Python" in b for b in bad), bad)

    def test_the_posts_word_in_a_headline_and_a_line(self):
        me = clean_profile({**ME, "headline": "JS developer", "projects": [{"name": "Shopfront", "summary": "A small shop site written in JS and run on k8s", "skills": ["JS", "k8s"]}]})
        lines = writer.cv_lines(resume.build(JOB, me), me)
        n = next(i for i, x in enumerate(lines, 1) if x["text"].startswith("A small shop"))
        got, bad = writer.read_cv(reply(headline="JavaScript developer", summary="", lines=[{"n": n, "text": "Built a small shop site in JavaScript and ran it on Kubernetes"}]), JOB, me, lines)
        self.assertEqual((got["headline"], len(got["rewrite"]), bad), ("JavaScript developer", 1, []))
        got, bad = writer.read_cv(reply(headline="TypeScript developer", summary="", lines=[{"n": n, "text": "Built a small shop site in Angular and ran it on Docker"}]), JOB, me, lines)
        self.assertEqual(got, {"rewrite": {}})

    def test_a_number_may_not_get_lost_or_change(self):
        lab = self.at("Helped 30")
        for text in ("Helped students set up routers and check OSPF routes", "Helped 300 students set up routers and check OSPF routes"):
            got, bad = writer.read_cv(reply(headline="", summary="", lines=[{"n": lab, "text": text}]), JOB, ME, self.lines)
            self.assertEqual(got["rewrite"], {}, text)
            self.assertTrue(bad)

    def test_headline_is_made_of_the_persons_own_words(self):
        for text in ("Senior network architect", "Cybersecurity engineer", "Northwind technician"):
            self.assertNotIn("headline", writer.read_cv(reply(headline=text, summary="", lines=[]), JOB, ME, self.lines)[0], text)

    def test_resume_uses_the_new_wording_until_the_profile_changes(self):
        old = "Helped 30 students set up routers and check OSPF routes"
        choices = {"rewrite": {old: "Taught 30 students to set up routers"}}
        made = resume.build(JOB, ME, choices)
        self.assertIn("Taught 30 students to set up routers", json.dumps(made))
        self.assertEqual(resume.check_facts(made["doc"], ME, choices), [])
        self.assertTrue(resume.check_facts(made["doc"], ME))
        changed = json.loads(json.dumps(ME))
        changed["experience"][0]["bullets"][0] = "Helped 31 students"
        self.assertNotIn("Taught", json.dumps(resume.build(JOB, changed, choices)))


class WithServer(Base):
    def setUp(self):
        super().setUp()
        self.ok("PUT", "/api/profile", ME)
        self.asked = []

    def key(self, who="anthropic", **settings):
        self.ok("PUT", "/api/ai/key", {"who": who, "key": KEY})
        self.ai(writer=who, **settings)

    def ai(self, **change):
        now = self.ok("GET", "/api/settings")
        self.ok("PUT", "/api/settings", {**now, "ai": {**now["ai"], **change}})

    def answers(self, *texts):
        """The AI company answers with these, one after the other."""
        texts = list(texts)

        def post(url, headers, body, local=False):
            self.asked.append((url, headers, body))
            text = texts.pop(0) if len(texts) > 1 else texts[0]
            if isinstance(text, Exception):
                raise text
            if "anthropic" in url:
                return {"stop_reason": "end_turn", "content": [{"type": "thinking"}, {"type": "text", "text": text}]}
            return {"status": "completed", "output": [{"type": "reasoning"}, {"type": "message", "content": [{"type": "output_text", "text": text}]}]}
        p = mock.patch.object(ai, "_post", post)
        p.start()
        self.addCleanup(p.stop)

    def do(self, task, texts=None, ext=False):
        """Carries out a task the way the browser does."""
        for _ in range(4):
            call = (lambda path, body: self.ext(path, body)) if ext else (lambda path, body: self.ok("POST", "/api/ai/" + path, body))
            out = call("text", {"id": task["id"], "text": texts.pop(0)}) if task["by"] == "builtin" else call("run", {"id": task["id"]})
            if "result" in out:
                return out["result"]
            task = out.get("task", task)
        self.fail("no result")

    def ext(self, path, body):
        code, out = self.call("POST", "/api/ext/ai/" + path, body, {"X-Dossier-Token": self.store.get("token")})
        self.assertEqual(code, 200, out)
        return out

    def step(self, path, body):
        code, out = self.call("POST", "/api/ext/apply/" + path, body, {"X-Dossier-Token": self.store.get("token")})
        self.assertEqual(code, 200, out)
        return out


class Keys(WithServer):
    def test_a_key_is_never_shown_or_backed_up_and_survives_a_restore(self):
        self.key("openai")
        for path in ("/api/settings", "/api/backup", "/api/state", "/api/apply"):
            self.assertNotIn(KEY, json.dumps(self.ok("GET", path)), path)
        self.assertEqual(self.ok("GET", "/api/settings")["ai_view"], {"keys": {"openai": True, "anthropic": False, "relay": False}, "ready": True})
        backup = self.ok("GET", "/api/backup")
        backup["tables"]["store"].append({"name": "ai_keys", "value": '{"openai": "sk-from-somebody-elses-backup"}'})
        self.ok("POST", "/api/restore", backup)
        self.assertEqual(self.store.get("ai_keys"), {"openai": KEY})
        self.ok("PUT", "/api/ai/key", {"who": "openai", "key": ""})
        self.assertFalse(self.ok("GET", "/api/settings")["ai_view"]["ready"])
        self.key("openai")
        self.ok("POST", "/api/wipe", {"confirm": "delete everything"})
        self.assertIsNone(self.store.get("ai_keys"))

    def test_older_settings_with_ollama_carry_on(self):
        self.store.put("settings", {"ai": {"mode": "send", "on": True, "url": "http://127.0.0.1:11434", "model": "llama3.1:8b"}})
        self.assertEqual(self.server.app.settings["ai"]["writer"], "ollama")
        self.store.put("settings", {"ai": {"on": False, "url": "http://127.0.0.1:11434", "model": "llama3.1:8b"}})
        self.assertEqual(self.server.app.settings["ai"]["writer"], "")

    def test_what_is_sent_to_each_company(self):
        jid = self.store.add_jobs([gh(1, **JOB)], ME)[0]
        self.answers(reply(headline="", summary="", lines=[]))
        for who, url in (("openai", "https://api.openai.com/v1/responses"), ("anthropic", "https://api.anthropic.com/v1/messages")):
            self.key(who)
            self.do(self.ok("POST", "/api/ai/start", {"kind": "cv", "job_id": jid}))
            got, headers, body = self.asked[-1]
            self.assertEqual(got, url)
            self.assertIn(KEY, json.dumps(headers))
            self.assertNotIn(KEY, json.dumps(body))
            for private in (ME["email"], ME["phone"], "Amina"):
                self.assertNotIn(private, json.dumps(body))
        self.assertIs(self.asked[0][2]["store"], False)

    def test_trouble_is_told_in_plain_words(self):
        self.key()
        for code, words in ((401, "didn't accept the key"), (404, "doesn't know that model"), (429, "used up"), (500, "couldn't do it")):
            self.answers(urllib.error.HTTPError("u", code, "x", {}, io.BytesIO(b'{"error": {"message": "bad sk-abc123"}}')))
            task = self.ok("POST", "/api/ai/start", {"kind": "test"})
            status, out = self.call("POST", "/api/ai/run", {"id": task["id"]})
            self.assertEqual(status, 502)
            self.assertIn(words, out["error"])
            self.assertNotIn("abc123", out["error"])

    def test_nobody_to_ask(self):
        self.assertEqual(self.call("POST", "/api/ai/start", {"kind": "letter", "job_id": 1})[0], 400)


class Writing(WithServer):
    def setUp(self):
        super().setUp()
        self.jid = self.store.add_jobs([gh(1, **JOB)], ME)[0]

    LETTER = "Hi Northwind Telecom team,\n\nI'm applying for the Network Technician role. " + GOOD + "\n\nAvailable 20 hours a week.\n\nAmina Test"

    def test_letter_with_a_second_try(self):
        self.key()
        self.answers(reply(letter=self.LETTER.replace("Python", "Ansible")), reply(letter=self.LETTER))
        self.do(self.ok("POST", "/api/ai/start", {"kind": "letter", "job_id": self.jid}))
        self.assertIn("Ansible", self.asked[1][2]["messages"][0]["content"].split("A first try")[1])
        self.assertEqual(self.ok("GET", f"/api/jobs/{self.jid}")["letter"], self.LETTER)

    def test_a_letter_that_keeps_inventing_is_not_saved(self):
        self.key()
        self.answers(reply(letter=self.LETTER + " I led a team at Vodafone."))
        first = self.ok("POST", "/api/ai/run", {"id": self.ok("POST", "/api/ai/start", {"kind": "letter", "job_id": self.jid})["id"]})
        code, out = self.call("POST", "/api/ai/run", {"id": first["task"]["id"]})
        self.assertEqual(code, 422)
        self.assertIn("Vodafone", out["error"])
        self.assertEqual(self.ok("GET", f"/api/jobs/{self.jid}")["letter"], "")

    def test_the_browsers_own_ai_writes_a_cv(self):
        self.ai(builtin="chrome")
        task = self.ok("POST", "/api/ai/start", {"kind": "cv", "job_id": self.jid, "builtin": ["chrome"]})
        self.assertEqual(task["by"], "builtin")
        self.assertIn("LINES", task["prompt"])
        out = self.do(task, [reply(headline="Network engineer", summary="", lines=[])])
        self.assertEqual(out, {"changed": 1, "kept": 0})
        was = self.ok("GET", f"/api/jobs/{self.jid}/resume")
        self.assertEqual(was["doc"]["headline"], "Network and embedded engineer")  # it waits for a yes
        offer = next(x for x in was["offers"] if x["kind"] == "headline")
        self.assertEqual((offer["before"], offer["after"], offer["by"]), ("Network and embedded engineer", "Network engineer", "ai"))
        self.assertEqual(self.ok("POST", f"/api/jobs/{self.jid}/offers", {"accept": [offer["id"]]})["doc"]["headline"], "Network engineer")

    def test_the_persons_own_choices_stay(self):
        self.ai(builtin="chrome")
        self.ok("PUT", f"/api/jobs/{self.jid}/resume", {"hide": ["project:Door sensor"]})
        self.do(self.ok("POST", "/api/ai/start", {"kind": "cv", "job_id": self.jid, "builtin": ["chrome"]}), [reply(headline="Network engineer", summary="", lines=[])])
        made = self.ok("GET", f"/api/jobs/{self.jid}/resume")
        self.assertEqual(made["choices"], {"hide": ["project:Door sensor"]})
        made = self.ok("POST", f"/api/jobs/{self.jid}/offers", {"accept": [x["id"] for x in made["offers"] if x["by"] == "ai"]})
        self.assertEqual(made["choices"], {"hide": ["project:Door sensor"], "headline": "Network engineer"})


class Applying(WithServer):
    WHY = field("why", "Why do you want to join us?", "textarea")

    def setUp(self):
        super().setUp()
        self.jid = self.store.add_jobs([gh(1, **JOB)], ME)[0]
        self.ok("POST", f"/api/jobs/{self.jid}/draft", {})
        self.ok("POST", f"/api/jobs/{self.jid}/approve", {})
        self.ok("PUT", "/api/apply/settings", {"mode": "send", "on": True})

    def begin(self, *fields, **body):
        self.task = self.step("next", {})["task"]
        self.ids = {"job_id": self.task["job_id"], "run": self.task["run"]}
        return self.step("match", {**self.ids, "fields": list(fields), **body})

    def item(self):
        return self.ok("GET", "/api/apply")["items"][0]

    def test_with_a_key_the_answer_goes_straight_in(self):
        self.key()
        self.answers(reply(known=True, answer=GOOD))
        got = self.begin(self.WHY)
        self.assertEqual([t["kind"] for t in got["tasks"]], ["answer"])
        self.assertEqual(self.item()["state"], "filling")
        self.do(got["tasks"][0], ext=True)
        got = self.step("match", {**self.ids, "fields": [self.WHY], "drafted": True})
        self.assertEqual((got["values"], got["questions"]), ({"why": GOOD}, []))
        self.assertIn(GOOD, [a["answer"] for a in self.ok("GET", "/api/answers")["answers"]], "the person can read it back")
        self.step("submitting", self.ids)

    def test_show_me_first(self):
        self.key(review=True)
        self.answers(reply(known=True, answer=GOOD))
        self.do(self.begin(self.WHY)["tasks"][0], ext=True)
        got = self.step("match", {**self.ids, "fields": [self.WHY], "drafted": True})
        self.assertEqual(got["values"], {})
        self.assertEqual((self.item()["state"], self.item()["questions"][0]["draft"]), ("questions", GOOD))

    def test_an_invention_goes_to_the_person_with_the_doubt(self):
        self.key()
        self.answers(reply(known=True, answer=GOOD + " I worked at Vodafone."))
        self.do(self.begin(self.WHY)["tasks"][0], ext=True)
        self.step("match", {**self.ids, "fields": [self.WHY], "drafted": True})
        q = self.item()["questions"][0]
        self.assertEqual((self.item()["state"], q["doubts"]), ("questions", ["Vodafone"]))

    def test_the_browsers_own_ai_is_always_shown_first(self):
        self.ai(builtin="chrome")
        got = self.begin(self.WHY, builtin=["chrome"])
        self.do(got["tasks"][0], [reply(known=True, answer=GOOD)], ext=True)
        self.step("match", {**self.ids, "fields": [self.WHY], "drafted": True})
        self.assertEqual(self.item()["questions"][0]["draft"], GOOD)

    def test_small_work_goes_to_the_browser_and_writing_to_the_key(self):
        self.ai(builtin="chrome")
        self.key()
        got = self.begin(self.WHY, field("n", "Rufname"), builtin=["chrome"])
        self.assertEqual({t["kind"]: t["by"] for t in got["tasks"] if t["kind"] == "fields" or t["by"] != "builtin"}, {"fields": "builtin", "answer": "anthropic"})
        self.do(got["tasks"][0], [reply(fields=[{"n": 1, "asks": "first_name"}])], ext=True)
        self.assertEqual(self.server.app.ai_runs[self.ids["run"]]["aliases"], {"Rufname": "first_name"})

    def test_facts_that_matter_are_never_the_ais_word(self):
        self.key()
        got = self.begin(field("s", "What is your expected salary?"), field("v", "Do you need visa sponsorship?", "select", options=["Yes", "No"]),
                         field("c", "I agree to the terms", "checkbox"))
        self.assertNotIn("tasks", got)
        self.assertEqual(len(got["questions"]), 3)

    def test_without_an_ai_nothing_changes(self):
        got = self.begin(self.WHY)
        self.assertNotIn("tasks", got)
        self.assertEqual(self.item()["state"], "questions")
        self.assertNotIn("draft", self.item()["questions"][0])

    def test_a_captcha_on_a_filled_form_is_handed_over_and_noticed_when_sent(self):
        self.begin(field("n", "First name"))
        self.step("result", {**self.ids, "result": "needs_you", "reason": "captcha", "filled": True})
        self.assertTrue(self.item()["submitted_at"], "trying again needs the person's word that it wasn't sent")
        self.assertEqual(self.ok("GET", "/api/apply")["sent_today"], 0)
        self.assertEqual(self.call("POST", "/api/ext/apply/finished", {**self.ids, "run": "other"}, {"X-Dossier-Token": self.store.get("token")})[0], 409)
        self.step("finished", self.ids)
        self.assertEqual((self.item()["state"], self.ok("GET", "/api/apply")["sent_today"]), ("applied", 1))
        self.assertEqual(self.ok("GET", f"/api/jobs/{self.jid}")["status"], "applied")


class OtherSites(WithServer):
    URL = "https://careers.northwind.example.com/jobs/7?utm_source=x&id=2"

    def add(self, **k):
        jid = self.store.add_jobs([{**gh(1), **JOB, "source": "Remotive", "url": self.URL, **k}], ME)[0]
        self.ok("POST", f"/api/jobs/{jid}/draft", {})
        self.ok("POST", f"/api/jobs/{jid}/approve", {})
        return jid

    def test_addresses(self):
        self.assertEqual(apply.other_url({"url": self.URL}), self.URL)
        for u in ("http://a.com/x", "https://www.linkedin.com/jobs/1", "https://indeed.com/x", "https://de.indeed.com/x", "https://a.com:444/x", "https://x@a.com/",
                  "https://127.0.0.1/x", "https://localhost/x", "javascript:x", "https://[bad", ""):
            self.assertIsNone(apply.other_url({"url": u}), u)

    def test_the_extension_refuses_the_same_sites(self):
        script = (Path(__file__).resolve().parent.parent / "extension" / "background.js").read_text(encoding="utf-8")
        listed = script.split("const NEVER = [")[1].split("]")[0]
        self.assertEqual([x.strip().strip('"') for x in listed.split(",")], list(apply.NEVER))

    def test_only_when_turned_on_and_allowed(self):
        self.add()
        self.ok("PUT", "/api/apply/settings", {"mode": "send", "on": True})
        self.assertIsNone(self.step("next", {"others": True})["task"])
        self.ok("PUT", "/api/apply/settings", {"others": True})
        self.assertIsNone(self.step("next", {})["task"], "the browser hasn't allowed it")
        task = self.step("next", {"others": True})["task"]
        self.assertEqual((task["url"], task["other"]), (self.URL, True))

    def test_the_same_form_found_through_two_sites_is_sent_once(self):
        self.ok("PUT", "/api/apply/settings", {"mode": "send", "on": True, "others": True})
        at = "https://jobs.example.org/form/9"
        first = self.add()
        task = self.step("next", {"others": True})["task"]
        ids = {"job_id": first, "run": task["run"]}
        self.step("match", {**ids, "fields": [field("n", "First name")]})
        self.step("submitting", {**ids, "url": at + "?utm_source=remotive"})
        self.step("result", {**ids, "result": "applied"})
        self.add(title="Technician, networks", company="Northwind", url="https://other.example.com/9")
        task = self.step("next", {"others": True})["task"]
        ids = {"job_id": task["job_id"], "run": task["run"]}
        self.step("match", {**ids, "fields": [field("n", "First name")]})
        code, _ = self.call("POST", "/api/ext/apply/submitting", {**ids, "url": at + "?ref=abc"}, {"X-Dossier-Token": self.store.get("token")})
        self.assertEqual(code, 409)

    def test_ai_finds_the_button(self):
        self.key()
        self.answers(reply(n=2))
        self.ok("PUT", "/api/apply/settings", {"mode": "send", "on": True, "others": True})
        self.add()
        task = self.step("next", {"others": True})["task"]
        got = self.step("button", {"job_id": task["job_id"], "run": task["run"], "purpose": "open", "texts": ["Über uns", "Sign in", "Los geht's"]})
        self.assertEqual(self.do(got["tasks"][0], ext=True), {"text": "Los geht's"})


class Picking(WithServer):
    def test_the_persons_own_ai_writes_letter_and_resume_before_a_picked_job_goes(self):
        self.key()
        jid = self.store.add_jobs([gh(1, **JOB)], ME)[0]
        self.answers(reply(letter=Writing.LETTER), reply(headline="Network engineer", summary="", lines=[]))
        self.ok("PUT", "/api/apply/settings", {"mode": "send", "on": True, "pick": True, "min_score": 0})
        got = self.step("next", {})
        self.assertEqual((got["task"], [t["kind"] for t in got["tasks"]]), (None, ["letter", "cv"]))
        for t in got["tasks"]:
            self.do(t, ext=True)
        self.assertEqual(self.step("next", {})["task"]["job_id"], jid)
        self.assertEqual(self.ok("GET", f"/api/jobs/{jid}")["letter"], Writing.LETTER)
        self.assertEqual(self.ok("GET", f"/api/jobs/{jid}/resume")["doc"]["headline"], "Network engineer")

    def test_a_failed_ai_never_holds_a_picked_job_up(self):
        self.key()
        self.store.add_jobs([gh(1, **JOB)], ME)
        self.ok("PUT", "/api/apply/settings", {"mode": "send", "on": True, "pick": True, "min_score": 0})
        self.assertEqual(len(self.step("next", {})["tasks"]), 2)
        self.assertIsNotNone(self.step("next", {})["task"])


class Optional(WithServer):
    """Every AI is a choice, and none is on by itself."""
    def setUp(self):
        super().setUp()
        self.jid = self.store.add_jobs([gh(1, **JOB)], ME)[0]

    def begin(self, browser=()):
        return self.call("POST", "/api/ai/start", {"kind": "test", "builtin": list(browser)})

    def test_nothing_is_on_until_it_is_chosen(self):
        got = self.ok("GET", "/api/settings")["ai"]
        self.assertEqual((got["builtin"], got["writer"], got["relay"]), ("", "", ""))
        self.assertEqual(self.begin(["chrome", "model"])[0], 400, "an AI that happens to be there isn't used")
        state = self.ok("GET", "/api/state")
        self.assertEqual((state["ai"], state["writes"]), (False, ""))

    def test_only_the_browser_ai_that_was_chosen_is_used(self):
        self.ai(builtin="model")
        self.assertEqual(self.begin(["chrome"])[0], 400)
        task = self.begin(["chrome", "model"])[1]
        self.assertEqual((task["by"], task["with"]), ("builtin", "model"))
        self.ai(builtin="something else")
        self.assertEqual(self.ok("GET", "/api/settings")["ai"]["builtin"], "")

    def test_the_downloaded_model_sorts_fields_only_when_somebody_looks(self):
        self.ai(builtin="model")
        self.assertEqual(ai.engine(self.server.app, "fields", ["model"]), "builtin")
        self.assertEqual(ai.engine(self.server.app, "fields", ["model"], unread=True), "")
        self.assertEqual(ai.engine(self.server.app, "answer", ["model"], unread=True), "builtin", "its answers are always shown first")

    def test_what_an_ai_says_about_a_field_is_marked_as_a_guess(self):
        got = apply.assist_form([field("r", "Rufnummer"), field("e", "Email")], ME, [], "", JOB, None, {"Rufnummer": "phone"})
        self.assertEqual((got["guesses"], got["values"]), ({"r": ME["phone"]}, {"e": ME["email"]}))

    def test_the_old_switch_still_means_chrome(self):
        self.assertEqual([ai.clean({"builtin": old})["builtin"] for old in (True, False, None)], ["chrome", "", ""])

    def test_the_relay_gets_the_task_and_its_code(self):
        with mock.patch.object(ai, "_post", lambda *a: self.asked.append(a) or {"reply": reply(word="ready")}):
            self.ok("PUT", "/api/ai/key", {"who": "relay", "key": KEY})
            self.ai(writer="relay")
            self.assertEqual(self.begin()[0], 400, "a code without an address isn't enough")
            self.ai(relay="dossier-relay.someone.workers.dev/write?x=1")
            self.assertEqual(self.do(self.ok("POST", "/api/ai/start", {"kind": "test"})), {"ok": True})
        url, headers, body, local = self.asked[0]
        self.assertEqual((url, headers["Authorization"], local), ("https://dossier-relay.someone.workers.dev/write", "Bearer " + KEY, False))
        self.assertEqual(set(body), {"system", "prompt", "schema"})
        self.assertNotIn(KEY, json.dumps([self.ok("GET", p) for p in ("/api/settings", "/api/backup", "/api/state")]))

    def test_what_a_relay_writes_is_always_shown_first(self):
        self.assertFalse(ai.unseen(self.server.app, "relay"))
        self.assertFalse(ai.unseen(self.server.app, "builtin"))
        self.assertTrue(ai.unseen(self.server.app, "openai"))

    def test_a_relay_address_has_to_be_https(self):
        for typed, want in (("", ""), ("http://relay.example", ""), ("ftp://relay.example", ""), ("https://me@relay.example", ""), ("https://relay.example:8443/a", "https://relay.example:8443"),
                            ("http://127.0.0.1:8787", "http://127.0.0.1:8787"), ("https://", "")):
            self.assertEqual(ai.relay_address(typed), want, typed)
        now = self.ok("GET", "/api/settings")
        self.assertEqual(self.call("PUT", "/api/settings", {**now, "ai": {**now["ai"], "relay": "http://relay.example"}})[0], 400)

    def test_a_relays_problems_are_said_plainly(self):
        self.ok("PUT", "/api/ai/key", {"who": "relay", "key": KEY})
        self.ai(writer="relay", relay="https://relay.example")
        for code, body, says in ((401, b"{}", "access code"), (404, b"<html>", "no Dossier relay"), (429, b'{"error": "Today\'s free allowance is used up"}', "free allowance")):
            self.answers(urllib.error.HTTPError("https://relay.example/write", code, "", {}, io.BytesIO(body)))
            status, out = self.call("POST", "/api/ai/run", {"id": self.begin()[1]["id"]})
            self.assertEqual(status, 502)
            self.assertIn(says, out["error"])


if __name__ == "__main__":
    unittest.main()
