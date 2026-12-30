"""Auto-apply: the server side of docs/auto-apply.md. Nothing here touches a real employer."""
import base64
import http.client
import json
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import apply, applyqueue, companies  # noqa: E402
from app.db import Store  # noqa: E402
from app.server import clean_profile, make_server  # noqa: E402

PROFILE = clean_profile({
    "full_name": "Test Person", "first_name": "Test", "last_name": "Person", "email": "t@example.com", "phone": "+213 1", "city": "Algiers",
    "country": "Algeria", "github": "https://github.com/t", "linkedin": "https://linkedin.com/in/t", "intro": "I study telecoms",
    "skills": ["Python"], "education": [{"title": "Telecoms", "place": "Test School", "dates": "", "notes": ""}], "preferences": {"titles": ["Network Engineer"]}})
UUID = "0b8e1f4a-1111-2222-3333-444455556666"
PDF = base64.b64encode(b"%PDF-1.4 test").decode()
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def gh(n, **k):
    return {"title": f"Network Engineer {n}", "company": f"Acme {n}", "url": f"https://job-boards.greenhouse.io/acme/jobs/{n}",
            "location": "Worldwide", "description": "Python work", "job_type": "", "source": "Greenhouse", **k}


def field(i, label, type="text", required=True, options=None, **k):
    f = {"id": i, "label": label, "type": type, "required": required, **k}
    if options is not None:
        f["options"] = options
    return f


def plan(*fields, answers=(), letter="Hello", job=None, has_resume=True, profile=PROFILE):
    rows = [{"question": q, "answer": a} for q, a in answers]
    resume = {"name": "cv.pdf", "type": "application/pdf"} if has_resume else None
    return apply.plan_form(list(fields), profile, rows, letter, job or {"title": "Engineer", "company": "Acme"}, resume)


