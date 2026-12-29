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

    def test_wordings_from_real_forms(self):
        here = {**self.JOB, "location": "Algiers, Algeria"}
        for label, want in (("Are you legally authorized to work in the country for which you are applying?", "Yes"), ("Are you authorized to work in the country for which you applied?", "Yes"),
                            ("In which countries are you authorized to work?", None), ("Are you over the age of 18?", "Yes")):
            self.assertEqual(self.say(label, job=here), want, label)
        self.assertEqual(self.say("Are you authorized to work in the country for which you applied?"), "No")
        for level, want in (("Native", "Yes"), ("Fluent", "Yes"), ("Good", None)):
            self.assertEqual(self.say("Do you speak English fluently?", profile={**self.PROFILE, "languages": [{"name": "English", "level": level}]}), want, level)
        self.assertIsNone(self.say("Do you speak German fluently?"))
        asked = [{"id": "a", "type": "textarea", "label": "Share two or three of your open-source contributions with links (GitHub PRs, issues, or projects you maintain), and a quick note on each", "required": True}]
        self.assertEqual(apply.assist_form(asked, {**self.PROFILE, "github": "https://github.com/example"}, [], "", self.JOB, None)["guesses"], {}, "a link alone doesn't answer this")

    def test_questions_that_only_look_like_these(self):
        here, place = {**self.JOB, "location": "Algiers, Algeria"}, "the country for which you are applying"
        for label in (f"Have you ever been denied the right to work in {place}?", f"Do you have any restrictions on your right to work in {place}?", f"Are you unable to work in {place}?",
                      f"Do you need a work permit to work in {place}?", f"Is there any reason you would not be authorized to work in {place}?", f"Are you authorized to work in a country other than {place}?",
                      f"Will your work authorization in {place} expire?", "Do you need a work permit in Algeria?", "Do you have dependents over the age of 18?", "Are you 18 or younger?", "Are you 18-25?", "Are you 18 to 25?",
                      "Do you have over 18 years of experience?", "Do you have at least 18 months of experience with Python?", "Are you at least 180 cm tall?",
                      "Are you based in Algiers, Algeria?", "Are you currently based in Germany or willing to relocate?"):
            self.assertIsNone(self.say(label, job=here), label)
        for label in ("Are you at least 18 years of age?", "Are you 18 years old or older?", "Please confirm you are over 18", "I am 18 or older", "Do you currently reside in Algeria?",
                      f"Are you legally authorized to work in {place} without the need for visa sponsorship?"):
            self.assertEqual(self.say(label, job=here), "Yes", label)
        asked = f"Are you authorized to work in {place}?"
        for town, may, want in (("Atlanta, Georgia", "United States", None), ("Atlanta, Georgia", "Georgia", None), ("Tbilisi, Georgia", "Georgia", "Yes"), ("Albuquerque, New Mexico", "Mexico", "No"),
                                ("Belfast, Northern Ireland", "Ireland", "No"), ("Belfast, Northern Ireland", "United Kingdom", "Yes")):
            self.assertEqual(self.say(asked, job={**self.JOB, "location": town}, profile={"facts": {"work_in": [may]}}), want, (town, may))
        for label, want in (("GitHub", True), ("Link to your GitHub profile", True), ("How do you use GitHub Copilot in your daily work?", False), ("Do you have experience with GitHub Actions?", False)):
            got = apply.assist_form([{"id": "a", "type": "text", "label": label, "required": True}], {**self.PROFILE, "github": "https://github.com/example"}, [], "", self.JOB, None)
            self.assertEqual("https://github.com/example" in (*got["values"].values(), *got["guesses"].values()), want, label)

    def test_where_the_person_lives_and_may_work(self):
        home = {**self.PROFILE, "city": "Oran", "region": "Oran Province"}
        for label, want in (("Please indicate your current city, state, and country.", "Oran, Oran Province, Algeria"), ("What is your current city, state/province and country of residence?", "Oran, Oran Province, Algeria"),
                            ("City, state, country", None), ("What city, state, and country do you plan to work from?", None), ("Please indicate your city, state, and country of birth", None),
                            ("Please indicate your current employer's city, state, and country", None), ("Please indicate your current city, state, and country, and whether you would relocate", None)):
            self.assertEqual(self.say(label, "text", (), home), want, label)
        asked = "Please indicate your current city, state, and country."
        self.assertEqual(self.say(asked, "text", (), {**home, "region": ""}), "Oran, Algeria", "marked for the person to check")
        self.assertEqual(self.say(asked, "text", (), {**home, "region": "Oran"}), "Oran, Algeria")
        self.assertIsNone(self.say(asked, "text", (), {**home, "city": ""}))
        two = {**self.PROFILE, "facts": {"work_in": ["Algeria", "France"]}}
        for label, want in (("In what countries do you have the unrestricted right to work?", "Algeria, France"), ("Which countries are you legally authorized to work in?", "Algeria, France"),
                            ("In which countries are you eligible to work without sponsorship?", "Algeria, France"), ("In what countries have you worked?", None), ("In which countries would you like to work?", None),
                            ("In what countries do you not have the right to work?", None), ("In which countries do you have the right to work, and on what basis?", None), ("Which countries are you a citizen of?", None),
                            ("In which countries do you need sponsorship to work?", None), ("In which EU countries do you have the right to work?", None)):
            self.assertEqual(self.say(label, "text", (), two), want, label)
        self.assertIsNone(self.say("In what countries do you have the right to work?", "text", (), {"country": "Algeria"}), "where a person lives says nothing about permits")

    def test_a_job_in_an_american_state(self):
        asked = "Will you now or in the future require Acme to sponsor an immigration case in order to employ you?"
        for place, want in (("San Francisco, California", "Yes"), ("Hybrid", None), ("London, New York", None), ("Tijuana, Baja California", None), ("Toronto, CA", None), ("California", None)):
            self.assertEqual(self.say(asked, job={**self.JOB, "location": place}), want, place)
        self.assertEqual(self.say(asked, profile={**self.PROFILE, "facts": {"work_in": ["United States"]}}, job={**self.JOB, "location": "Austin, Texas"}), "No")

    def test_languages_to_tick(self):
        some, all_that = ["English (ENG)", "Spanish (SPA)", "French (FRA)", "Arabic (ARA)"], "Language Skill(s) (Check all that apply)"
        spoken = lambda *levels: {**self.PROFILE, "languages": [{"name": n, "level": x} for n, x in levels]}
        both = spoken(("English", "Native"), ("French", "Intermediate"))
        for label, want in ((all_that, ["English (ENG)", "French (FRA)"]), ("Which languages do you speak?", ["English (ENG)", "French (FRA)"]), ("Which languages do you speak fluently?", None),
                            ("Which other languages do you speak?", None), ("Which languages would you like to learn?", None), ("Programming languages (check all that apply)", None), ("Which languages does your team speak?", None)):
            self.assertEqual(self.say(label, "checkboxes", some, both), want, label)
        for why, options, who in (("not offered", some, spoken(("English", "Native"), ("German", "Good"))), ("too little to say so unasked", some, spoken(("English", "Native"), ("French", "Basic"))),
                                  ("two of them", [*some, "English (UK)"], both), ("says more", ["English (native speaker)", "French (FRA)"], both), ("nothing said", some, self.PROFILE)):
            self.assertIsNone(self.say(all_that, "checkboxes", options, who), why)
        field = {"id": "a", "type": "checkboxes", "multiple": True, "label": all_that, "required": True, "options": some}
        self.assertEqual(apply.assist_form([field], both, [], "", self.JOB, None)["guesses"], {"a": ["English (ENG)", "French (FRA)"]})

    def test_the_last_university_in_a_long_list(self):
        asked = 'Which university are you currently attending or did you last attend? Please select "Other (School Not Listed)" if your school is not listed.'
        some = ["Example College", "Sample University", "The University of Example", "University of Example at Sample", "Other (School Not Listed)"]
        bsc, msc = {"title": "BSc Physics", "place": "University of Example", "dates": "2018 to 2021"}, {"title": "MSc Physics", "place": "Sample University", "dates": "2021 to 2023"}
        say = lambda label, *schools, options=some: self.say(label, "select", options, {**self.PROFILE, "education": list(schools)})
        self.assertEqual(say(asked, {"title": "CCNA", "place": "Cisco", "dates": "2025"}, bsc), "The University of Example")
        self.assertEqual(say(asked, bsc, msc), "Sample University", "the last one, in any order")
        self.assertEqual(say(asked, bsc, options=["Example University [IN]", "University of Example [England]"]), "University of Example [England]")
        self.assertIsNone(say(asked, bsc, options=["University of Example [IN]", "University of Example [England]"]))
        self.assertIsNone(say(asked, bsc, {**msc, "dates": ""}), "which was last isn't known")
        self.assertIsNone(say(asked, {**bsc, "place": "University of Nowhere"}), "Other is for the person to say")
        self.assertIsNone(say(asked, bsc, options=[*some, "University of Example"]), "two of them")
        for label in ("Which university are you currently attending?", "Which university would you like to attend?", "Which university did you last visit with us?", "Which university did your referrer last attend?",
                      "Which university did you last attend? If you didn't graduate, please say why."):
            self.assertIsNone(say(label, bsc), label)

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
