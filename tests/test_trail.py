"""Following a listing to its form. Every page here is made up and nothing is read from the network."""
import json
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import apply, facts, finder, trail  # noqa: E402
from tests.test_finder import OTHER, TEXT, lever  # noqa: E402
from tests.test_apply import UUID  # noqa: E402

LEVER = f"https://jobs.lever.co/acme/{UUID}"
JOB = {"id": 1, "title": "Network Engineer", "company": "Acme Inc.", "url": "https://board.example/jobs/1", "description": TEXT, "location": "Remote", "source": "Some board"}


def listing(site="", link="", extra=""):
    data = json.dumps({"@type": "JobPosting", "title": JOB["title"], "hiringOrganization": {"@type": "Organization", "name": "Acme", **({"sameAs": site} if site else {})}})
    return f'<title>Network Engineer at Acme</title><script type="application/ld+json">{data}</script><h1>Network Engineer</h1>{link}{extra}'


class Trail(unittest.TestCase):
    def web(self, pages, lists=None, rules=()):
        """pages: address to text, or to an exception. lists: careers page to its jobs."""
        self.asked = []

        def opened(url):
            self.asked.append(url)
            got = pages.get(url)
            if got is None or isinstance(got, Exception):
                raise got or urllib.error.HTTPError(url, 404, "Not Found", {}, None)
            return got if isinstance(got, tuple) else (url, got)
        for kept in (trail._lists, trail._list_lock, trail._rules):
            kept.clear()
        for p in (mock.patch.object(trail, "_open", opened), mock.patch.object(trail, "_board_jobs", lambda url: (lists or {}).get(url.rstrip("/"))), mock.patch.object(finder, "_with_text", lambda k, s, f: f)):
            p.start()
            self.addCleanup(p.stop)

    def test_the_listings_own_apply_link(self):
        self.web({JOB["url"]: listing(link=f'<a href="{LEVER}?utm_source=x">Apply now</a><a href="/signup">Apply on autopilot</a>')})
        self.assertEqual(trail.follow(JOB)["url"], LEVER + "/apply")

    def test_the_companys_site_leads_to_its_careers_page(self):
        found = [{"title": "Network Engineer (Remote)", "url": LEVER, "location": "Remote", "description": TEXT}]
        self.web({JOB["url"]: listing("https://acme.example"), "https://acme.example/": '<a href="/about">About</a><a href="/careers">Careers</a>',
                  "https://acme.example/careers": '<script src="https://jobs.lever.co/acme?x=1"></script>'}, {"https://jobs.lever.co/acme?x=1": found})
        got = trail.follow(JOB)
        self.assertEqual((got["url"], got["how"]), (LEVER + "/apply", "company"))

    def test_a_job_the_company_took_down(self):
        self.web({JOB["url"]: listing("https://acme.example"), "https://acme.example/": '<a href="https://jobs.lever.co/acme">Jobs</a>'},
                 {"https://jobs.lever.co/acme": [{"title": "Cook", "url": LEVER, "location": "", "description": OTHER}]})
        self.assertEqual(trail.follow(JOB)["why"], "gone")

    def test_a_namesakes_job_is_not_taken(self):
        page = {"title": "Network Engineer", "url": LEVER, "location": "Remote", "description": OTHER}
        self.web({JOB["url"]: listing()}, {"https://jobs.lever.co/acme": [page]})
        self.assertIsNone(trail.follow(JOB)["url"])
        self.web({JOB["url"]: listing()}, {"https://jobs.lever.co/acme": [{**page, "description": TEXT}]})
        self.assertEqual(trail.follow(JOB)["url"], LEVER + "/apply")

    def test_the_listing_itself_is_never_the_form(self):
        self.web({JOB["url"]: listing(link='<a href="/l/1">Apply</a>'), "https://board.example/l/1": listing(link="<form><input type=file></form>")})
        self.assertIsNone(trail.follow(JOB)["url"])

    def test_robots_txt_is_respected(self):
        rules = trail.rules_of("User-agent: BadBot\nDisallow: /\n\nUser-agent: *\nAllow: /\nDisallow: /l/\nDisallow: /*?q=\nAllow: /l/ok$")
        self.assertEqual([trail.permits(rules, p) for p in ("/", "/l/1", "/l/ok", "/l/ok2", "/a?q=1")], [True, False, True, False, False])
        self.web({JOB["url"]: listing(link='<a href="/l/1">Apply</a>'), "https://board.example/robots.txt": "User-agent: *\nDisallow: /l/"})
        got = trail.follow(JOB)
        self.assertEqual((got["url"], got["why"], got["at"]), (None, "blocked", "https://board.example/l/1"))
        self.assertNotIn("https://board.example/l/1", self.asked)

    def test_only_the_open_web_is_read(self):
        for url in ("http://127.0.0.1/x", "https://127.0.0.1/", "https://localhost/", "https://a.example:8443/", "file:///c:/x", "https://user@a.example/", "https://www.linkedin.com/jobs/1"):
            self.assertIsNone(trail.safe(url), url)
        self.assertEqual(trail.safe("http://a.example/jobs"), "https://a.example/jobs")
        with mock.patch("socket.getaddrinfo", return_value=[(0, 0, 0, "", ("192.168.1.1", 443))]):
            self.assertFalse(trail._public("inside.example"))

    def test_a_workday_list(self):
        job = "https://acme.wd5.myworkdayjobs.com/Jobs/job/Remote/Network-Engineer_R1"
        self.web({JOB["url"]: listing(), "https://acme.wd5.myworkdayjobs.com/robots.txt": "Sitemap: https://acme.wd5.myworkdayjobs.com/Jobs/siteMap.xml\nSitemap: https://evil.example/x",
                  "https://acme.wd5.myworkdayjobs.com/Jobs/siteMap.xml": f"<loc>{job}</loc><loc>{job.replace('Network-Engineer_R1', 'Senior-Cook_R2')}</loc>",
                  job: f'<script type="application/ld+json">{json.dumps({"@type": "JobPosting", "description": TEXT})}</script>'})
        self.assertEqual(trail.follow(JOB), {"url": job, "how": "name", "account": True})

    def test_apply_by_email(self):
        self.web({})
        got = trail.follow({**JOB, "description": "Please send your CV to jobs@acme.example before Friday."})
        self.assertEqual((got["why"], got["at"]), ("email", "jobs@acme.example"))
        self.assertNotEqual(trail.follow({**JOB, "description": "Our addresses look like first.last@acme.example."})["why"], "email")

    def test_titles(self):
        for a, b, want in (("Network Engineer (m/w/d)", "Network Engineer", 1), ("Sr. Engineer", "Senior Engineer", 1), ("Network Engineer", "Network Engineer, Berlin", 0.8), ("Network Engineer", "Sales Engineer", 0), ("Engineer", "Engineer II", 0)):
            self.assertEqual(trail.titled(a, b), want, (a, b))