def utc(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def ago(**k):
    return utc(datetime.now(timezone.utc) - timedelta(**k))


class Urls(unittest.TestCase):
    def test_supported(self):
        url = lambda u, **k: apply.apply_url({"url": u, **k}, ["https://boards.greenhouse.io/acme-labs"])
        self.assertEqual(url("https://job-boards.greenhouse.io/acme/jobs/12?gh_src=x#a"), "https://job-boards.greenhouse.io/acme/jobs/12")
        self.assertEqual(url("https://boards.eu.greenhouse.io/acme/jobs/12/"), "https://boards.eu.greenhouse.io/acme/jobs/12")
        self.assertEqual(url(f"https://jobs.lever.co/acme/{UUID}?utm_source=z"), f"https://jobs.lever.co/acme/{UUID}/apply")
        self.assertEqual(url(f"https://jobs.lever.co/acme/{UUID}/apply"), f"https://jobs.lever.co/acme/{UUID}/apply")
        self.assertEqual(url(f"https://jobs.ashbyhq.com/Acme%20Co/{UUID}"), f"https://jobs.ashbyhq.com/Acme%20Co/{UUID}/application")
        for u in ("https://acme.io/careers?gh_jid=77", "https://acme.io/careers/77"):
            self.assertEqual(url(u, source="Greenhouse", company="Acme Labs"), "https://job-boards.greenhouse.io/embed/job_app?for=acme-labs&token=77")

    def test_everything_else_is_none(self):
        for u in ("http://job-boards.greenhouse.io/acme/jobs/1", "https://job-boards.greenhouse.io.evil.com/acme/jobs/1",
                  "https://evil.com/job-boards.greenhouse.io/acme/jobs/1", "https://job-boards.greenhouse.io@evil.com/acme/jobs/1",
                  "https://x@jobs.lever.co/acme/" + UUID, "https://jobs.lever.co:444/acme/" + UUID, "https://jobs.lever.co/acme",
                  "https://jobs.lever.co/../" + UUID, "https://jobs.ashbyhq.com/acme/nope", "javascript:alert(1)", "https://[bad", ""):
            self.assertIsNone(apply.apply_url({"url": u, "source": "Lever", "company": "Acme"}, []), u)
        job = {"url": "https://acme.io/j?gh_jid=7", "source": "Greenhouse", "company": "Other"}
        self.assertIsNone(apply.apply_url(job, ["https://boards.greenhouse.io/acme"]))


class MoreForms(unittest.TestCase):
    def test_workable_and_embedded(self):
        url = lambda u, **k: apply.apply_url({"url": u, **k}, [])
        for u in ("https://apply.workable.com/j/F8456F3885", "https://apply.workable.com/j/f8456f3885/apply/"):
            self.assertEqual(url(u), "https://apply.workable.com/j/F8456F3885/apply/")
        self.assertEqual(url("https://apply.workable.com/acme/j/F8456F3885/?utm=1"), "https://apply.workable.com/acme/j/F8456F3885/apply/")
        self.assertEqual({apply.posting_id(url(f"https://apply.workable.com/{x}j/F8456F3885")) for x in ("", "acme/")}, {"workable:F8456F3885"})
        embed = "https://job-boards.greenhouse.io/embed/job_app?for=acme&token=12"
        self.assertEqual(url(embed + "&x=1"), embed)
        for u in ("https://apply.workable.com/acme/", "https://job-boards.greenhouse.io/embed/job_app?for=a/b&token=1", "https://job-boards.greenhouse.io/embed/job_app?token=1"):
            self.assertIsNone(url(u), u)

    def test_the_form_that_was_found_for_a_job_board(self):
        job = {"url": "https://weworkremotely.com/remote-jobs/x", "form": f"https://jobs.lever.co/acme/{UUID}"}
        self.assertEqual(apply.apply_url(job, []), f"https://jobs.lever.co/acme/{UUID}/apply")
        self.assertIsNone(apply.apply_url({**job, "form": "https://evil.example/form"}, []))

    def test_more_names_for_the_same_field(self):
        for label, want in (("Forename", "Test"), ("First/Given name", "Test"), ("Last/family name", "Person"), ("Applicant name", "Test Person"), ("Cell", "+213 1"),
                            ("Contact number", "+213 1"), ("Primary phone", "+213 1"), ("City/Town", "Algiers"), ("Country/Region", "Algeria"), ("Confirm your email", "t@example.com")):
            self.assertEqual(plan(field("a", label))["values"], {"a": want}, label)

    def test_autofill_hints_only_where_nobody_else_can_be_meant(self):
        self.assertEqual(plan(field("a", "Votre petit nom", hint="given-name"))["values"], {"a": "Test"})
        for label in ("Referee's first name", "Emergency contact", "Alternate phone", "Have you got a name for us?", "Company name", "Username"):
            self.assertEqual(plan(field("a", label, hint="name"), field("b", label, "tel", hint="tel"))["values"], {}, label)

    def test_check_mode_guesses_but_never_what_matters(self):
        got = apply.assist_form([field("a", "Your LinkedIn or similar"), field("b", "Do you need visa sponsorship?"), field("c", "I agree to the terms", "checkbox"),
                                 field("d", "Expected salary"), field("e", "Manager's LinkedIn"), field("f", "Passport number"), field("g", "First name")],
                                PROFILE, [{"question": "Need visa sponsorship", "answer": "No"}, {"question": "Your expected salary", "answer": "100"}], "Hi", {"title": "x"}, None)
        self.assertEqual((got["values"], got["guesses"]), ({"g": "Test"}, {"a": "https://linkedin.com/in/t"}))


class Questions(unittest.TestCase):
    def test_same(self):
        for a, b in (("Will you require visa sponsorship?", "Will you now require visa sponsorship?"),
                     ("Are you authorized to work in the United States?", "Are you authorized to work in the US?"),
                     ("What is your notice period?", "Notice period"), ("Don't you smoke?", "Do not you smoke")):
            self.assertTrue(apply.same_question(a, b), (a, b))

    def test_different(self):
        for a, b in (("Do you require sponsorship?", "Do you not require sponsorship?"),
                     ("Do you require sponsorship?", "You don't require sponsorship?"),
                     ("Are you authorized to work in the US?", "Are you authorized to work in the UK?"),
                     ("Are you authorized to work in Canada?", "Are you authorized to work in Germany?"),
                     ("Are you legally authorized to work in the US?", "Do you need a visa to work in the US?"),
                     ("Do you require sponsorship now?", "Will you require sponsorship in the future?"),
                     ("Years of experience with C", "Years of experience with C++"),
                     ("Expected salary in $", "Expected salary in €"), ("Do you prefer Java over Python?", "Do you prefer Python over Java?"),
                     ("Can you work with us?", "Can you work with the US?")):
            self.assertFalse(apply.same_question(a, b), (a, b))


class Plan(unittest.TestCase):
    def test_profile_fields_and_files(self):
        got = plan(field("a", "First Name *"), field("b", "Email", "email"), field("c", "LinkedIn Profile", "url"),
                   field("d", "Resume/CV", "file"), field("e", "Cover Letter", "file", False), field("f", "Cover letter", "textarea"),
                   field("g", "Country", "select", options=["Albania", "Algeria (+213)"]), field("h", "Portfolio", "file", False))
        self.assertEqual(got["values"], {"a": "Test", "b": "t@example.com", "c": "https://linkedin.com/in/t", "f": "Hello", "g": "Algeria (+213)"})
        self.assertEqual(got["files"], {"d": "resume", "e": "letter"})
        self.assertEqual((got["questions"], got["stop"]), ([], None))

    def test_profile_is_not_used_for_look_alikes(self):
        got = plan(field("a", "Did you find this job on LinkedIn?", "radio", options=["Yes", "No"]),
                   field("b", "First name of the person who referred you"),
                   field("c", "Which country are you authorized to work in?"))
        self.assertEqual(got["values"], {})
        self.assertEqual(len(got["questions"]), 3)

    def test_optional_unknown_is_left_alone(self):
        got = plan(field("a", "Favourite colour", required=False), field("b", "I agree to the privacy policy", "checkbox", False),
                   field("c", "Password", "password", False), field("d", "", required=False))
        self.assertEqual((got["values"], got["questions"], got["stop"]), ({}, [], None))

    def test_secrets_are_never_filled_or_asked(self):
        for label in ("Password", "Passport number", "Social Security Number", "Credit card number", "National ID"):
            got = plan(field("a", label), answers=[(label, "123")])
            self.assertEqual((got["values"], got["questions"], got["stop"][0]), ({}, [], "error"), label)

    def test_unlabelled_or_unknown_required_things_stop(self):
        self.assertEqual(plan(field("a", ""))["stop"][0], "error")
        self.assertEqual(plan(field("a", "Upload your transcript", "file"))["stop"][0], "error")
        self.assertEqual(plan(field("a", "Resume", "file"), has_resume=False)["stop"][0], "no_resume")
        self.assertEqual(plan(field("a", "Cover letter", "file"), letter="")["stop"][0], "error")
        self.assertEqual(plan(field("a", "Cover letter", "file", accept=".pdf"))["stop"][0], "error")
        self.assertEqual(plan(field("a", "Resume", "file", accept=".docx"))["stop"][0], "error")

    def test_consent(self):
        text = "I agree to Acme processing my data as set out in the privacy notice."
        box = field("a", text, "checkbox")
        q = plan(box)["questions"][0]
        self.assertEqual((q["question"], q["options"], q["consent"]), (text, ["Yes", "No"], True))
        self.assertEqual(plan(box, answers=[(text, "Yes")])["values"], {"a": "Yes"})
        self.assertEqual(plan(box, answers=[(text, "No")])["stop"][0], "error")
        other = text.replace("Acme", "Zeta")
        self.assertEqual(plan(field("a", other, "checkbox"), answers=[(text, "Yes")])["values"], {})
        pick = field("s", "Privacy Policy", "select", options=["I acknowledge"])
        self.assertTrue(plan(pick)["questions"][0]["consent"])
        self.assertEqual(plan(pick, answers=[("Privacy Policy", "Yes")])["values"], {"s": "I acknowledge"})

    def test_a_group_of_consent_ticks(self):
        f = field("a", "I confirm the following", "checkboxes", options=["I agree to the terms", "I accept the privacy notice"])
        q = plan(f)["questions"][0]
        self.assertEqual((q["multiple"], q["consent"], len(q["options"])), (True, True, 2))
        both = "I agree to the terms\nI accept the privacy notice"
        self.assertEqual(plan(f, answers=[("I confirm the following", both)])["values"], {"a": both.split("\n")})

    def test_long_labels_are_cut_but_stay_distinct(self):
        a, b = "I agree " + "x" * 5000 + " one", "I agree " + "x" * 5000 + " two"
        q = plan(field("a", a, "checkbox"))["questions"][0]["question"]
        self.assertLess(len(q), 2100)
        self.assertEqual(plan(field("a", b, "checkbox"), answers=[(q, "Yes")])["values"], {})
        self.assertEqual(plan(field("a", a, "checkbox"), answers=[(q, "Yes")])["values"], {"a": "Yes"})

    def test_saved_answer_that_fits_no_option(self):
        f = field("a", "Notice period", "select", options=["Immediately", "One month"])
        got = plan(f, answers=[("Notice period", "Two weeks")])
        self.assertEqual((got["values"], got["questions"][0]["options"]), ({}, ["Immediately", "One month"]))
        self.assertEqual(plan({**f, "required": False}, answers=[("Notice period", "Two weeks")])["questions"], [])

    def test_awkward_options(self):
        yn = lambda options, answer: plan(field("a", "Sponsor?", "radio", options=options), answers=[("Sponsor?", answer)])["values"].get("a")
        self.assertEqual(yn(["Yes, I will", "No, I will not"], "No"), "No, I will not")
        self.assertIsNone(yn(["Not sure", "None of these"], "No"))
        self.assertIsNone(yn(["No, never", "No, not now"], "No"))
        self.assertIsNone(yn(["Not white", "Other"], "white"))
        self.assertIsNone(yn(["1-3", "4+"], "1"))
        self.assertIsNone(plan(field("a", "Country", "select", options=["Not Algeria", "Other"]))["values"].get("a"))

    def test_demographics_need_an_exact_choice(self):
        f = field("a", "Gender", "select", options=["Woman", "Trans man", "Decline"])
        self.assertEqual(plan(f, answers=[("Gender", "man")])["values"], {})
        self.assertEqual(plan(f, answers=[("Gender", "Decline")])["values"], {"a": "Decline"})
        self.assertEqual(plan({**f, "required": False})["questions"], [])

    def test_several_choices(self):
        f = field("a", "Which tools?", "checkboxes", options=["Python", "Go", "Rust, Zig"], multiple=True)
        self.assertEqual(plan(f, answers=[("Which tools?", "Python\nGo")])["values"], {"a": ["Python", "Go"]})
        self.assertEqual(plan(f, answers=[("Which tools?", "python\n go \n")])["values"], {"a": ["Python", "Go"]})
        self.assertEqual(plan(f, answers=[("Which tools?", "Rust, Zig")])["values"], {"a": ["Rust, Zig"]})
        for wrong in ("Python\nCobol", "Python, Go"):
            got = plan(f, answers=[("Which tools?", wrong)])
            self.assertEqual((got["values"], got["questions"][0]["multiple"]), ({}, True), wrong)

    def test_numbers_and_dates(self):
        f = field("a", "Years of experience", "number")
        self.assertEqual(plan(f, answers=[("Years of experience", "3")])["values"], {"a": "3"})
        self.assertEqual(plan(f, answers=[("Years of experience", "1,500")])["values"], {"a": "1500"})
        self.assertEqual(len(plan(f, answers=[("Years of experience", "about three")])["questions"]), 1)
        d = field("a", "Start date", "date")
        self.assertEqual(plan(d, answers=[("Start date", "next week")])["values"], {})

    def test_answers_tied_to_a_job_are_not_reused_elsewhere(self):
        f = field("a", "Are you authorized to work in the country where this role is based?", "radio", options=["Yes", "No"])
        us = {"title": "Engineer", "company": "Acme"}
        q = plan(f, job=us)["questions"][0]["question"]
        self.assertIn("Acme", q)
        self.assertEqual(plan(f, job=us, answers=[(q, "Yes")])["values"], {"a": "Yes"})
        self.assertEqual(plan(f, job={"title": "Engineer", "company": "Zeta"}, answers=[(q, "Yes")])["values"], {})

    def test_authorisation_without_a_named_country_is_asked_per_job(self):
        jobs = [{"title": "Engineer", "company": "Acme", "location": x} for x in ("London", "New York")]
        for label in ("Will you require visa sponsorship?", "Are you legally authorized to work?",
                      "Are you able to work on-site three days a week?"):
            f = field("a", label, "radio", options=["Yes", "No"])
            self.assertEqual(plan(f, job=jobs[0], answers=[(label, "Yes")])["values"], {}, label)
            q = plan(f, job=jobs[0])["questions"][0]["question"]
            self.assertEqual(plan(f, job=jobs[0], answers=[(q, "Yes")])["values"], {"a": "Yes"}, label)
            self.assertEqual(plan(f, job=jobs[1], answers=[(q, "Yes")])["values"], {}, label)
        for label in ("Are you authorized to work in the United States?", "Do you need a visa to work in Germany?"):
            self.assertEqual(plan(field("a", label), answers=[(label, "No")])["values"], {"a": "No"}, label)

    def test_current_and_future_are_different_questions(self):
        self.assertFalse(apply.same_question("Do you currently require sponsorship to work in the US?",
                                             "Will you require sponsorship to work in the US?"))

    def test_more_answers_that_belong_to_one_job(self):
        for label in ("Have you been employed by us before?", "Do you know anyone who works at the company?",
                      "How many years of relevant experience do you have?", "If yes, please provide details",
                      "Please specify", "Are you authorized to work in the job location?",
                      "Do you live near one of the listed locations?", "Have you previously applied for a role here?",
                      "Do you have any relatives employed here?", "Can you overlap with our working hours?",
                      "Are you located within the required time zones?", "Avez-vous déjà postulé chez notre entreprise ?"):
            self.assertEqual(plan(field("a", label), answers=[(label, "No")])["values"], {}, label)

    def test_salary_is_reused_only_with_a_currency(self):
        label = "What are your salary expectations?"
        self.assertEqual(plan(field("a", label), answers=[(label, "3000")])["values"], {})
        self.assertEqual(plan(field("a", label), answers=[(label, "3000 USD a month")])["values"], {"a": "3000 USD a month"})
        usd = "Desired salary (USD)"
        self.assertEqual(plan(field("a", usd, "number"), answers=[(usd, "40000")])["values"], {"a": "40000"})
        q = plan(field("a", label))["questions"][0]["question"]
        self.assertEqual(plan(field("a", label), answers=[(q, "3000")])["values"], {"a": "3000"})

    def test_a_yes_or_no_never_picks_an_option_that_claims_more(self):
        label = "Will you require sponsorship to work in the US?"
        for answer, options in (("No", ["No, I am a US citizen", "Yes, I will require sponsorship"]),
                                ("No", ["No, I am already authorized to work", "Yes"]),
                                ("Yes", ["Yes, without sponsorship", "No"]),
                                ("Yes", ["Yes, I am a permanent resident", "No"])):
            got = plan(field("a", label, "radio", options=options), answers=[(label, answer)])
            self.assertEqual(got["values"], {}, options)

    def test_a_saved_choice_is_used_when_the_profile_value_is_not_offered(self):
        f = field("a", "Country", "select", options=["Africa", "Europe"])
        self.assertEqual(plan(f, answers=[("Country", "Africa")])["values"], {"a": "Africa"})

    def test_french_forms(self):
        got = plan(field("a", "Prénom"), field("b", "Nom de famille"), field("c", "Adresse e-mail"), field("d", "Numéro de téléphone"),
                   field("e", "Ville"), field("f", "Pays", "select", options=["Algeria", "France"]),
                   field("g", "Lettre de motivation", "file"), field("h", "What is your current location?"))
        self.assertEqual(got["values"], {"a": "Test", "b": "Person", "c": "t@example.com", "d": "+213 1", "e": "Algiers", "f": "Algeria",
                                         "h": "Algiers, Algeria"})
        self.assertEqual((got["files"], got["stop"]), ({"g": "letter"}, None))
        q = plan(field("a", "J'accepte la politique de confidentialité", "select", options=["J'accepte"]))["questions"][0]
        self.assertTrue(q["consent"])
        for label in ("Mot de passe", "Numéro de sécurité sociale", "Numéro de passeport"):
            self.assertEqual(plan(field("a", label), answers=[(label, "1")])["stop"][0], "error", label)

    def test_questions_that_only_mention_a_secret_or_a_law_are_ordinary(self):
        got = plan(field("a", "Do you have a valid passport?", "radio", options=["Yes", "No"]),
                   field("b", "Do you have experience with GDPR?", "radio", options=["Yes", "No"]))
        self.assertEqual((got["stop"], [q["consent"] for q in got["questions"]]), (None, [False, False]))
        self.assertEqual(plan(field("a", "Passport number"))["stop"][0], "error")


    def test_a_very_long_list(self):
        options = [f"University {i}" for i in range(3300)] + ["Other - School Not Listed"]
        got = plan(field("a", "University", "select", options=options), answers=[("University", "Other - School Not Listed")])
        self.assertEqual(got["values"], {"a": "Other - School Not Listed"})
        self.assertEqual(plan(field("a", "University", "select", options=options))["questions"][0]["options"], options)

    def test_salary_period_has_to_match(self):
        bank = [("Expected salary", "1500 EUR per month")]
        self.assertEqual(plan(field("a", "Expected salary"), answers=bank)["values"], {"a": "1500 EUR per month"})
        for label in ("Expected annual salary", "Expected yearly salary", "Expected hourly salary"):
            self.assertEqual(plan(field("a", label), answers=bank)["values"], {}, label)
        yearly = "Expected annual salary (EUR)"
        self.assertEqual(plan(field("a", yearly), answers=bank + [(yearly, "40000")])["values"], {"a": "40000"})  # its own answer
        self.assertTrue(apply._same_period("Expected monthly salary", "1500 EUR per month"))
        self.assertFalse(apply._same_period("Expected annual salary", "1500 EUR per month"))


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.start()
        self.ok("PUT", "/api/profile", PROFILE)
        self.ok("PUT", "/api/apply/resume", {"name": "cv.pdf", "data": PDF})
        self.settings(on=True)

    def start(self):
        self.store = Store(self.dir.name)
        self.server = make_server(self.store, 0)
        self.port = self.server.server_address[1]
        self.server.app.port = self.port
        self.server.app.hosts = {f"127.0.0.1:{self.port}"}
        self.server.app.resume_file = None  # most tests use the uploaded PDF. TailoredResume uses the real one
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.store.con.close()

    def tearDown(self):
        self.stop()
        self.dir.cleanup()

    def call(self, method, path, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port)
        c.request(method, path, json.dumps(body) if body is not None else None, {"X-Dossier": "1", **(headers or {})})
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, json.loads(data)

    def ok(self, *a, **k):
        code, data = self.call(*a, **k)
        self.assertEqual(code, 200, data)
        return data

    def ext(self, route, body=None):
        return self.call("POST", f"/api/ext/apply/{route}", body or {}, {"X-Dossier-Token": self.store.get("token")})

    def settings(self, **k):
        return self.ok("PUT", "/api/apply/settings", {"on": False, "pick": False, "min_score": 70, "daily": 10, "mode": "send", **k})

    def ready(self, n=1, **k):
        jid = self.store.add_jobs([gh(n, **k)], PROFILE)[0]
        self.store.run("UPDATE jobs SET letter='Dear team' WHERE id=?", (jid,))
        self.store.set_status(jid, "ready", "Approved by you")
        return jid

    def next(self):
        code, data = self.ext("next")
        self.assertEqual(code, 200, data)
        return data["task"] or data["why"]

    def match(self, task, *fields):
        return self.ext("match", {"job_id": task["job_id"], "run": task["run"], "fields": list(fields)})

    def allow(self, task):
        return self.ext("submitting", {"job_id": task["job_id"], "run": task["run"]})

    def result(self, task, result="applied", reason="", detail=""):
        return self.ext("result", {"job_id": task["job_id"], "run": task["run"], "result": result, "reason": reason, "detail": detail})

    def file(self, task, kind="resume"):
        return self.ext("file", {"job_id": task["job_id"], "run": task["run"], "kind": kind})

    def filled(self):
        task = self.next()
        self.assertEqual(self.match(task, field("a", "First name"))[0], 200)
        return task

    def send(self, result="applied", reason=""):
        task = self.filled()
        self.assertEqual(self.allow(task)[0], 200)
        self.assertEqual(self.result(task, result, reason)[0], 200)
        return task

    def row(self, jid):
        found = [x for x in self.ok("GET", "/api/apply")["items"] if x["job_id"] == jid]
        return found[0] if found else None

    def age(self, jid, column="updated_at", **k):
        self.store.run(f"UPDATE applications SET {column}=? WHERE job_id=?", (ago(**k), jid))


class Flow(Base):
    def test_one_application_from_start_to_finish(self):
        jid = self.ready()
        task = self.next()
        self.assertEqual((task["job_id"], task["url"], task["company"]), (jid, gh(1)["url"], "Acme 1"))
        self.assertEqual(self.next(), "busy")
        code, got = self.match(task, field("a", "First name"), field("r", "Resume", "file"), field("l", "Cover letter", "file"))
        self.assertEqual((code, got), (200, {"values": {"a": "Test"}, "files": {"r": "resume", "l": "letter"}, "questions": []}))
        self.assertEqual(self.file(task)[1], {"name": "cv.pdf", "type": "application/pdf", "data": PDF})
        self.assertEqual(base64.b64decode(self.file(task, "letter")[1]["data"]), b"Dear team")
        self.assertEqual(self.file(task, "other")[0], 404)
        state = self.ok("GET", "/api/state")["apply"]
        self.assertEqual(state, {"on": True, "waiting": 0, "extension_ok": True, "own": None, "active": {"job_id": jid, "title": "Network Engineer 1", "company": "Acme 1"}})
        self.assertEqual(self.allow(task)[0], 200)
        self.assertEqual(self.allow(task)[0], 409)  # once per run
        self.assertEqual(self.result(task)[0], 200)
        self.assertEqual(self.result(task)[0], 409)
        self.assertEqual(self.store.job(jid)["status"], "applied")
        page = self.ok("GET", "/api/apply")
        self.assertEqual((page["sent_today"], page["items"][0]["state"], page["resume"]), (1, "applied", {"kind": "uploaded", "name": "cv.pdf"}))
        self.assertEqual(self.next(), "empty")

    def here(self, n=1, begin=False, **k):
        job = gh(n)
        return self.ext("here", {**{x: job[x] for x in ("title", "company", "url", "description")}, "at": job["url"], "begin": begin, **k})

    def test_a_job_on_the_page_is_only_looked_at_until_the_person_starts(self):
        self.settings(on=False, mode="check")
        code, got = self.here()
        self.assertEqual((code, got["show"], got["ready"], got["auto"], got["send"]), (200, True, True, False, False))
        self.assertEqual(self.store.rows("SELECT * FROM jobs"), [])
        code, got = self.here(begin=True, asked=True)  # auto-apply is off, and the person asked for this one
        task = got["task"]
        self.assertEqual((code, task["check"], task["other"], task["url"]), (200, True, False, gh(1)["url"]))
        self.assertEqual(self.store.job(task["job_id"])["status"], "ready")
        self.assertEqual(self.ext("assist", {"job_id": task["job_id"], "run": task["run"], "fields": [field("a", "First name")]})[1]["values"], {"a": "Test"})
        self.assertEqual(self.here(2, begin=True)[0], 409)  # one form at a time

    def test_a_job_on_the_page_that_was_sent_or_opened_before(self):
        self.settings(on=True, mode="send")
        task = self.here(begin=True)[1]["task"]
        self.assertFalse(task["check"])
        self.match(task, field("a", "First name"))
        self.assertEqual(self.allow(task)[0], 200)
        self.result(task)
        got = self.here()[1]
        self.assertEqual((got["show"], got["sent"]), (False, True))
        self.assertEqual(self.here(begin=True, sure=True)[0], 409)
        self.settings(on=False, mode="check")
        task = self.here(2, begin=True)[1]["task"]
        self.result(task, "needs_you", "check")
        self.assertEqual((self.here(2)[1]["show"], self.here(2)[1]["maybe"]), (True, True))
        self.assertEqual(self.here(2, begin=True)[0], 409)
        self.assertIn("task", self.here(2, begin=True, sure=True)[1])

    def test_starting_by_itself_is_kept_to_the_known_sites_and_good_matches(self):
        self.settings(spot="auto", min_score=0)
        self.assertTrue(self.here()[1]["auto"])
        own = "https://careers.example.org/jobs/5"
        got = self.here(url=own, at=own)[1]
        self.assertEqual((got["show"], got["auto"]), (True, False))
        self.settings(spot="auto", min_score=100)
        self.assertFalse(self.here()[1]["auto"])
        self.settings(spot="off")
        self.assertEqual(self.here()[1], {"show": False, "spot": "off"})
        self.assertTrue(self.here(asked=True)[1]["show"])
        for bad in ("https://www.linkedin.com/jobs/view/1", "http://example.org/jobs/1", ""):
            self.assertEqual(self.here(at=bad)[0], 400)

    def test_a_job_on_the_page_waits_for_a_profile(self):
        self.store.put("profile", clean_profile({**PROFILE, "phone": ""}))
        self.assertFalse(self.here()[1]["ready"])
        self.assertEqual(self.here(begin=True)[0], 400)
        self.assertEqual(self.store.rows("SELECT * FROM jobs"), [])

    def test_wrong_run_and_wrong_token(self):
        self.ready()
        bad = {**self.filled(), "run": "nope"}
        for call in (self.match(bad), self.allow(bad), self.result(bad), self.file(bad)):
            self.assertEqual(call[0], 409)
        self.assertEqual(self.call("POST", "/api/ext/apply/next", {}, {"X-Dossier-Token": "no"})[0], 401)

    def test_submitting_needs_a_matched_form(self):
        self.ready()
        task = self.next()
        self.assertEqual(self.allow(task)[0], 409)

    def test_only_one_thread_can_claim_and_submit(self):
        self.ready(1)
        self.ready(2)

        def race(fn):
            out, gate = [], threading.Barrier(8)

            def one():
                gate.wait()
                out.append(fn())
            threads = [threading.Thread(target=one) for _ in range(8)]
            [t.start() for t in threads]
            [t.join() for t in threads]
            return out
        claims = race(lambda: self.ext("next")[1])
        tasks = [c["task"] for c in claims if c["task"]]
        self.assertEqual(len(tasks), 1)
        self.match(tasks[0], field("a", "First name"))
        self.assertEqual(sorted(c for c, _ in race(lambda: self.allow(tasks[0]))), [200] + [409] * 7)

    def test_off_by_default_and_kill_switch(self):
        self.store.put("settings", {})
        self.assertEqual(self.ok("GET", "/api/apply")["settings"], {"on": False, "pick": False, "others": False, "min_score": 70, "daily": 10, "wait_days": 15, "mode": "check", "browser": "own", "spot": "show"})
        jid = self.ready()
        self.assertEqual(self.next(), "off")
        self.settings(on=True)
        task = self.filled()
        self.settings(on=False)
        for call in (self.match(task), self.allow(task), self.file(task)):
            self.assertEqual(call[0], 409)
        self.assertEqual(self.row(jid)["state"], "queued")
        self.settings(on=True)
        self.assertEqual(self.next()["job_id"], jid)

    def test_kill_switch_keeps_a_sent_form(self):
        jid = self.ready()
        task = self.filled()
        self.allow(task)
        self.settings(on=False)
        self.assertEqual(self.result(task)[0], 200)
        self.assertEqual(self.row(jid)["state"], "applied")

    def test_settings_are_limited_and_survive_the_settings_page(self):
        got = self.settings(on="yes", daily=500, min_score=-4)
        self.assertEqual(got["settings"], {"on": False, "pick": False, "others": False, "min_score": 0, "daily": 50, "wait_days": 15, "mode": "send", "browser": "own", "spot": "show"})
        self.settings(on=True, daily=3)
        self.ok("PUT", "/api/settings", {"auto": False})
        self.assertEqual(self.ok("GET", "/api/apply")["settings"], {"on": True, "pick": False, "others": False, "min_score": 70, "daily": 3, "wait_days": 15, "mode": "send", "browser": "own", "spot": "show"})

    def test_daily_limit_by_local_day(self):
        jid, other = self.ready(1), self.ready(2)
        self.settings(on=True, daily=1)
        self.send()
        self.assertEqual(self.next(), "limit")
        midnight = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).astimezone()

        def sent_at(when):
            self.store.run("UPDATE applications SET submitted_at=? WHERE job_id=?", (utc(when), jid))
            self.store.put("apply_sent", {k: utc(when) for k in self.store.get("apply_sent")})
            return self.ok("GET", "/api/apply")["sent_today"]
        self.assertEqual(sent_at(midnight + timedelta(seconds=1)), 1)
        self.assertEqual(sent_at(midnight - timedelta(seconds=1)), 0)
        self.assertEqual(self.next()["job_id"], other)

    def test_limit_is_checked_again_at_submit(self):
        self.ready(1)
        self.ready(2)
        self.send()
        task = self.filled()
        self.settings(on=True, daily=1)
        self.assertEqual(self.allow(task)[0], 409)

    def test_letter_or_status_change_stops_an_open_form(self):
        jid = self.ready()
        task = self.filled()
        self.ok("PUT", f"/api/jobs/{jid}/letter", {"letter": "Changed"})
        self.assertEqual(self.allow(task)[0], 409)
        self.assertEqual(self.next(), "empty")
        self.ok("POST", f"/api/jobs/{jid}/approve", {})
        task = self.filled()
        self.store.run("UPDATE jobs SET letter='Sneaky' WHERE id=?", (jid,))  # changed, not yet moved
        self.assertEqual(self.file(task, "letter")[0], 409)
        self.assertEqual(self.allow(task)[0], 409)
        task = self.filled()
        self.ok("POST", f"/api/jobs/{jid}/status", {"status": "skipped"})
        self.assertEqual(self.allow(task)[0], 409)
        self.assertEqual(self.next(), "empty")

    def test_stale_runs_and_restart(self):
        jid = self.ready()
        task = self.filled()
        self.age(jid, minutes=11)
        self.assertEqual(self.allow(task)[0], 409)
        self.assertEqual((self.row(jid)["state"], self.row(jid)["reason"]), ("needs_you", "too_slow"))
        self.ok("POST", f"/api/apply/{jid}/retry", {})
        task = self.filled()
        self.stop()
        self.start()
        self.assertEqual(self.allow(task)[0], 200)
        self.age(jid, minutes=6)
        self.assertEqual(self.next(), "empty")
        self.assertEqual(self.row(jid)["state"], "unsure")
        self.assertEqual(self.result(task)[0], 409)

    def test_unsure_is_never_sent_again_without_the_person(self):
        jid = self.ready()
        self.send("unsure")
        self.assertEqual(self.next(), "empty")
        self.assertEqual(self.call("POST", f"/api/apply/{jid}/retry", {})[0], 400)
        self.ok("POST", f"/api/apply/{jid}/retry", {"not_sent": True})
        self.assertEqual(self.next()["job_id"], jid)

    def test_skipping_an_unsure_one_still_blocks_a_resend(self):
        jid = self.ready()
        self.send("unsure")
        self.ok("POST", f"/api/apply/{jid}/skip", {})
        self.assertEqual(self.store.job(jid)["status"], "skipped")
        self.assertIsNone(self.row(jid))
        self.assertEqual(self.ok("GET", "/api/state")["apply"]["waiting"], 0)
        self.store.set_status(jid, "ready", "Approved by you")
        self.assertEqual(self.next(), "empty")

    def test_the_same_posting_twice(self):
        self.ready(1)
        self.send()
        jid = self.store.add_jobs([gh(1, title="Other", company="Copy", url="https://boards.greenhouse.io/acme/jobs/1")], PROFILE)[0]
        self.store.set_status(jid, "ready", "Approved by you")
        self.assertEqual(self.next(), "empty")
        self.assertEqual(self.row(jid)["state"], "needs_you")
        self.ok("POST", f"/api/apply/{jid}/retry", {})
        self.assertEqual(self.next(), "empty")

    def test_a_job_applied_to_before_is_not_sent_again(self):
        jid = self.ready()
        self.store.set_status(jid, "applied", "Marked as applied")
        self.assertEqual(self.call("POST", f"/api/jobs/{jid}/approve", {})[0], 400)
        self.store.set_status(jid, "ready", "Approved some other way")
        self.assertEqual(self.next(), "empty")
        self.assertEqual(self.row(jid)["state"], "needs_you")

    def test_after_submit_failures(self):
        a, b = self.ready(1), self.ready(2)
        self.send("needs_you", "rejected")
        self.assertEqual((self.row(a)["state"], self.row(a)["reason"]), ("needs_you", "rejected"))
        self.assertEqual(self.ok("GET", "/api/apply")["sent_today"], 0)
        self.send("needs_you", "tab_closed")
        self.assertEqual(self.row(b)["state"], "unsure")
        self.ok("POST", f"/api/apply/{a}/retry", {})
        self.assertEqual(self.next()["job_id"], a)

    def test_captcha_or_code_after_submit_needs_the_tick(self):
        for n, reason in enumerate(("captcha", "code"), 1):
            jid = self.ready(n)
            self.send("needs_you", reason)
            self.assertTrue(self.row(jid)["submitted_at"])
            self.assertEqual(self.call("POST", f"/api/apply/{jid}/retry", {})[0], 400)
            self.assertEqual(self.call("POST", f"/api/apply/{jid}/retry", {"not_sent": "yes"})[0], 400)
            self.ok("POST", f"/api/apply/{jid}/retry", {"not_sent": True})
            self.assertEqual(self.row(jid)["submitted_at"], None)
            self.send()
            self.assertEqual(self.row(jid)["state"], "applied")

    def test_a_possibly_sent_one_is_kept_when_taken_back(self):
        jid = self.ready()
        self.send("needs_you", "code")
        self.ok("PUT", f"/api/jobs/{jid}/letter", {"letter": "Changed"})  # leaves Ready to send
        self.assertEqual(self.row(jid)["state"], "needs_you")
        self.ok("POST", f"/api/apply/{jid}/skip", {})
        self.assertIsNone(self.row(jid))
        self.store.set_status(jid, "ready", "Approved by you")
        self.assertEqual(self.next(), "empty")
        self.assertEqual(self.row(jid)["state"], "needs_you")
        self.assertEqual(self.call("POST", f"/api/apply/{jid}/retry", {})[0], 400)

    def test_interface_files_are_served(self):
        for path, kind in (("/js/screens/auto.js", "text/javascript"), ("/css/auto.css", "text/css")):
            c = http.client.HTTPConnection("127.0.0.1", self.port)
            c.request("GET", path)
            r = c.getresponse()
            r.read()
            c.close()
            self.assertEqual((r.status, r.getheader("Content-Type").split(";")[0]), (200, kind), path)

    def test_multi_choice_answers_are_stored_a_line_each(self):
        jid = self.ready()
        task = self.next()
        f = field("a", "Which tools?", "checkboxes", options=["Python", "Go"], multiple=True)
        self.match(task, f)
        post = lambda answer: self.call("POST", f"/api/apply/{jid}/answers", {"answers": [{"question": "Which tools?", "answer": answer}]})
        self.assertEqual(post("Python\nCobol")[0], 400)
        self.assertEqual(post("Python\nGo")[0], 200)
        self.assertEqual(self.ok("GET", "/api/answers")["answers"][0]["answer"], "Python\nGo")
        self.assertEqual(self.match(self.next(), f)[1]["values"], {"a": ["Python", "Go"]})

    def test_applied_without_permission_is_unsure(self):
        jid = self.ready()
        task = self.filled()
        self.assertEqual(self.result(task)[0], 200)
        self.assertEqual(self.row(jid)["state"], "unsure")

    def test_sent_and_skip(self):
        a, b = self.ready(1), self.ready(2)
        task = self.next()
        self.assertEqual(self.call("POST", f"/api/apply/{a}/sent", {})[0], 400)
        self.result(task, "needs_you", "nonsense", "x" * 5000)
        self.assertEqual((self.row(a)["reason"], len(self.row(a)["detail"])), ("error", 500))
        self.ok("POST", f"/api/apply/{a}/sent", {})
        self.assertEqual((self.row(a)["state"], self.store.job(a)["status"]), ("applied", "applied"))
        self.assertEqual(self.call("POST", f"/api/apply/{a}/skip", {})[0], 400)
        self.assertEqual(self.next()["job_id"], b)
        self.ok("POST", f"/api/apply/{b}/skip", {})
        self.assertEqual((self.row(b), self.store.job(b)["status"]), (None, "skipped"))

    def test_questions_then_answers(self):
        jid = self.ready()
        task = self.next()
        fields = [field("a", "Do you own a boat?", "radio", options=["Yes", "No"]), field("b", "Tell us about yourself", "textarea")]
        code, got = self.match(task, *fields)
        self.assertEqual((code, got["values"], len(got["questions"])), (200, {}, 2))
        self.assertEqual(self.allow(task)[0], 409)
        self.assertEqual(self.row(jid)["state"], "questions")
        self.assertEqual(self.ok("GET", "/api/state")["open_questions"], 2)
        post = lambda *a: self.call("POST", f"/api/apply/{jid}/answers", {"answers": [{"question": q, "answer": x} for q, x in a]})
        self.assertEqual(post(("Do you own a boat?", "Perhaps"))[0], 400)
        self.assertEqual(post(("Do you own a boat?", "No"), ("Something else", "x"))[0], 200)
        self.assertEqual([q["question"] for q in self.row(jid)["questions"]], ["Tell us about yourself"])
        self.assertNotIn("Something else", json.dumps(self.ok("GET", "/api/answers")))
        post(("Tell us about yourself", "I fix networks"))
        self.assertEqual(self.row(jid)["state"], "queued")
        task = self.next()
        self.assertEqual(self.match(task, *fields)[1]["values"], {"a": "No", "b": "I fix networks"})

    def test_a_stop_ends_the_run(self):
        jid = self.ready()
        task = self.next()
        code, got = self.match(task, field("a", "Passport number"))
        self.assertEqual(code, 409, got)
        self.assertEqual((self.row(jid)["state"], self.row(jid)["reason"]), ("needs_you", "error"))

    def test_only_supported_and_ready_jobs_are_queued(self):
        self.ready(1, url="https://x.io/1", source="")
        jid = self.ready(2)
        self.store.set_status(jid, "applied", "Marked as applied")
        self.assertEqual(self.next(), "empty")
        self.assertEqual(self.ok("GET", "/api/apply")["items"], [])


