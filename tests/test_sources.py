"""Reading many job sources at once. Run with: python -m unittest discover tests"""
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import boards, companies, reader, sources  # noqa: E402
from app.db import Store  # noqa: E402

WANT = {"searches": [], "job_types": [], "country": "Algeria", "regions": ["Africa", "EMEA"], "boards": []}


def gh(*places):
    return json.dumps({"jobs": [{"title": f"Job {i}", "absolute_url": f"https://job-boards.greenhouse.io/x/jobs/{i}", "location": {"name": p}} for i, p in enumerate(places)]})


class ReadAll(unittest.TestCase):
    def test_every_source_reports_even_when_some_break(self):
        def broken():
            raise OSError("down")
        got = {name: (found, error) for name, found, error in sources.read_all([("a", broken), ("b", lambda: [1]), ("c", lambda: [])])}
        self.assertEqual(got["b"], ([1], ""))
        self.assertEqual(got["c"], ([], ""))
        self.assertEqual(got["a"], ([], "OSError: down"))

    def test_runs_side_by_side(self):
        both = threading.Barrier(2, timeout=5)  # each waits for the other, so one at a time would time out
        self.assertEqual([e for _, _, e in sources.read_all([("a", lambda: both.wait() and [] or []), ("b", lambda: both.wait() and [] or [])])], ["", ""])

    def test_nothing_to_read(self):
        self.assertEqual(list(sources.read_all([])), [])


class Companies(unittest.TestCase):
    LIST = {"version": 1, "made_at": "2026-12-29T03:00:00Z", "companies": [{"name": n, "url": f"https://job-boards.greenhouse.io/{n.lower()}", "jobs": 1, "places": []} for n in ("One", "Two")]}

    def read(self, answer, **want):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        store = Store(temp.name)
        try:
            with mock.patch.object(companies, "download", return_value=json.dumps(self.LIST).encode()), mock.patch.object(boards, "get", side_effect=answer):
                return sources.fetch_companies({**WANT, "store": store, **want})
        finally:
            store.con.close()

    def test_keeps_remote_jobs_from_anywhere_and_local_jobs_near_you(self):
        jobs = self.read(lambda url: gh("Worldwide", "Remote, United States", "Remote", "Home based - EMEA", "Office in Berlin", "Algiers, Algeria"))
        self.assertEqual([j["location"] for j in jobs if j["company"] == "One"],
                         ["Worldwide", "Remote, United States", "Remote", "Home based - EMEA", "Algiers, Algeria"])

    def test_can_leave_out_remote_jobs_limited_to_other_places(self):
        jobs = self.read(lambda url: gh("Worldwide", "Remote, United States", "Remote"), elsewhere=False)
        self.assertEqual([j["location"] for j in jobs if j["company"] == "One"], ["Worldwide", "Remote"])

    def test_one_company_down(self):
        def answer(url):
            if "/one/" in url:
                raise OSError("down")
            return gh("Worldwide")
        jobs = self.read(answer)
        self.assertEqual([j["company"] for j in jobs], ["Two"])
        self.assertIn("One", jobs.note)

    def test_all_down_is_a_failure(self):
        with self.assertRaises(OSError):
            self.read(OSError("down"))

    def test_skips_boards_you_added_yourself(self):
        jobs = self.read(lambda url: gh("Worldwide"), boards=["https://boards.greenhouse.io/one/jobs/5"])
        self.assertEqual([j["company"] for j in jobs], ["Two"])


class Himalayas(unittest.TestCase):
    def test_searches_everywhere_as_well_as_your_country(self):
        with mock.patch.object(sources, "get", return_value='{"jobs": []}') as get, mock.patch.object(reader.time, "sleep"):
            sources.fetch_himalayas({"searches": ["iot"], "country": "Algeria"})
        asked = [c[0][0] for c in get.call_args_list]
        self.assertEqual(["country=" in u for u in asked], [False, True])
        with mock.patch.object(sources, "get", return_value='{"jobs": []}') as get, mock.patch.object(reader.time, "sleep"):
            sources.fetch_himalayas({"searches": ["iot"], "country": "Algeria", "elsewhere": False})
        self.assertEqual(get.call_count, 1)


class Boards(unittest.TestCase):
    def test_only_the_real_host_counts(self):
        for url in ("https://evil.example/?x=jobs.lever.co/foo", "https://jobs.lever.co.evil.example/foo", "https://evil.example/boards.greenhouse.io/foo", "ftp://jobs.lever.co/foo", "javascript:jobs.lever.co/foo"):
            self.assertIsNone(sources.read_board(url), url)
        self.assertEqual(sources.read_board("jobs.lever.co/foo"), ("lever", "foo"))
        self.assertEqual(sources.read_board("http://www.boards.greenhouse.io/foo?x=1"), ("greenhouse", "foo"))


class Logos(unittest.TestCase):
    def test_from_feeds(self):
        logo = "https://cdn.example/a.png"
        one = lambda **k: json.dumps({"jobs": [k]})
        rss = f'<rss xmlns:media="http://search.yahoo.com/mrss"><channel><item><title>A: B</title><media:content url="{logo}" type="image/png"/></item></channel></rss>'
        for jobs in (sources.parse_himalayas(one(companyLogo=logo)), sources.parse_jobicy(one(companyLogo=logo)), sources.parse_remotive(one(company_logo=logo)),
                     sources.parse_remoteok(json.dumps([{"position": "A", "company_logo": "", "logo": logo}])), sources.parse_wwr(rss)):
            self.assertEqual(jobs[0]["logo"], logo)

    def test_only_https(self):
        for bad in (None, "", "http://a.example/x.png", "javascript:alert(1)", "data:image/svg+xml,x"):
            self.assertEqual(sources.job("S", "T", "C", "https://x.example", logo=bad)["logo"], "")


class Get(unittest.TestCase):
    def test_same_site_is_not_hurried(self):
        clock, naps = [100.0], []

        def nap(s):
            naps.append(round(s, 3))
            clock[0] += s
        with mock.patch.object(reader.time, "monotonic", lambda: clock[0]), mock.patch.object(reader.time, "sleep", nap), \
                mock.patch.object(reader, "_read", return_value="x"), mock.patch.dict(reader._turns, clear=True):
            for url in ("https://a.example/1", "https://b.example/1", "https://a.example/2"):
                reader.get(url)
        self.assertEqual(naps, [reader.GAP])

    def test_https_only(self):
        with self.assertRaises(ValueError):
            reader.get("http://a.example")


if __name__ == "__main__":
    unittest.main()