class Facts(unittest.TestCase):
    PROFILE = {"country": "Algeria", "facts": {"work_in": ["Algeria"], "pay": "20000 USD a year", "start": "Two weeks", "adult": "Yes"}, "experience": [{"title": "Technician", "place": "Lab"}]}
    JOB = {"company": "Acme", "location": "Remote, Germany", "source": "Remote OK", "title": "Engineer"}

    def say(self, label, kind="radio", options=("Yes", "No"), profile=None, job=None):
        return facts.answer(label, kind, list(options), profile or self.PROFILE, job or self.JOB, apply._pays)

    def test_permits_follow_the_list_of_countries(self):
        for label, want in (("Are you legally authorized to work in the United States?", "No"), ("Are you authorized to work in Algeria?", "Yes"), ("Will you require sponsorship to work in the US?", "Yes"),
                            ("Will you now or in the future require visa sponsorship?", "Yes"), ("Do you require sponsorship for your right to work in your current location?", "No"),
                            ("Are you eligible to work in the U.S. without sponsorship?", "No"), ("Are you a U.S. citizen or authorized to work in the US?", None),
                            ("Are you authorized to work in the EU?", None), ("Can you work without requiring sponsorship in the US?", None)):
            self.assertEqual(self.say(label), want, label)
        self.assertIsNone(self.say("Are you authorized to work in the US?", profile={"country": "Algeria"}), "nothing said, nothing answered")

    def test_pay_needs_the_same_currency_and_period(self):
        for label, want in (("Desired annual salary (USD)", "20000 USD a year"), ("Salary expectation in EUR", None), ("Expected monthly salary", None)):
            self.assertEqual(self.say(label, "text", ()), want, label)
        self.assertEqual(self.say("What is your expected annual salary?", "number", ()), "20000")

    def test_the_rest(self):
        self.assertEqual(self.say("Have you previously worked at Acme?"), "No")
        self.assertIsNone(self.say("Have you previously worked at Acme?", profile={**self.PROFILE, "experience": [{"title": "Intern", "place": "Acme GmbH"}]}))
        self.assertEqual(self.say("How did you hear about us?", options=("LinkedIn", "Job board", "Other")), "Job board")
        spoken = {**self.PROFILE, "languages": [{"name": "English", "level": "Fluent"}]}
        self.assertEqual(self.say("What is your level of English?", "select", ("Basic", "Good", "Fluent or native"), spoken), "Fluent or native")
        self.assertIsNone(self.say("What is your level of German?", "text", (), spoken))
        self.assertEqual(self.say("Current company", "text", ()), "Lab")

    def test_only_guesses_and_only_when_the_person_checks(self):
        fields = [{"id": "a", "type": "radio", "label": "Are you legally authorized to work in the United States?", "required": True, "options": ["Yes", "No"]},
                  {"id": "b", "type": "radio", "label": "I consent to Acme keeping my data", "required": True, "options": ["Yes", "No"]}]
        profile = {**self.PROFILE, "first_name": "", "email": ""}
        plan = apply.assist_form(fields, profile, [], "", self.JOB, None)
        self.assertEqual((plan["values"], plan["guesses"]), ({}, {"a": "No"}))
        self.assertEqual(apply.plan_form(fields, profile, [], "", self.JOB, None)["values"], {})


if __name__ == "__main__":
    unittest.main()