class Check(Base):
    def begin(self, n=1, **k):
        self.settings(on=True, mode="check")
        self.jid = self.ready(n, **k)
        self.task = self.next()
        return self.task

    def ids(self):
        return {"job_id": self.task["job_id"], "run": self.task["run"]}

    def present(self):
        return self.ext("result", {**self.ids(), "result": "needs_you", "reason": "check"})

    def test_a_form_is_filled_never_sent_and_marked_when_the_person_did(self):
        self.assertTrue(self.begin()["check"])
        code, got = self.ext("assist", {**self.ids(), "fields": [field("a", "First name"), field("b", "Notice period?")]})
        self.assertEqual((code, got["values"], got["guesses"]), (200, {"a": "Test"}, {}))
        self.assertEqual(self.row(self.jid)["state"], "filling", "nothing is asked in Dossier")
        self.assertEqual(self.ext("submitting", self.ids())[0], 409)
        self.present()
        self.assertEqual((self.row(self.jid)["reason"], self.ok("GET", "/api/apply")["sent_today"]), ("check", 0))
        self.assertEqual(self.ext("assist", {**self.ids(), "fields": [field("a", "Last name")]})[1]["values"], {"a": "Person"}, "a later page of the form")
        self.assertEqual(self.ext("assist", {**self.ids(), "run": "x", "fields": []})[0], 409)
        self.assertEqual(self.ext("finished", self.ids())[0], 200)
        self.assertEqual((self.row(self.jid)["state"], self.ok("GET", "/api/apply")["sent_today"]), ("applied", 1))

    def test_a_closed_tab_is_a_question_not_a_second_try(self):
        self.begin()
        self.present()
        self.assertEqual(self.ext("closed", self.ids())[0], 200)
        self.assertEqual(self.row(self.jid)["state"], "unsure")
        self.assertEqual(self.next(), "empty")

    def test_a_few_forms_at_a_time_within_the_days_limit(self):
        self.settings(on=True, mode="check")
        for n in range(1, 8):
            self.ready(n)
        for _ in range(5):
            self.task = self.next()
            self.present()
        self.assertEqual(self.next(), "check")
        self.settings(on=True, mode="check", daily=3)
        self.assertEqual(self.next(), "limit")

    def test_any_site_once_the_browser_allows_it(self):
        self.settings(on=True, mode="check")
        self.ready(1, url="https://careers.example.com/1", source="Remotive")
        self.assertEqual(self.next(), "empty")
        task = self.ext("next", {"others": True})[1]["task"]
        self.assertEqual((task["check"], task["other"], task["url"]), (True, True, "https://careers.example.com/1"))


