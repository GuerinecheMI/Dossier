"""Parsers for the newer job sites and careers pages. Samples follow the shapes seen live on 28 December 2026."""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import boards, feeds, reader, sources  # noqa: E402
from app.core import location_fit  # noqa: E402

PREFS = {"regions": ["Africa", "North Africa", "MENA", "EMEA", "Middle East"]}


def fit(j):
    return location_fit(j["location_full"], PREFS, "Algeria")


def rss(*items, **tags):
    items = items or ("".join(f"<{k}>{v}</{k}>" for k, v in tags.items()),)
    return "<rss><channel><title>Acme</title>" + "".join(f"<item>{i}</item>" for i in items) + "</channel></rss>"


class Reading(unittest.TestCase):
    def test_refuses_document_types_and_entities(self):
        for bad in ('<!DOCTYPE x [<!ENTITY a "b">]><rss/>', '<rss><!entity a "b"></rss>'):
            with self.assertRaises(ValueError):
                reader.read_xml(bad)

    def test_repairs_bare_ampersands_outside_cdata(self):
        item = reader.read_xml("\ufeff" + rss("<link>https://x.example/?a=1&b=2&amp;c</link><d><![CDATA[R&D]]></d>")).find(".//item")
        self.assertEqual((item.findtext("link"), item.findtext("d")), ("https://x.example/?a=1&b=2&c", "R&D"))

    def gather(self, answers, **k):
        def parse(raw):
            return [reader.job("S", "T", "C", "https://x.example/" + raw, posted="2020-01-01" if raw == "old" else "")]
        with mock.patch.object(reader, "get", side_effect=answers):
            return reader.gather([("u", parse)] * len(answers), **k)

    def test_gather_skips_repeats_and_failures_and_says_so(self):
        jobs = self.gather(["a", OSError("x"), "a", "b"])
        self.assertEqual((len(jobs), jobs.note), (2, "1 of 4 pages didn't answer"))
        with self.assertRaises(OSError):
            self.gather([OSError("x"), OSError("x")])

    def test_gather_leaves_out_old_posts_only_when_asked(self):
        self.assertEqual(len(self.gather(["old", "a"])), 2)
        self.assertEqual(len(self.gather(["old", "a"], days=60)), 1)


class Places(unittest.TestCase):
    def test_a_city_in_algeria_counts_as_algeria(self):  # The Flex lists cities without their countries
        self.assertEqual(fit(reader.job("S", "T", "C", "u", "London", location_full="London, Oran, Tunis")), "open")
        self.assertEqual(reader.job("S", "T", "C", "u", "Algiers, Algeria")["location_full"], "Algiers, Algeria")
        self.assertEqual(fit(reader.job("S", "T", "C", "u", "Oranmore")), "closed")


