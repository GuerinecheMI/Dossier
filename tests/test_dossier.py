"""Run with: python -m unittest discover tests"""
import base64
import http.client
import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import companies, core, finder, sources, trail  # noqa: E402
from app.db import Store, url_key  # noqa: E402
from app.server import Problem, clean_profile, clean_settings, make_server  # noqa: E402

PROFILE = clean_profile({
    "full_name": "Test Person", "first_name": "Test", "last_name": "Person", "email": "t@example.com", "phone": "+213 1", "city": "Algiers",
    "country": "Algeria", "github": "https://github.com/t", "intro": "I study telecoms", "availability": "Part-time",
    "skills": ["Python", "C++", "Networking"],
    "projects": [{"name": "Web thing", "summary": "A site", "skills": ["HTML"]}, {"name": "Camera board", "summary": "Camera on a chip", "skills": ["ESP32", "Python"]}],
    "preferences": {"titles": ["Network Engineer"], "keywords": ["Embedded"], "job_types": ["Part-time"], "regions": ["Africa", "EMEA"], "exclude": ["door-to-door"], "elsewhere": False}})


def make(**k):
    return {"title": "Network Engineer", "company": "Acme", "url": "https://x.io/1", "location": "Worldwide", "description": "Python work", "job_type": "", **k}


class Text(unittest.TestCase):
    def test_html(self):
        self.assertEqual(core.to_text("<p>Hi&nbsp;there</p><ul><li>One</li><li>Two</li></ul><script>bad()</script>"), "Hi there\n\n- One\n- Two")
        self.assertEqual(core.to_text("&lt;p&gt;R&amp;amp;D&lt;/p&gt;"), "R&D")

    def test_terms(self):
        self.assertTrue(core.has_term("C++", "Good C++ skills"))
        self.assertFalse(core.has_term("C", "C++ and C#"))
        self.assertFalse(core.has_term("Java", "JavaScript"))
        self.assertTrue(core.has_term("Node.js", "we use node.js."))