class Pick(Base):
    def test_pick(self):
        good = self.store.add_jobs([gh(1)], PROFILE)[0]
        self.store.add_jobs([gh(2, title="Cook", description="x")], PROFILE)
        blocked = self.store.add_jobs([gh(3, location="USA")], PROFILE)[0]
        claims = self.store.add_jobs([gh(4)], PROFILE)[0]
        self.store.run("UPDATE jobs SET letter='I know Docker' WHERE id=?", (claims,))
        self.store.run("UPDATE jobs SET score=99 WHERE id IN (?,?)", (blocked, claims))
        self.assertEqual(self.next(), "empty")  # pick is off
        self.settings(on=True, pick=True, min_score=50)
        app = self.server.app
        with mock.patch.object(app, "approve", wraps=app.approve) as approve:
            self.assertEqual(self.next()["job_id"], good)
        approve.assert_called_once_with(good, False, "Approved by auto-apply")
        job = self.store.job(good)
        self.assertEqual(job["status"], "ready")
        self.assertIn("Network Engineer 1", job["letter"])
        self.ok("PUT", f"/api/jobs/{good}/letter", {"letter": "Mine"})  # taken back by the person
        self.assertEqual(self.next(), "empty")

    def test_pick_takes_remote_jobs_listed_for_other_countries_but_not_office_ones(self):
        remote = self.store.add_jobs([gh(1, location="Remote, United States")], PROFILE)[0]
        office = self.store.add_jobs([gh(2, location="New York, USA (on-site)")], PROFILE)[0]
        self.settings(on=True, pick=True, min_score=0)
        self.assertEqual(self.next()["job_id"], remote)
        self.assertEqual(self.store.job(office)["status"], "inbox")

    def test_pick_waits_before_the_same_company_again(self):
        first, second = self.store.add_jobs([gh(1, company="Acme Labs"), gh(2, company="ACME labs")], PROFILE)
        self.store.set_status(first, "applied", "Sent")
        self.settings(on=True, pick=True, min_score=0)
        self.assertEqual(self.next(), "empty")
        self.store.run("UPDATE jobs SET applied_at=? WHERE id=?", (ago(days=16), first))
        self.assertEqual(self.next()["job_id"], second)
        self.assertEqual(applyqueue.recent_companies(self.store, 0), set())
        self.assertEqual(applyqueue.recent_companies(self.store, 15), {"acmelabs"}, "one under way counts too")
        self.store.run("UPDATE applications SET state='needs_you', reason='closed', submitted_at=NULL")
        self.assertEqual(applyqueue.recent_companies(self.store, 15), set(), "a job that was closed doesn't")

    def test_pick_waits_for_new_scores(self):
        jid = self.store.add_jobs([gh(1)], PROFILE)[0]
        self.settings(on=True, pick=True, min_score=0)
        self.server.app.rescoring = threading.current_thread()
        self.assertEqual(self.next(), "empty")
        self.server.app.rescoring = None
        self.assertEqual(self.next()["job_id"], jid)

    def test_pick_waits_for_a_resume(self):
        self.store.add_jobs([gh(1)], PROFILE)
        self.settings(on=True, pick=True, min_score=0)
        self.ok("DELETE", "/api/apply/resume")
        self.assertEqual(self.next(), "empty")