class Sites(unittest.TestCase):
    def test_empty_items_do_not_break_a_feed(self):
        for parse in (feeds.parse_remowork, feeds.parse_rwfa, feeds.parse_remoteyeah, feeds.parse_python_org, feeds.parse_fossjobs,
                      feeds.parse_workwithindies, feeds.parse_cryptocurrencyjobs, feeds.parse_jobs4dz):
            self.assertEqual(len(parse(rss(""))), 1, parse.__name__)
        self.assertEqual(feeds.parse_4dayweek('{"data":[{"locations":null,"company":null}]}')[0]["location"], "")
        self.assertEqual(feeds.parse_4dayweek('{"data":null}'), [])
        self.assertEqual(feeds.parse_workingnomads('[{"tags":null,"location":null}]')[0]["location"], "")

    def test_remowork(self):
        body = "&lt;p&gt;&lt;b&gt;Where:&lt;/b&gt; Albania, Angola, Austria, Belgium, Chile, Algeria&lt;/p&gt;"
        j = feeds.parse_remowork(rss(title="Analyst at Large at Acme", description=body))[0]
        self.assertEqual((j["title"], j["company"]), ("Analyst at Large", "Acme"))
        self.assertIn("and 2 more", j["location"])
        self.assertEqual(fit(j), "open")

    def test_remoteyeah_and_rwfa(self):
        j = feeds.parse_remoteyeah(rss(title="Remote Dev at Acme", company="Acme", location="Worldwide", description="&lt;li&gt;Employments: Full-time&lt;/li&gt;"))[0]
        self.assertEqual((j["title"], j["location"], j["job_type"]), ("Dev", "Worldwide", "Full-time"))
        j = feeds.parse_rwfa(rss(title="Dev at Acme", author="Acme"))[0]
        self.assertEqual((j["title"], j["company"], j["location"]), ("Dev", "Acme", ""))

    def test_python_org(self):
        j = feeds.parse_python_org(rss(title="Senior Engineer, ActivePrime, Inc.", description="REMOTE, REMOTE\n&lt;p&gt;x"))[0]
        self.assertEqual((j["title"], j["company"], j["location"]), ("Senior Engineer", "ActivePrime, Inc.", "REMOTE"))

    def test_work_with_indies_places(self):
        for place, want in {"Anywhere": "open", "CET ±\xa03 hours": "unknown", "Riyadh or remote": "unknown", "United Kingdom": "closed"}.items():
            j = feeds.parse_workwithindies(rss(title=f"A is hiring a 3D Artist to work from {place}"))[0]
            self.assertEqual((j["title"], j["company"], fit(j)), ("3D Artist", "A", want), place)

    def test_cryptocurrency_jobs_places(self):
        def one(title, sentence):
            return fit(feeds.parse_cryptocurrencyjobs(rss(title=title, description="This is a full-time position that " + sentence))[0])
        free = "is 100% remote with no geographical restrictions."
        self.assertEqual(one("Dev at A", free), "open")
        self.assertEqual(one("Solutions Engineer (Americas) at A", free), "closed")
        self.assertEqual(one("Dev at A", "can be done remotely anywhere in Europe."), "closed")

    def test_jobs4dz(self):
        j = feeds.parse_jobs4dz(rss("<title>اعلان توظيف</title><category>الجزائر</category><category>مسابقات التوظيف</category>"
                                    "<description>&lt;p&gt;نص&lt;/p&gt;&lt;p&gt;The post &lt;a href='x'&gt;x&lt;/a&gt; appeared first&lt;/p&gt;</description>"))[0]
        self.assertEqual((j["location"], fit(j), j["description"]), ("الجزائر, Algeria", "open", "نص"))

    def test_we_work_remotely_links_match_across_lists(self):
        links = {sources.parse_wwr(rss(title="A: B", link=f"https://weworkremotely.com/remote-jobs/a?utm_campaign={c}"))[0]["url"] for c in "xy"}
        self.assertEqual(len(links), 1)


    def test_4dayweek_kind_of_work(self):
        j = feeds.parse_4dayweek('{"data":[{"title":"T","work_arrangement":"remote","schedule_type":"part_time","contract_type":"contract","company":{"name":"A","logo_url":"https://x.example/a.png"},'
                                 '"locations":[{"country":"France"}]}]}')[0]
        self.assertEqual((j["job_type"], j["logo"], j["location"]), ("part-time, contract", "https://x.example/a.png", "Remote, France"))
        self.assertEqual(sources.parse_remotive('{"jobs":[{"title":"T","candidate_required_location":"USA"},{"title":"U","candidate_required_location":"Worldwide"}]}')[0]["location"], "Remote, USA")

    def test_remote_first_jobs(self):
        a, b = feeds.parse_remotefirst('{"jobs":[{"title":"T","company_name":"A","url":"https://remotefirstjobs.com/1","locations":["United Kingdom"],"published_at":"2026-12-27T07:24:43"},{"title":"U","locations":null}]}')
        self.assertEqual((a["location"], a["posted"], fit(a), fit(b)), ("United Kingdom", "2026-12-27", "closed", "unknown"))

    def test_arbeitnow_gives_remote_jobs_only(self):
        raw = '{"data":[{"title":"A","remote":false,"location":"Berlin"},{"title":"B","remote":true,"location":"Berlin","job_types":["Part-time"],"created_at":1798440941}]}'
        j, = feeds.parse_arbeitnow(raw)
        self.assertEqual((j["title"], j["location"], j["job_type"], j["posted"]), ("B", "Remote, Berlin", "Part-time", "2026-12-28"))

    def test_internships_gives_open_remote_ones(self):
        row = {"title": "Intern", "company_name": "A", "url": "https://go.example/1", "locations": ["Remote", "United States"], "active": True, "is_visible": True}
        rows = [row, {**row, "active": False}, {**row, "is_visible": False}, {**row, "locations": ["New York, NY"]}]
        j, = feeds.parse_internships(json.dumps(rows))
        self.assertEqual((j["location"], j["job_type"]), ("Remote, United States", "Internship"))