class Score(unittest.TestCase):
    def test_places(self):
        fit = lambda s: core.location_fit(s, PROFILE["preferences"], "Algeria")
        for s in ("Worldwide", "Anywhere in the World", "Home based - EMEA", "Algiers, Algeria", "Home Based - Americas; Home based - Worldwide"):
            self.assertEqual(fit(s), "open", s)
        for s in ("USA", "Remote, United States", "Anywhere in the US", "Europe"):
            self.assertEqual(fit(s), "closed", s)
        for s in ("Cape Town, South Africa", "Remote - South Africa", "Sub-Saharan Africa"):
            self.assertEqual(fit(s), "closed", s)
        for s in ("Africa", "Remote, Africa", "South Africa, Kenya, Algeria", "South Africa or anywhere in Africa"):
            self.assertEqual(fit(s), "open", s)
        self.assertEqual(core.location_fit("South Africa", {"regions": []}, "South Africa"), "open")
        for s in ("", "Remote", "Fully remote"):
            self.assertEqual(fit(s), "unknown", s)

    def test_order(self):
        good = core.score_job(make(job_type="Part Time"), PROFILE)
        full = core.score_job(make(job_type="Full-Time"), PROFILE)
        senior = core.score_job(make(title="Senior Network Engineer", description="Python. 8+ years of experience"), PROFILE)
        closed = core.score_job(make(location="USA"), PROFILE)
        self.assertGreater(good[0], full[0])
        self.assertGreater(full[0], senior[0])
        self.assertTrue(closed[2])
        self.assertLessEqual(closed[0], 15)

    def test_mistakes_seen_in_real_jobs(self):
        def why(**k):
            return " ".join(r["text"] for r in core.score_job(make(**k), PROFILE)[1])
        self.assertIn("German speaker", why(title="Video Editor (freelance, German speaking)"))
        self.assertIn("Swedish speaker", why(title="SWEDISH SPEAKING Support"))
        self.assertNotIn("speaker", why(title="Public speaking coach"))
        self.assertNotIn("speaker", core.score_job(make(title="Arabic-Speaking Tutor"), {**PROFILE, "languages": [{"name": "Arabic"}]})[1].__str__())
        self.assertIn("text says full-time", why(job_type="Intern", description="Job Type: Full-time internship"))
        self.assertNotIn("text says full-time", why(job_type="Intern", description="Full-time or part-time"))

    def test_the_kind_of_work_decides(self):
        prefs = {**PROFILE["preferences"], "titles": ["Network Engineer", "Video Editor"], "keywords": ["Telecom", "Embedded"]}
        who = {**PROFILE, "preferences": prefs, "languages": [{"name": "English"}, {"name": "Arabic"}]}
        score = lambda **k: core.score_job(make(**k), who)[0]
        wanted = score()
        for title in ("Telecom Account Executive", "Embedded Solution Sales", "Network Recruiter", "Marketing Intern"):
            self.assertLess(score(title=title), 45, title)
        self.assertGreater(wanted, 60)
        self.assertGreater(score(title="Firmware Developer"), score(title="Brand Designer"))
        self.assertEqual(core.role_of("Firmware Engineer | $120/hr"), ["embedded"])
        partners = score(title="Regional Network Intern", description="Grow our network of partner schools. Write reports.")
        self.assertLess(partners, score(title="Regional Network Intern", description="Configure routers, BGP and VLANs."))

    def test_other_languages_and_countries(self):
        who = {**PROFILE, "languages": [{"name": "English"}, {"name": "Arabic"}]}
        why = lambda **k: str(core.score_job(make(**k), who)[1])
        self.assertIn("German speaker", why(title="Audiobook Tester - German"))
        self.assertIn("Dutch speaker", why(description="You are fluent in Dutch."))
        for body in ("Fluent in Dutch is a plus.", "Fluent in English.", "We polish our products."):
            self.assertNotIn("speaker", why(description=body), body)
        self.assertIn("French speaker", why(title="Arabic to French Translator"))
        for body in ("Open exclusively to candidates residing in Canada.", "Location & payout eligibility: Based in Canada or Australia."):
            self.assertIn("location limit", why(description=body), body)

    def test_levels(self):
        self.assertIn("beginners", str(core.score_job(make(description="Python. We hire at all levels."), PROFILE)[1]))
        old_hand = {**PROFILE, "years_experience": 12.0}
        self.assertNotIn("Senior or lead", str(core.score_job(make(title="Senior Network Engineer"), old_hand)[1]))
        self.assertEqual(core.score_job({"title": None, "description": None}, clean_profile({}))[2], False)

    DEV = clean_profile({"country": "Egypt", "city": "Cairo", "years_experience": 2, "skills": ["Python", "Django", "SQL"],
                         "languages": [{"name": "English"}, {"name": "Arabic"}], "preferences": {"titles": ["Software Engineer"], "elsewhere": False}})

    def dev(self, who=None, **k):
        return core.score_job(make(**{"title": "Software Engineer", "description": "Python, Django and SQL.", **k}), {**self.DEV, **(who or {})})

    def wants(self, title, **more):
        return {**self.DEV, "skills": [], "preferences": {"titles": [title], "elsewhere": False}, **more}

    def test_posts_for_other_countries_never_look_strong(self):
        self.assertGreaterEqual(self.dev()[0], 70)
        for line in ("Must be authorized to work in the U.S.", "Candidates must reside in the U.S.", "Must be US-based.", "Applicants must have US work authorization.",
                     "US-based candidates only.", "We can only hire in the US and Canada.", "Must have the right to work in the UK.", "This is a US-based role.",
                     "Must be based in Berlin."):
            self.assertLess(self.dev(description="Python, Django and SQL. " + line)[0], 70, line)
            self.assertIn("location limit", str(self.dev(description=line)[1]), line)
        for title in ("Software Engineer (US only)", "Software Engineer (US-REMOTE)", "Software Engineer - Remote, Canada"):
            self.assertLess(self.dev(title=title)[0], 70, title)
        for line in ("Come and work with us only if you like Python.", "We are a US-based company.", "The salary for US based candidates is higher.", "Must be based in Egypt or Jordan.", "You must be located in a quiet place."):
            self.assertNotIn("location limit", str(self.dev(description=line)[1]), line)
        american = {"country": "United States", "city": ""}
        self.assertNotIn("location limit", str(self.dev(american, description="Must be US-based.")[1]))

    def test_remote_jobs_for_other_countries(self):
        """The person can ask for them. They stay visible, below the same job open to everyone."""
        self.assertIs(clean_profile({})["preferences"]["elsewhere"], True)
        self.assertIs(clean_profile({"preferences": {"elsewhere": False}})["preferences"]["elsewhere"], False)
        yes = {"preferences": {**self.DEV["preferences"], "elsewhere": True}}
        everyone = self.dev(yes, location="Remote, Worldwide")
        for k in ({"location": "Remote, USA"}, {"location": "USA", "source": "Himalayas"}, {"location": "Berlin", "description": "Python, Django and SQL. This is a remote role."},
                  {"location": "Worldwide", "description": "Python, Django and SQL. Must be US-based."}):
            score, why, blocked = self.dev(yes, **k)
            self.assertFalse(blocked, k)
            self.assertLessEqual(score, everyone[0] - 20, k)
            self.assertGreater(score, 40, k)
        for k in ({"location": "Berlin"}, {"location": "Hybrid, London"}, {"location": "Office Based - Beijing", "description": "A remote role."}, {"location": "Berlin", "description": "Work from home on Fridays, hybrid."}):
            self.assertTrue(self.dev(yes, **k)[2], k)  # an office abroad
        self.assertTrue(self.dev(location="Remote, USA")[2])  # switched off

    def test_places_that_only_look_open(self):
        fit = lambda loc, country="Egypt", city="Cairo": core.location_fit(loc, {}, country, city)
        for loc in ("Worldwide except Egypt", "Remote, excluding Egypt", "US only (not worldwide)", "Global Talent Hub - London"):
            self.assertEqual(fit(loc), "closed", loc)
        for loc in ("Cairo", "Worldwide except Iran", "Outside the US", "Global", "Global Remote"):
            self.assertEqual(fit(loc), "open", loc)
        self.assertEqual((fit("New Mexico, USA", "Mexico"), fit("Atlanta, Georgia", "Georgia"), fit("Tbilisi, Georgia", "Georgia")), ("closed", "closed", "open"))
        self.assertEqual((fit("USA", "United States"), fit("London, UK", "United Kingdom"), fit("Austria", "United States")), ("open", "open", "closed"))

    def test_required_languages(self):
        for line in ("German required.", "You must speak German.", "Excellent German skills are essential.", "Very good German and English skills required.",
                     "Fluent in English and German.", "Fluent in French. Knowledge of SAP is a plus.", "Python or Django. Fluent German is a must.",
                     "Fluent German required, Docker is a plus."):
            self.assertLessEqual(self.dev(description="Python, Django and SQL. " + line)[0], 30, line)
        for line in ("Fluent in English or German.", "Nice to have:\n- Fluent German", "German is a plus.", "Good knowledge of the German market.", "Ideally you speak French.", "If you have proficiency in Spanish, tell us.",
                     "You will polish our product."):
            self.assertNotIn("speaker", str(self.dev(description=line)[1]), line)
        self.assertLessEqual(self.dev(title="Software Engineer, Bilingual German & English")[0], 30)
        german = "Wir suchen eine Person für die Entwicklung und den Betrieb. Sie arbeiten mit Python und SQL. Das ist ein Job für Sie, und wir sind ein Team mit Zeit für die Arbeit."
        self.assertLessEqual(self.dev(title="Software Engineer (m/w/d)", description=german)[0], 30)

    def test_years_asked(self):
        for line, n in (("8+ years in software development", 8), ("Experience: 10+ years", 10), ("At least seven years of experience", 7), ("Minimum 8 years of professional Python", 8),
                        ("7+ yrs exp", 7), ("3-5 years of experience", 3), ("For over 12 years our company has delivered experience excellence", 0),
                        ("We have 15 years of experience building products", 0), ("5 years of experience is a plus, not required", 0), ("A 2 year contract", 0)):
            self.assertEqual(core.needed_years(line), n, line)

    def test_long_blank_posts_are_fast(self):
        start = time.time()
        for filler in (" ", "\n", "\t", "5 ", "must be ", "German and ", "US "):
            self.dev(description="Founded 5" + filler * (60000 // len(filler)) + ".")
        self.assertLess(time.time() - start, 8)

    def test_the_job_is_the_last_word(self):
        for title, wanted in (("Nurse Recruiter", "Nurse"), ("Nurse Educator - Sales", "Nurse"), ("Sales Representative (Nurse Staffing)", "Nurse"),
                              ("Accountant Recruiter", "Accountant"), ("Software Engineer Instructor", "Software Engineer")):
            self.assertLessEqual(self.dev(self.wants(wanted), title=title)[0], 40, title)
        for title, role in (("Software Engineer, Billing", "software"), ("Software Engineer - Revenue", "software"), ("Software Engineer, Compliance", "software"),
                            ("Developer - Closer to the metal", "software"), ("Medical Device Software Engineer", "software"), ("Travel RN", "healthcare"),
                            ("Nursing Assistant", "healthcare"), ("Talent Acquisition Partner", "hiring and HR"), ("Accounts Payable Specialist", "finance"),
                            ("Sales Engineer", "sales"), ("iOS Engineer", "software"), ("Content Writer", "marketing")):
            self.assertEqual(core.role_of(title)[0], role, title)

    def test_senior_titles(self):
        for title in ("Software Engineer III", "Software Engineer IV", "Software Engineer L6", "Snr Software Engineer", "SVP Software Engineer", "Software Engineer - Team Leader",
                      "Experienced Software Engineer", "Senior Software Engineer (mentoring recent graduates)"):
            self.assertLessEqual(self.dev(title=title)[0], 50, title)
        self.assertNotIn("Senior or lead", str(self.dev(title="Software Engineer (multiple seniority levels)")[1]))
        self.assertNotIn("Senior or lead", str(self.dev(self.wants("Account Manager"), title="Account Manager")[1]))

    def test_a_title_alone_is_not_a_strong_match(self):
        self.assertLess(self.dev(description="COBOL, Fortran, SAP and Haskell.", job_type="")[0], 70)
        core.score_job({"title": 5, "description": 7, "location": 3, "job_type": 4}, self.DEV)

    def test_exclude_and_hidden_limits(self):
        self.assertTrue(core.score_job(make(description="door-to-door sales"), PROFILE)[2])
        why = core.score_job(make(description="You must be based in the US."), PROFILE)[1]
        self.assertTrue(any("location limit" in r["text"] for r in why))


class Drafts(unittest.TestCase):
    def test_letter_uses_closest_work_and_only_facts(self):
        job = make(title="Embedded Engineer", description="ESP32 and Python, Kubernetes a plus")
        letter = core.write_letter(job, PROFILE)
        self.assertIn("Camera board", letter)
        self.assertNotIn("Kubernetes", letter)
        self.assertEqual(core.unsupported_claims(letter, PROFILE, job), [])

    def test_flags_invented_claims(self):
        self.assertEqual(core.unsupported_claims("I used Docker for 5 years and Python", PROFILE, make()), ["Docker", "5 years"])
        self.assertEqual(core.unsupported_claims("The Docker Engineer role", PROFILE, make(title="Docker Engineer")), [])

    def test_other_names_for_the_same_thing_are_no_claims(self):
        me = clean_profile({**PROFILE, "skills": ["JS", "k8s"], "experience": [{"title": "Web developer", "place": "Bluefin", "dates": "2022 to 2025", "bullets": ["Built shops in JS"]},
                                                                                {"title": "Waiter", "place": "Cafe", "dates": "Jan 2020 - Dec 2021", "bullets": ["Served guests"]}]})
        check = lambda text: core.unsupported_claims(text, me, make(description="We use Zuora"))
        for text in ("I write JavaScript and run it on Kubernetes.", "I have 3 years of experience as a web developer.", "I have three years of JavaScript.", "I haven't used Docker yet."):
            self.assertEqual(check(text), [], text)
        for text, what in (("I use Angular.", ["Angular"]), ("I know Docker.", ["Docker"]), ("I have 5 years of JavaScript.", ["5 years"]), ("I have five years of JavaScript.", ["five years"]),
                           ("I have over 3 years of JavaScript.", ["3 years"]), ("I have 3 years as a Network Engineer.", ["3 years"]), ("I know Golang.", ["Golang"]), ("I use Rust daily.", ["Rust"]),
                           ("I worked at Vodafone.", ["Vodafone"]), ("I use Zuora.", ["Zuora"]), ("I haven't used Docker, but I know Ansible.", ["Ansible"])):
            self.assertEqual(check(text), what, text)

    def test_dates(self):
        for dates, months in (("March 2021 - April 2024", 38), ("Jan 2022 to Dec 2024", 36), ("2022 to 2025", 36), ("03/2021 – 04/2024", 38), ("2021-03 to 2024-04", 38), ("2023", 0), ("", 0),
                              ("2019 to 2020, 2022 to 2023", 0), ("2025 to 2022", 0)):
            self.assertEqual(len(core._months(dates)), months, dates)
        self.assertGreater(len(core._months("2022 to present")), 40)

    def test_the_plain_letter_uses_the_posts_words_and_passes_its_own_check(self):
        me = clean_profile({**PROFILE, "intro": "I have 4 years of radio work behind me, and I go to university", "skills": ["JS", "k8s", "Customer service", "Go"],
                            "projects": [{"name": "Shopfront", "summary": "Worked at Bluefin for 2 years on a shop", "skills": ["JS"]}]})
        job = make(title="Frontend Developer", description="JavaScript, Kubernetes and Customer Support. Angular is a plus.")
        letter = core.write_letter(job, me)
        self.assertIn("I've already worked with JavaScript, Kubernetes and customer support.", letter)
        self.assertIn("The closest thing I've done to this: Shopfront", letter)
        self.assertNotIn("Angular", letter)
        self.assertEqual(core.unsupported_claims(letter, me, job), [])


class Forms(unittest.TestCase):
    def fill(self, *fields, answers=(), letter=""):
        rows = [{"id": str(i), "type": "text", **(f if isinstance(f, dict) else {"label": f})} for i, f in enumerate(fields)]
        return core.match_fields(rows, PROFILE, list(answers), letter)

    def test_basics(self):
        got, unknown = self.fill("First Name *", "Last name", "Full name", "Email address", "Phone", "LinkedIn Profile", "GitHub URL", "Location (City)", "Cover letter", letter="Hello")
        self.assertEqual([got.get(str(i)) for i in range(9)], ["Test", "Person", "Test Person", "t@example.com", "+213 1", None, "https://github.com/t", "Algiers, Algeria", "Hello"])

    def test_does_not_guess(self):
        got, unknown = self.fill("Company name", "Friend's email address", "Emergency contact phone number", "Do you agree? I agree to the terms", "Passport number", "Password")
        self.assertEqual(got, {})
        asked = [u["question"] for u in unknown]
        self.assertNotIn("Passport number", asked)

    def test_answers_and_options(self):
        bank = [{"question": "Will you require visa sponsorship?", "answer": "No"}]
        f = {"label": "Will you now require visa sponsorship?", "type": "radio", "options": ["Yes", "No"]}
        self.assertEqual(self.fill(f, answers=bank)[0], {"0": "No"})
        self.assertEqual(self.fill({**f, "options": ["No, never", "No, not now"]}, answers=bank)[0], {})  # unclear, so left alone
        self.assertEqual(self.fill("Do you own a car or van?", answers=bank)[1][0]["question"], "Do you own a car or van?")


class Feeds(unittest.TestCase):
    """Samples follow the shapes the live feeds returned in December 2026."""

    def test_himalayas(self):
        raw = json.dumps({"jobs": [
            {"title": "A", "companyName": "C", "locationRestrictions": [], "employmentType": "Full Time", "pubDate": 1789818192, "applicationLink": "https://himalayas.app/a", "description": "<p>x</p>"},
            {"title": "B", "companyName": "C", "locationRestrictions": ["France", "Spain", "Italy", "Malta", "Algeria"], "employmentType": "Part Time", "pubDate": 1789818192, "applicationLink": "https://himalayas.app/b"}]})
        a, b = sources.parse_himalayas(raw)
        self.assertEqual((a["location"], a["posted"]), ("Worldwide", "2026-09-19"))
        self.assertEqual(b["location"], "France, Spain, Italy, Malta and 1 more")
        self.assertEqual(core.location_fit(b["location_full"], {}, "Algeria"), "open")

    def test_himalayas_search(self):
        q = sources.himalayas_queries({"searches": ["iot"], "job_types": ["Part-time"], "country": "Algeria"})
        self.assertEqual(q[0], {"sort": "recent", "country": "Algeria", "q": "iot"})
        self.assertEqual([(x["employment_type"], x["page"]) for x in q[1:]], [("Part Time", 1), ("Part Time", 2)])
        page = json.dumps({"jobs": [{"title": "A", "companyName": "C", "applicationLink": "https://himalayas.app/a"}]})
        with mock.patch.object(sources, "get", return_value=page) as get, mock.patch.object(sources.time, "sleep"):
            self.assertEqual(len(sources.fetch_himalayas({"searches": ["a", "b"], "country": "Algeria"})), 1)
        self.assertIn("country=Algeria", get.call_args[0][0])

    def test_others(self):
        j = sources.parse_jobicy(json.dumps({"jobs": [{"jobTitle": "Head", "companyName": "P", "url": "https://jobicy.com/1", "jobGeo": "USA", "jobType": ["Full-Time"], "pubDate": "2026-12-27T21:02:31+00:00", "jobDescription": "<p>x</p>"}]}))[0]
        self.assertEqual((j["job_type"], j["posted"]), ("Full-Time", "2026-12-27"))
        r = sources.parse_remoteok(json.dumps([{"legal": "x"}, {"position": "PM", "company": "CS", "url": "https://remoteOK.com/1", "date": "2026-12-26T01:20:21+00:00", "location": "US Only", "tags": ["devops"]}]))
        self.assertEqual(len(r), 1)
        g = sources.parse_greenhouse(json.dumps({"jobs": [{"title": "T", "company_name": "GitLab", "absolute_url": "https://job-boards.greenhouse.io/gitlab/jobs/1", "location": {"name": "Remote, United States"}, "first_published": "2026-07-22T13:38:40-04:00", "content": "&lt;p&gt;Hi&lt;/p&gt;"}]}))[0]
        self.assertEqual((g["description"], g["posted"]), ("Hi", "2026-07-22"))
        l = sources.parse_lever(json.dumps([{"text": "CSM", "hostedUrl": "https://jobs.lever.co/x/1", "createdAt": 1788199939703, "categories": {"location": "Atlanta", "commitment": "Regular Full Time"}, "description": "<div>d</div>", "lists": [{"text": "Skills", "content": "<li>a</li>"}]}]), "X")[0]
        self.assertIn("- a", l["description"])
        a = sources.parse_ashby(json.dumps({"jobs": [{"title": "E", "jobUrl": "https://jobs.ashbyhq.com/A/1", "employmentType": "PartTime", "location": "Remote - European Union", "secondaryLocations": [{"location": "Algeria"}], "publishedAt": "2024-03-04T14:29:08.532+00:00", "descriptionHtml": "<p>x</p>"}]}), "A")[0]
        self.assertEqual(a["job_type"], "Part-Time")
        self.assertIn("Algeria", a["location_full"])

    def test_wwr(self):
        raw = """<?xml version="1.0"?><rss xmlns:media="http://search.yahoo.com/mrss/"><channel><item><media:content url="x"/><title>Lemon.io: Senior React Dev</title><region>Anywhere in the World</region>
        <country>Andorra</country><skills>AWS, Python</skills><type>Full-Time</type><description>&lt;p&gt;Hi&lt;/p&gt;</description><pubDate>Tue, 22 Dec 2026 18:58:07 +0000</pubDate><link>https://weworkremotely.com/remote-jobs/a?utm_source=rss</link></item></channel></rss>"""
        j = sources.parse_wwr(raw)[0]
        self.assertEqual((j["company"], j["title"], j["posted"]), ("Lemon.io", "Senior React Dev", "2026-12-22"))
        self.assertIn("Python", j["description"])

    def test_boards(self):
        self.assertEqual(sources.read_board("https://job-boards.greenhouse.io/canonical/jobs/1"), ("greenhouse", "canonical"))
        self.assertEqual(sources.read_board("https://jobs.ashbyhq.com/Ashby"), ("ashby", "Ashby"))
        self.assertIsNone(sources.read_board("https://example.com/careers"))


class Server(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.store = Store(self.dir.name)
        self.server = make_server(self.store, 0)
        self.port = self.server.server_address[1]
        self.server.app.port = self.port
        self.server.app.hosts = {f"127.0.0.1:{self.port}"}
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.ok("PUT", "/api/profile", PROFILE)

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.store.con.close()
        self.dir.cleanup()

    def call(self, method, path, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port)
        c.request(method, path, json.dumps(body) if body is not None else None, {"X-Dossier": "1", **(headers or {})})
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, (json.loads(data) if "json" in r.getheader("Content-Type") else data.decode())

    def ok(self, *a, **k):
        code, data = self.call(*a, **k)
        self.assertEqual(code, 200, data)
        return data

    def test_other_sites_are_kept_out(self):
        self.assertEqual(self.call("GET", "/api/profile", headers={"X-Dossier": ""})[0], 403)
        self.assertEqual(self.call("GET", "/api/profile", headers={"Origin": "https://evil.example"})[0], 403)
        self.assertEqual(self.call("GET", "/", headers={"Host": "evil.example"})[0], 403)
        self.assertEqual(self.call("GET", "/api/ext/jobs", headers={"X-Dossier-Token": "nope"})[0], 401)
        self.assertEqual(self.call("GET", "/../data/dossier.db")[0], 404)

    def test_whole_journey(self):
        token = {"X-Dossier-Token": self.store.get("token")}
        jid = self.ok("POST", "/api/jobs", make(source=""))["id"]
        self.assertFalse(self.ok("POST", "/api/jobs", make(url="https://x.io/1?utm_source=z"))["new"])
        fields = {"fields": [{"id": "a", "label": "Cover letter", "type": "textarea"}, {"id": "b", "label": "Do you own a boat?", "type": "text"}], "job_id": jid}
        self.ok("POST", f"/api/jobs/{jid}/draft", {})
        self.assertEqual(self.call("POST", "/api/ext/match", fields, token)[0], 400)  # not approved yet
        self.ok("PUT", f"/api/jobs/{jid}/letter", {"letter": "I know Docker"})
        self.assertEqual(self.call("POST", f"/api/jobs/{jid}/approve", {})[0], 400)  # invented skill
        self.ok("PUT", f"/api/jobs/{jid}/letter", {"letter": "Dear <b>team</b>"})
        self.assertEqual(self.ok("POST", f"/api/jobs/{jid}/approve", {})["status"], "ready")
        got = self.ok("POST", "/api/ext/match", fields, headers=token)
        self.assertEqual(got["values"], {"a": "Dear <b>team</b>"})
        self.assertEqual(self.ok("GET", "/api/state")["open_questions"], 1)
        self.assertIn("&lt;b&gt;", self.ok("GET", f"/print/{jid}/letter"))
        self.assertEqual(self.ok("PUT", f"/api/jobs/{jid}/letter", {"letter": "New text"})["status"], "shortlist")
        self.assertEqual(self.call("POST", "/api/ext/applied", {"job_id": jid}, token)[0], 400)
        self.ok("POST", f"/api/jobs/{jid}/approve", {})
        self.ok("POST", "/api/ext/applied", {"job_id": jid}, headers=token)
        self.assertEqual(self.ok("GET", "/api/state")["counts"]["applied"], 1)

    def raw(self, path, **headers):
        c = http.client.HTTPConnection("127.0.0.1", self.port)
        c.request("GET", path, None, headers)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r, data

    def test_resume_files(self):
        jid = self.ok("POST", "/api/jobs", make(source=""))["id"]
        for kind, start in (("pdf", b"%PDF-"), ("docx", b"PK")):
            for i in (jid, 0):
                r, data = self.raw(f"/resume/{i}.{kind}")
                self.assertEqual(r.status, 200)
                self.assertTrue(data.startswith(start))
                self.assertRegex(r.getheader("Content-Disposition"), r'^attachment; filename="Test-Person-CV[\w-]*\.' + kind + '"$')
        self.assertEqual(self.raw(f"/resume/{jid}.pdf", Host="evil.example")[0].status, 403)
        self.assertEqual(self.raw("/resume/999.pdf")[0].status, 404)
        self.assertIn("Camera board", self.ok("GET", f"/print/{jid}/cv"))

    def test_resume_falls_back_to_word_for_other_alphabets(self):
        self.ok("PUT", "/api/profile", {**PROFILE, "full_name": "محمد"})
        name, mime, data = self.server.app.resume_file(0, "pdf")
        self.assertTrue(name.endswith(".docx") and "wordprocessingml" in mime and data.startswith(b"PK"))

    def test_resume_choices_and_the_approved_copy(self):
        token = {"X-Dossier-Token": self.store.get("token")}
        jid = self.ok("POST", "/api/jobs", make(source=""))["id"]
        path, ask = f"/api/jobs/{jid}/resume", {"job_id": jid}
        self.assertEqual(self.call("POST", "/api/ext/resume", ask, token)[0], 400)  # not approved yet
        got = self.ok("PUT", path, {"headline": "Network person", "hide": ["project:Web thing"], "junk": 1})
        self.assertEqual(got["choices"], {"headline": "Network person", "hide": ["project:Web thing"]})
        self.assertEqual(got["doc"]["headline"], "Network person")
        self.assertNotIn("Web thing", json.dumps(got["doc"]))
        self.ok("POST", f"/api/jobs/{jid}/approve", {})
        sent = self.ok("POST", "/api/ext/resume", ask, headers=token)
        self.assertTrue(base64.b64decode(sent["data"]).startswith(b"%PDF-"))
        self.ok("PUT", "/api/profile", {**PROFILE, "full_name": "Someone Else"})
        self.assertEqual(self.ok("GET", path)["doc"]["name"], "Test Person")  # the approved copy stays
        self.assertEqual(self.ok("POST", "/api/ext/resume", ask, headers=token), sent)
        self.assertEqual(self.ok("PUT", path, {})["status"], "shortlist")  # a changed resume needs a new approval
        self.ok("POST", f"/api/jobs/{jid}/approve", {})
        self.assertEqual(self.ok("GET", path)["doc"]["name"], "Someone Else")
        self.ok("POST", f"/api/jobs/{jid}/status", {"status": "applied"})
        self.assertEqual(self.call("PUT", path, {"headline": "x"})[0], 400)

    def test_the_sent_copy_is_the_one_from_that_moment(self):
        jid = self.ok("POST", "/api/jobs", make(source=""))["id"]
        path = f"/api/jobs/{jid}"
        self.ok("POST", path + "/approve", {})
        self.ok("PUT", path + "/letter", {"letter": "Changed"})  # back to Shortlist, so the approved copy is gone
        self.ok("PUT", "/api/profile", {**PROFILE, "headline": "Second"})
        self.ok("POST", path + "/status", {"status": "applied"})
        self.ok("PUT", "/api/profile", {**PROFILE, "headline": "Third"})
        self.assertEqual(self.ok("GET", path + "/resume")["doc"]["headline"], "Second")
        self.assertEqual(self.call("POST", path + "/approve", {})[0], 400)
        self.store.run("UPDATE resumes SET frozen='', choices='not json'")  # sent before copies were kept
        self.assertFalse(self.ok("GET", path + "/resume")["approved"])

    def test_editing_while_approving(self):
        jid = self.ok("POST", "/api/jobs", make(source=""))["id"]
        for i in range(15):
            words = {"summary": f"Version {i}"}
            both = [threading.Thread(target=self.ok, args=("PUT", f"/api/jobs/{jid}/resume", words)),
                    threading.Thread(target=self.ok, args=("POST", f"/api/jobs/{jid}/approve", {}))]
            [t.start() for t in both], [t.join() for t in both]
            if self.store.job(jid)["status"] == "ready":
                last = self.store.rows("SELECT what FROM history ORDER BY id DESC LIMIT 1")[0]["what"]
                self.assertEqual(last, "Approved by you")

    def test_resume_wording_survives_cleaning_up(self):
        a, b = self.store.add_jobs([make(source="X"), make(source="X", title="Other", url="https://x.io/2")], PROFILE)
        self.assertEqual(self.ok("PUT", f"/api/jobs/{a}/resume", {"headline": ""})["doc"]["headline"], "")
        self.store.run("UPDATE jobs SET created_at='2020-01-01'")
        self.store.drop_stale()
        self.assertEqual([r["id"] for r in self.store.rows("SELECT id FROM jobs")], [a])

    def test_scoring_many_jobs_does_not_block_the_page(self):
        app = self.server.app
        self.store.add_jobs([make(source="X", title=f"Job {i}", url=f"https://x.io/{i}") for i in range(120)], PROFILE)
        gate, real = threading.Event(), core.score_job

        def slow(job, profile):
            gate.wait(20)
            return real(job, profile)
        with mock.patch("app.db.score_job", slow):
            start = time.time()
            self.ok("PUT", "/api/profile", {**PROFILE, "headline": "One"})
            first = app.rescoring
            self.ok("PUT", "/api/profile", {**PROFILE, "preferences": {**PROFILE["preferences"], "titles": ["Job 7"]}})
            self.assertTrue(self.ok("GET", "/api/state")["rescoring"])
            self.assertLess(time.time() - start, 10)
            second = app.rescoring
            gate.set()
            first.join(20), second.join(20)
        self.assertFalse(self.ok("GET", "/api/state")["rescoring"])
        self.assertEqual(self.ok("GET", "/api/jobs")["jobs"][0]["title"], "Job 7")  # the newest profile won
        self.assertTrue(self.store.get("rules"))

    def test_backup_restore_wipe(self):
        self.ok("POST", "/api/jobs", make())
        backup = self.ok("GET", "/api/backup")
        self.assertNotIn(self.store.get("token"), json.dumps(backup))
        self.assertEqual(self.call("POST", "/api/wipe", {"confirm": "yes"})[0], 400)
        self.ok("POST", "/api/wipe", {"confirm": "delete everything"})
        self.assertEqual(self.ok("GET", "/api/profile")["full_name"], "")
        self.assertNotIn(b"t@example.com", self.store.path.read_bytes())
        self.ok("POST", "/api/restore", backup)
        self.assertEqual(self.ok("GET", "/api/profile")["full_name"], "Test Person")
        bad = json.loads(json.dumps(backup))
        bad["tables"]["jobs"][0]["url"] = "javascript:alert(1)"
        self.assertEqual(self.call("POST", "/api/restore", bad)[0], 400)
        self.assertEqual(self.ok("GET", "/api/state")["counts"]["shortlist"], 1)  # nothing changed

    def test_one_broken_feed_does_not_stop_the_rest(self):
        def broken(want):
            raise OSError("down")
        feeds = {"a": ("A", broken), "b": ("B", lambda want: [sources.job("B", "Network Engineer", "Z", "https://z.io/9", "Worldwide")])}
        with mock.patch.dict(sources.FEEDS, feeds, clear=True):
            self.server.app.fetching["running"] = True
            self.server.app.store.put("settings", {"feeds": {"a": True, "b": True}, "boards": [], "ai": {}})
            self.server.app._fetch()
        state = self.ok("GET", "/api/state")
        self.assertFalse(state["fetching"]["running"])
        self.assertEqual([bool(r["error"]) for r in state["fetching"]["results"]], [True, False])
        self.assertEqual(state["counts"]["inbox"], 1)

    def test_a_search_learns_companies_and_never_fails_over_it(self):
        app, asked = self.server.app, []
        app.logos = None  # it would look for one on the page of this job
        old = make(url="https://jobs.lever.co/acme/1")

        def feed(want):
            asked.append(want)
            return [old]
        with mock.patch.dict(sources.FEEDS, {"b": ("B", feed)}, clear=True):
            self.store.put("settings", {"feeds": {"b": True}, "boards": [], "ai": {}})
            self.store.add_jobs([old], PROFILE)
            self.store.run("UPDATE jobs SET created_at='2020-01-01T00:00:00Z'")
            app._fetch()
            self.assertEqual(self.ok("GET", "/api/state")["counts"]["inbox"], 0)
            self.assertEqual([p["url"] for p in companies.known(self.store)], ["https://jobs.lever.co/acme"])
            self.assertEqual((asked[0]["store"], asked[0]["practice"]), (self.store, False))
            with mock.patch.object(companies, "learn", side_effect=OSError("full")), mock.patch("builtins.print"):
                app._fetch()
        self.assertEqual((app.fetching["running"], app.fetching["results"][0]["error"]), (False, ""))

    def test_companies_are_learned_when_forms_are_found(self):
        app, left = self.server.app, [2, 1, 0]
        with mock.patch.object(finder, "look", lambda a: left.pop(0)), mock.patch.object(trail, "look", lambda a: 0), mock.patch.object(companies, "learn") as learned:
            app.look_for_forms()
        self.assertEqual((left, learned.call_count), ([], 1))

    def test_automatic_search_timing(self):
        app = self.server.app
        self.assertTrue(app.fetch_due())  # never searched
        self.store.put("last_fetch", "2020-01-01T00:00:00Z")
        self.assertTrue(app.fetch_due())
        from app.db import now
        self.store.put("last_fetch", now())
        self.assertFalse(app.fetch_due())
        self.store.put("last_fetch", "2020-01-01T00:00:00Z")
        self.ok("PUT", "/api/settings", {"auto": False})
        self.assertFalse(app.fetch_due())

    def test_job_sites_added_by_an_update_are_on(self):
        self.store.put("settings", {"auto": True, "feeds": {"himalayas": True, "jobicy": False}, "boards": []})  # saved by an older version
        feeds = self.server.app.settings["feeds"]
        self.assertFalse(feeds["jobicy"])
        self.assertEqual({k for k, on in feeds.items() if not on}, {"jobicy"})
        self.assertEqual(set(feeds), set(sources.FEEDS))

    def test_shortlisting_writes_the_letter_once(self):
        jid = self.store.add_jobs([make(source="X")], PROFILE)[0]
        job = self.ok("POST", f"/api/jobs/{jid}/status", {"status": "shortlist"})
        self.assertIn("Network Engineer", job["letter"])
        self.ok("PUT", f"/api/jobs/{jid}/letter", {"letter": "Mine"})
        self.ok("POST", f"/api/jobs/{jid}/status", {"status": "inbox"})
        self.assertEqual(self.ok("POST", f"/api/jobs/{jid}/status", {"status": "shortlist"})["letter"], "Mine")

    def test_ai_stays_on_this_computer(self):
        for url in ("http://example.com", "http://127.0.0.1.evil.com", "https://localhost@evil.com"):
            with self.assertRaises(Problem):
                clean_settings({"ai": {"url": url}})
        self.assertEqual(url_key("https://www.X.io/a/?utm_source=1&id=2"), "x.io/a?id=2")


if __name__ == "__main__":
    unittest.main()