class TailoredResume(Base):
    def test_the_approved_resume_is_attached(self):
        del self.server.app.resume_file
        self.ok("DELETE", "/api/apply/resume")
        jid = self.store.add_jobs([gh(1)], PROFILE)[0]
        self.ok("POST", f"/api/jobs/{jid}/draft", {})
        self.ok("POST", f"/api/jobs/{jid}/approve", {"claims_ok": True})
        approved = self.server.app.resume_file(jid, "pdf")
        self.assertEqual(self.ok("GET", "/api/apply")["resume"]["kind"], "tailored")
        task = self.next()
        self.assertEqual(self.match(task, field("a", "Resume/CV", "file", accept=".pdf"))[1]["files"], {"a": "resume"})
        got = self.file(task)[1]
        self.assertEqual((got["name"], got["type"], base64.b64decode(got["data"])), approved)
        self.assertTrue(approved[2].startswith(b"%PDF"))
        self.assertEqual(self.allow(task)[0], 200)

    def test_pick_approves_and_freezes_the_resume(self):
        del self.server.app.resume_file
        self.store.add_jobs([gh(1)], PROFILE)
        self.settings(on=True, pick=True, min_score=0)
        jid = self.next()["job_id"]
        self.assertTrue(self.store.rows("SELECT frozen FROM resumes WHERE job_id=?", (jid,))[0]["frozen"])

    def test_downloaded_and_learned_pages_give_the_greenhouse_board(self):
        app, job = self.server.app, {"source": "Greenhouse", "company": "GitLab", "url": "https://about.gitlab.com/jobs/123456"}
        self.assertIsNone(apply.apply_url(job, applyqueue._boards(app)))
        page = {"name": "GitLab", "url": "https://job-boards.greenhouse.io/gitlab", "jobs": 1, "places": []}
        raw = json.dumps({"version": 1, "made_at": "2026-12-29T03:00:00Z", "companies": [page, {**page, "url": "https://jobs.lever.co/other"}]}).encode()
        with mock.patch.object(companies, "download", return_value=raw):
            companies.refresh(self.store)
        self.assertIn("for=gitlab&token=123456", apply.apply_url(job, applyqueue._boards(app)))
        self.ok("PUT", "/api/settings", {"boards": ["https://boards.greenhouse.io/GitLab"]})  # the same page, spelled another way
        self.assertIn("token=123456", apply.apply_url(job, applyqueue._boards(app)))
        self.store.add_jobs([gh(1, company="Other Firm", url="https://job-boards.greenhouse.io/otherfirm/jobs/7")], PROFILE)
        companies.learn(self.store)
        self.assertIn("for=otherfirm&token=9", apply.apply_url({**job, "company": "Other Firm", "url": "https://other.example/jobs/9"}, applyqueue._boards(app)))
        with mock.patch.object(companies, "known", side_effect=AssertionError("read again for every job")):
            applyqueue._boards(app)