class HackerNews(unittest.TestCase):
    def head(self, line):
        return feeds.hn_header(line + "<p>Body text")

    def test_who_and_what(self):
        self.assertEqual(self.head("Acme | Backend Engineer | REMOTE (global) | Full-time"), ("Acme", "Backend Engineer", "REMOTE (global)", "Full-time"))
        self.assertEqual(self.head("Full Stack Engineer | Ajax | NYC Onsite | $210K")[:3], ("Ajax", "Full Stack Engineer", "NYC Onsite"))
        self.assertEqual(self.head("Tether / Holepunch – Senior Node.js Engineer – 100% Remote Worldwide")[0], "Tether / Holepunch")

    def test_not_postings(self):
        for line in ("APPLICATIONS CLOSED", "Location: Abuja, Nigeria | Remote: yes", "SEEKING WORK | Remote (CET)",
                     "Hi there, I'm a developer looking for work", "Software Engineer — Remote — US Only"):
            self.assertIsNone(self.head(line), line)

    def test_places(self):
        cases = {"REMOTE (US)": "closed", "Remote (Europe)": "closed", "San Francisco, CA | ONSITE": "closed", "REMOTE (Worldwide: US / Europe)": "open",
                 "REMOTE (AMER or EMEA time zones)": "open", "REMOTE": "unknown", "REMOTE (CET ±2h)": "unknown", "Chicago, IL / Remote": "unknown"}
        for text, want in cases.items():
            place = self.head(f"Acme | Engineer | {text} | Full-time")[2]
            self.assertEqual(location_fit(place, PREFS, "Algeria"), want, f"{text} -> {place!r}")

    def test_reads_the_newest_thread_and_skips_replies(self):
        stories = json.dumps({"hits": [{"title": "Ask HN: Who wants to be hired?", "objectID": "8"}, {"title": "Ask HN: Who is hiring? (December 2026)", "objectID": "9"}]})
        comments = json.dumps({"nbPages": 1, "hits": [{"objectID": "1", "parent_id": 9, "comment_text": "A | Engineer | Remote"},
                                                      {"objectID": "2", "parent_id": 1, "comment_text": "A | Engineer | Remote"}, {"objectID": "3", "parent_id": 9, "comment_text": None}]})
        with mock.patch.object(feeds, "get", side_effect=[stories, comments]) as get:
            jobs = feeds.fetch_hn_hiring({})
        self.assertEqual([j["url"] for j in jobs], ["https://news.ycombinator.com/item?id=1"])
        self.assertIn("story_9", get.call_args[0][0])