class Resume(Base):
    def stub(self, fn):
        return mock.patch.object(self.server.app, "resume_file", fn, create=True)

    def test_upload(self):
        put = lambda data, name="cv.pdf": self.call("PUT", "/api/apply/resume", {"name": name, "data": data})
        self.assertEqual(put(base64.b64encode(b"MZ nope").decode())[0], 400)
        self.assertEqual(put("!!!")[0], 400)
        self.assertEqual(put(base64.b64encode(b"%PDF" + b"0" * 5_000_000).decode())[0], 400)
        self.assertEqual(put(PDF, "..\\..\\evil")[1]["resume"], {"kind": "uploaded", "name": "evil.pdf"})
        self.ok("DELETE", "/api/apply/resume")
        self.assertEqual(self.ok("GET", "/api/apply")["resume"], {"kind": "none", "name": ""})
        jid = self.ready()
        task = self.next()
        self.assertEqual(self.match(task, field("a", "Resume", "file"))[0], 409)
        self.assertEqual(self.row(jid)["reason"], "no_resume")

    def test_tailored_name_and_type_are_passed_through(self):
        jid = self.ready()
        asked = []
        with self.stub(lambda job_id, format: asked.append((job_id, format)) or ("سيرة.docx", DOCX, b"PK tailored")):
            self.assertEqual(self.ok("GET", "/api/apply")["resume"]["kind"], "tailored")
            task = self.next()
            self.assertEqual(self.match(task, field("a", "Resume", "file", accept=".pdf,.docx"))[1]["files"], {"a": "resume"})
            got = self.file(task)[1]
        self.assertEqual((got["name"], got["type"], base64.b64decode(got["data"])), ("سيرة.docx", DOCX, b"PK tailored"))
        self.assertEqual(set(asked), {(jid, "pdf")})

    def test_falls_back_to_the_upload_then_stops(self):
        def broken(job_id, format):
            raise OSError("no fonts")
        jid = self.ready()
        with self.stub(broken):
            task = self.filled()
            self.assertEqual(self.file(task)[1]["name"], "cv.pdf")
            self.settings(on=False)
            self.settings(on=True)
            self.ok("DELETE", "/api/apply/resume")
            task = self.next()
            self.assertEqual(self.match(task, field("a", "Resume", "file"))[0], 409)
        self.assertEqual(self.row(jid)["reason"], "no_resume")