class Pages(unittest.TestCase):
    """Company careers pages."""

    def test_addresses(self):
        for url, want in {
                "https://boards.greenhouse.io/embed/job_board?for=acme&b=1": ("greenhouse", "acme"), "https://job-boards.eu.greenhouse.io/acme": ("greenhouse", "acme"),
                "https://jobs.lever.co/acme.io/123": ("lever", "acme.io"), "https://jobs.eu.lever.co/acme/1": ("lever_eu", "acme"),
                "https://jobs.ashbyhq.com/Acme%20Labs": ("ashby", "Acme Labs"),
                "apply.workable.com/acme/j/300AE6C73D": ("workable", "acme"), "https://acme.workable.com": ("workable", "acme"),
                "https://acme.teamtailor.com/jobs/1-x": ("teamtailor", "acme"), "https://acme.na.teamtailor.com/jobs": ("teamtailor", "acme.na"),
                "https://acme-gmbh.jobs.personio.de/job/2?language=en": ("personio", "acme-gmbh.jobs.personio.de"),
                "https://acme.bamboohr.com/careers": ("bamboohr", "acme"), "https://acme.breezy.hr/p/1": ("breezy", "acme"),
                "https://acme.pinpointhq.com/": ("pinpoint", "acme"), "https://ats.rippling.com/en-GB/acme/jobs": ("rippling", "acme"),
                "https://acme.homerun.co/x": ("homerun", "acme")}.items():
            self.assertEqual(boards.read_board(url), want, url)

    def test_lookalikes(self):
        for url in ["https://evil.example/?x=apply.workable.com/foo", "https://apply.workable.com.evil.example/foo", "https://apply.workable.com@evil.example/foo",
                    "https://apply.workable.com/j/81B46579FE", "https://apply.workable.com/", "https://jobs.workable.com/company/x", "https://www.workable.com/",
                    "https://a.b.breezy.hr", "https://acme.breezy.hr.evil.example", "https://evil.example#acme.bamboohr.com", "https://a_b.teamtailor.com",
                    "https://app.teamtailor.com/", "https://jobs.personio.de/x", "https://jobs.ashbyhq.com/a%2F..%2Fb", "https://jobs.lever.co/..",
                    "https://ats.rippling.com/api/x", "https://jobs.smartrecruiters.com/Acme", "", None]:
            self.assertIsNone(boards.read_board(url), url)

    def test_workable_joins_one_entry_per_country(self):
        raw = json.dumps({"name": "Acme", "jobs": [{"shortcode": "X", "title": "Dev", "url": "https://apply.workable.com/j/X", "telecommuting": True,
                                                    "locations": [{"city": "", "country": c}]} for c in ("Kenya", "Algeria")] + [{"shortcode": "Y", "title": "B", "locations": None}]})
        a, b = boards.parse_workable(raw)
        self.assertEqual((a["location"], fit(a), b["location"]), ("Remote: Kenya; Algeria", "open", ""))

    def test_teamtailor(self):
        raw = ('<rss xmlns:tt="https://teamtailor.com/locations"><channel><title>A</title><item><title>T</title><link>https://a.teamtailor.com/jobs/1</link>'
               '<remoteStatus>hybrid</remoteStatus><tt:locations><tt:location><tt:name>EMEA</tt:name><tt:city>Paris</tt:city><tt:country>France</tt:country>'
               '</tt:location></tt:locations></item></channel></rss>')
        j = boards.parse_teamtailor(raw)[0]
        self.assertEqual((j["company"], j["location"], fit(j)), ("A", "EMEA, Paris, France", "open"))

    def test_teamtailor_reads_on_until_the_last_page(self):
        def page(*ids):
            return rss(*(f"<title>T</title><link>https://x/{i}</link>" for i in ids))
        with mock.patch.object(boards, "get", side_effect=[page(1, 2), page(3)]) as get:
            self.assertEqual(len(boards.fetch_teamtailor("a.teamtailor.com", size=2)), 3)
        self.assertIn("offset=2", get.call_args[0][0])

    def test_personio(self):
        def feed(body):
            return f"<workzag-jobs><position><id>1</id><name>T</name><office>Remote</office><jobDescriptions>{body}</jobDescriptions></position></workzag-jobs>"
        answers = [feed(""), feed("<jobDescription><name>Aufgaben</name><value>Netzwerk</value></jobDescription>")]
        with mock.patch.object(boards, "get", side_effect=answers):
            j = boards.fetch_personio("a.jobs.personio.de", "Acme")[0]
        self.assertEqual((j["url"], j["location"]), ("https://a.jobs.personio.de/job/1", "Remote"))
        self.assertIn("Netzwerk", j["description"])
        with self.assertRaises(ValueError):
            boards.parse_personio("<html></html>")

    def test_bamboohr_reads_descriptions_and_survives_a_missing_one(self):
        answers = [json.dumps({"result": [{"id": "1", "jobOpeningName": "On site", "locationType": "0", "location": {"city": "Oran"}}, {"id": "2", "jobOpeningName": "Dev", "locationType": "1"}]}),
                   json.dumps({"result": {"jobOpening": {"description": "<p>Hi</p>", "datePosted": "2026-12-01"}}}), OSError("down")]
        with mock.patch.object(boards, "get", side_effect=answers) as get:
            site, dev = boards.fetch_bamboohr("acme", "Acme")
        self.assertTrue(get.call_args_list[1][0][0].endswith("/2/detail"))  # remote jobs first
        self.assertEqual((dev["description"], dev["location"], dev["posted"]), ("Hi", "Remote", "2026-12-01"))
        self.assertEqual((site["description"], site["url"]), ("", "https://acme.bamboohr.com/careers/1"))

    def test_lever_keeps_every_place(self):
        j = boards.parse_lever(json.dumps([{"text": "T", "categories": {"location": "Poland", "allLocations": ["Poland", "Algeria"]}}]), "A")[0]
        self.assertEqual((j["location"], j["location_full"]), ("Poland", "Poland, Algeria"))

    def test_remote_flags_reach_the_location(self):
        j = boards.parse_lever(json.dumps([{"text": "T", "workplaceType": "remote", "categories": {"location": "Berlin"}}]), "A")[0]
        self.assertEqual((j["location"], j["location_full"]), ("Remote, Berlin", "Remote, Berlin"))
        for place, kind, want in (("London", "Remote", "Remote, London"), ("Remote - EMEA", "Remote", "Remote - EMEA"), ("London", "Hybrid", "London"), ("", "Remote", "Remote"), ("Anywhere", "Remote", "Anywhere")):
            j = boards.parse_ashby(json.dumps({"jobs": [{"title": "T", "location": place, "workplaceType": kind}]}), "A")[0]
            self.assertEqual(j["location"], want)

    def test_breezy_remote_is_not_a_promise(self):  # companies tick “no location restrictions” and then name a country in the text
        raw = json.dumps([{"name": "Dev", "url": "https://a.breezy.hr/p/1", "company": {"name": "A"}, "location": {"name": "Paris", "is_remote": True, "remote_details": {"value": "remote"}}}])
        self.assertEqual(boards.parse_breezy(raw)[0]["location"], "Remote")

    def test_pinpoint_respects_robots_and_joins_places(self):
        page = json.dumps({"data": [{"id": i, "title": "T", "url": "https://a.pinpointhq.com/1", "job": {"id": 5}, "location": {"name": n}} for i, n in enumerate(("Oslo", "Algiers"))]})
        with mock.patch.object(boards, "get", side_effect=["User-agent: *\nDisallow: /nothing", page]):
            self.assertEqual([j["location"] for j in boards.fetch_pinpoint("a", "A")], ["Oslo, Algiers"])
        with mock.patch.object(boards, "get", return_value="User-agent: *\nDisallow: /"), self.assertRaises(ValueError):
            boards.fetch_pinpoint("a", "A")

    def test_rippling(self):
        key = "0" * 8 + "-0000-0000-0000-" + "0" * 12
        rows = [{"uuid": key, "name": "Dev", "url": "https://ats.rippling.com/a/jobs/1", "workLocation": {"label": p}} for p in ("Remote (EMEA)", "Oslo")]
        with mock.patch.object(boards, "get", side_effect=[json.dumps(rows), json.dumps({"companyName": "Acme", "description": {"role": "<p>Hi</p>"}})]):
            j, = boards.fetch_rippling("a", "A")
        self.assertEqual((j["company"], j["location"], j["description"], fit(j)), ("Acme", "Remote (EMEA), Oslo", "Hi", "open"))

    def test_homerun(self):
        raw = ('<feed xmlns="http://www.w3.org/2005/Atom"><title>Acme</title><entry><title>Dev</title><link rel="alternate" href="https://acme.homerun.co/dev"/>'
               '<location><name>Remote</name></location></entry></feed>')
        j = boards.parse_homerun(raw)[0]
        self.assertEqual((j["company"], j["url"], j["location"]), ("Acme", "https://acme.homerun.co/dev", "Remote"))


if __name__ == "__main__":
    unittest.main()