class Duplicates(Base):
    def test_a_company_site_address_of_an_applied_job_counts(self):
        for n, url in ((5, "https://acme.io/careers?gh_jid=900"), (6, "https://acme.io/careers/901")):
            old = self.store.add_jobs([gh(n, url=url)], PROFILE)[0]  # no saved board, so it has no form address
            self.store.set_status(old, "applied", "Applied by hand")
        for n, posting in ((1, 900), (2, 901)):
            jid = self.ready(n, url=f"https://job-boards.greenhouse.io/acme/jobs/{posting}")
            self.assertEqual(self.next(), "empty")
            self.assertEqual(self.row(jid)["state"], "needs_you")

    def test_a_form_open_at_backup_time_blocks_other_copies(self):
        self.ready(1)
        self.filled()
        backup = self.ok("GET", "/api/backup")
        self.ok("POST", "/api/restore", backup)
        self.settings(on=True)
        copy = self.ready(2, url="https://boards.greenhouse.io/acme/jobs/1")
        self.assertEqual(self.next(), "empty")
        self.assertEqual(self.row(copy)["state"], "needs_you")


class Changes(Base):
    def test_an_answer_given_in_saved_answers_queues_the_job_again(self):
        jid = self.ready()
        self.match(self.next(), field("q", "Notice period"))
        self.ok("POST", "/api/answers", {"question": "Notice period", "answer": "2 weeks"})
        self.assertEqual(self.row(jid)["state"], "queued")
        self.assertEqual(self.match(self.next(), field("q", "Notice period"))[1]["values"], {"q": "2 weeks"})

    def test_a_change_while_the_form_is_open_stops_the_send(self):
        self.ok("POST", "/api/answers", {"question": "Notice period", "answer": "2 weeks"})
        jid = self.ready()
        for change in (("POST", "/api/answers", {"question": "Notice period", "answer": "3 months"}),
                       ("PUT", "/api/profile", {**PROFILE, "phone": "+213 9"}),
                       ("DELETE", "/api/apply/resume", None)):
            task = self.next()
            self.assertEqual(self.match(task, field("q", "Notice period"), field("r", "Resume", "file"))[0], 200)
            self.ok(*change)
            self.assertEqual(self.allow(task)[0], 409, change[1])
            self.assertEqual(self.row(jid)["state"], "queued", change[1])


class Keeping(Base):
    def test_restoring_never_sends_twice(self):
        a, b, c = self.ready(1), self.ready(2), self.ready(3)
        before = self.ok("GET", "/api/backup")  # nothing sent yet
        self.send()
        task = self.filled()
        self.allow(task)
        during = self.ok("GET", "/api/backup")  # b is being submitted
        self.ok("POST", "/api/restore", during)
        self.assertFalse(self.ok("GET", "/api/apply")["settings"]["on"])
        self.assertEqual((self.row(a)["state"], self.row(b)["state"]), ("applied", "unsure"))
        self.assertEqual(self.result(task)[0], 409)
        self.ok("POST", "/api/restore", before)  # older than both submissions
        self.settings(on=True)
        self.assertEqual(self.next()["job_id"], c)
        self.assertEqual((self.row(a)["state"], self.row(b)["state"]), ("needs_you", "needs_you"))

    def test_restored_filling_row_and_old_backup(self):
        jid = self.ready()
        self.next()
        backup = self.ok("GET", "/api/backup")
        self.ok("POST", "/api/restore", backup)
        self.assertEqual(self.row(jid)["state"], "unsure")  # it may have gone through after the backup was made
        self.assertTrue(self.row(jid)["submitted_at"])
        self.assertEqual(self.call("POST", f"/api/apply/{jid}/retry", {})[0], 400)
        del backup["tables"]["applications"]
        self.ok("POST", "/api/restore", backup)
        self.assertEqual(self.ok("GET", "/api/apply")["items"], [])

    def test_bad_application_rows_are_refused(self):
        self.ready()
        self.next()
        backup = self.ok("GET", "/api/backup")
        for change in ({"state": "go"}, {"url": "javascript:alert(1)"}, {"questions": "{"}):
            bad = json.loads(json.dumps(backup))
            bad["tables"]["applications"][0].update(change)
            self.assertEqual(self.call("POST", "/api/restore", bad)[0], 400, change)

    def test_wipe_removes_the_resume(self):
        self.ready()
        self.next()
        self.assertTrue((Path(self.dir.name) / "resume.pdf").exists())
        self.ok("POST", "/api/wipe", {"confirm": "delete everything"})
        self.assertFalse((Path(self.dir.name) / "resume.pdf").exists())
        self.assertEqual(self.ok("GET", "/api/apply")["items"], [])

    def test_old_jobs_with_an_application_stay(self):
        keep, drop = self.store.add_jobs([gh(1), gh(2)], PROFILE)
        self.store.run("UPDATE jobs SET created_at='2000-01-01T00:00:00Z'")
        self.store.run("INSERT INTO applications (job_id, state) VALUES (?, 'unsure')", (keep,))
        self.store.drop_stale()
        self.assertIsNotNone(self.store.job(keep))
        self.assertIsNone(self.store.job(drop))


if __name__ == "__main__":
    unittest.main()
