"""The tool that keeps the company database. No request leaves this computer: every address is answered from a dict."""
import contextlib
import io
import json
import sys
import tempfile
import time
import unittest
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError, URLError

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import boards, reader, sources  # noqa: E402
from tools import find_companies as tool  # noqa: E402

TODAY = date(2026, 12, 29)
TEXT = " ".join(f"word{i}" for i in range(60))


def ago(days):
    return (TODAY - timedelta(days=days)).isoformat()


def feed_job(company="Acme", title="Support Lead", url="https://board.example/1", text=TEXT):
    return reader.job("Board", title, company, url, "Worldwide", description=text)


def lever(*places, title="Support Lead", text=TEXT):
    return json.dumps([{"text": title, "hostedUrl": f"https://jobs.lever.co/x/0a1b2c3d-0000-4000-8000-{i:012}", "categories": {"location": p}, "description": text} for i, p in enumerate(places)])


def entry(name, url=None, jobs=2, **more):
    return {"name": name, "url": url or f"https://jobs.lever.co/{name.lower()}", "jobs": jobs, "places": ["Remote"], **more}


def lever_url(slug):
    return f"https://api.lever.co/v0/postings/{slug}?mode=json"


class Case(unittest.TestCase):
    def setUp(self):
        self.answers, self.asked, self.jobs = {}, [], []
        feeds = {"one": ("One", lambda want: list(self.jobs)), "companies": ("Companies", lambda want: self.fail("the companies entry was read"))}
        for p in (mock.patch.object(reader, "_read", self.read), mock.patch.object(reader, "GAP", 0), mock.patch.dict(sources.FEEDS, feeds, clear=True)):
            p.start()
            self.addCleanup(p.stop)

    def read(self, url):
        self.asked.append(url)
        answer = self.answers.get(url, 404)
        if isinstance(answer, int):
            raise HTTPError(url, answer, "", {}, None)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def run_once(self, known=(), looked=None, day=TODAY, minutes=1):
        old = {"companies": {tool.key_of(c["url"]): c for c in known}, "looked": looked or {}}
        self.notes = []
        out, self.looked = tool.update(old, minutes, day, self.notes)
        return {c["name"]: c for c in out.values()}


class Finding(Case):
    def test_a_linked_page_is_read_and_described(self):
        self.jobs = [feed_job(url="https://jobs.lever.co/acme/123")]
        self.answers[lever_url("acme")] = lever("Remote, EMEA", "Remote, EMEA", "Worldwide", "Paris")
        self.assertEqual(self.run_once(), {"Acme": {"name": "Acme", "url": "https://jobs.lever.co/acme", "jobs": 3, "places": ["Remote, EMEA", "Worldwide"], "tried": "2026-12-29"}})

    def test_a_linked_page_without_remote_jobs_is_left_out_and_remembered(self):
        self.jobs = [feed_job(url="https://jobs.lever.co/acme/123")]
        self.answers[lever_url("acme")] = lever("Paris")
        self.assertEqual(self.run_once(), {})
        self.assertIn("https://jobs.lever.co/acme", self.looked)
        self.asked.clear()
        self.run_once(looked=self.looked, day=TODAY + timedelta(days=1))
        self.assertNotIn(lever_url("acme"), self.asked)
        self.run_once(looked=self.looked, day=TODAY + timedelta(days=tool.AGAIN))
        self.assertIn(lever_url("acme"), self.asked)

    def test_a_page_named_in_another_company_s_text_keeps_its_own_name(self):
        self.jobs = [feed_job("Recruiters", text="Our client: https://jobs.lever.co/tiny-shop")]
        self.answers[lever_url("tiny-shop")] = lever("Remote")
        self.assertEqual(list(self.run_once()), ["Tiny Shop"])

    def test_a_name_is_looked_up_and_needs_a_job_in_common(self):
        self.jobs = [feed_job("Acme Inc"), feed_job("Other Firm", url="https://board.example/2")]
        self.answers[lever_url("acme")] = lever("Remote")
        self.answers[lever_url("otherfirm")] = lever("Remote", title="Chef")  # a namesake
        self.assertEqual(list(self.run_once()), ["Acme Inc"])
        self.assertEqual(set(self.looked), {"acme inc", "other firm"})

    def test_a_namesake_with_the_same_title_and_another_text(self):
        self.jobs = [feed_job("Acme")]
        self.answers[lever_url("acme")] = lever("Remote", text=" ".join(f"other{i}" for i in range(60)))
        self.assertEqual(self.run_once(), {})

    def test_names_looked_up_lately_and_known_ones_are_not_asked_again(self):
        self.jobs = [feed_job("Acme"), feed_job("Beta")]
        self.answers[lever_url("beta")] = lever("Remote")
        self.run_once([entry("Beta")], {"acme": ago(3)})
        self.assertEqual(self.asked, [lever_url("beta")])
        self.assertEqual(self.looked, {"acme": ago(3)})

    def test_a_site_that_has_had_enough_is_left_alone(self):
        self.jobs = [feed_job(f"Company {i}", url=f"https://board.example/{i}") for i in range(20)]
        for i in range(20):
            self.answers[lever_url(f"company{i}")] = 429
        self.run_once()
        self.assertEqual(sum("lever" in u for u in self.asked), 1)
        self.assertEqual(len(self.looked), 20)  # the other sites did answer

    def test_nothing_counts_as_looked_up_when_no_site_answers(self):
        self.jobs = [feed_job(f"Company {i}", url=f"https://board.example/{i}") for i in range(9)]
        with mock.patch.object(reader, "_read", side_effect=URLError("down")):
            self.run_once()
        self.assertEqual(self.looked, {})

    def test_a_job_site_that_fails_is_only_a_note(self):
        with mock.patch.dict(sources.FEEDS, {"bad": ("Bad", mock.Mock(side_effect=OSError("down")))}):
            self.answers[lever_url("beta")] = lever("Remote")
            self.assertEqual(list(self.run_once([entry("Beta")])), ["Beta"])
        self.assertTrue(any(n.startswith("No answer from Bad") for n in self.notes))

    def test_the_searches_cover_all_remote_ok_lists_and_fit_in_one_go(self):
        self.assertEqual({t for w in tool.WANTS for t in sources.tags(w)}, set(sources.TAGS.values()))
        self.assertTrue(all(len(w["searches"]) <= 15 and not w["country"] for w in tool.WANTS))


class Keeping(Case):
    def test_numbers_are_renewed_and_the_name_stays(self):
        self.answers["https://boards-api.greenhouse.io/v1/boards/gp/jobs"] = json.dumps({"jobs": [
            {"title": "A", "company_name": "Globalization Partners", "absolute_url": "https://x.example/1", "location": {"name": "Remote"}}]})
        out = self.run_once([entry("G-P", "https://job-boards.greenhouse.io/gp", 9, idle=ago(5), gone=[ago(2), 2])])
        self.assertEqual(out, {"G-P": {"name": "G-P", "url": "https://job-boards.greenhouse.io/gp", "jobs": 1, "places": ["Remote"], "tried": "2026-12-29"}})

    def test_a_page_that_is_really_gone_is_dropped_after_several_runs(self):
        self.answers[lever_url("beta")] = lever("Remote")
        known = [entry("Beta"), entry("Acme")]
        for n in range(tool.GONE_RUNS):
            self.assertEqual([c["name"] for c in known], ["Beta", "Acme"])
            known = list(self.run_once(known, day=TODAY + timedelta(days=n)).values())
        self.assertEqual([c["name"] for c in known], ["Beta"])

    def test_many_runs_on_one_day_drop_nothing(self):
        self.answers[lever_url("beta")] = lever("Remote")
        known = [entry("Beta"), entry("Acme")]
        for _ in range(tool.GONE_RUNS + 2):
            known = list(self.run_once(known).values())
        self.assertEqual(len(known), 2)

    def test_trouble_never_drops_a_page(self):
        for answer in (500, 403, 429, TimeoutError("slow"), URLError("down"), "<html>", "{}", "null"):
            self.answers = {lever_url("acme"): answer, lever_url("beta"): lever("Remote")}
            old = entry("Acme", idle=ago(20), gone=[ago(9), 9])
            out = self.run_once([dict(old), entry("Beta")])
            if answer == "{}":  # an empty answer is a page without jobs
                self.assertEqual(out["Acme"]["jobs"], 0)
            else:
                self.assertEqual(out["Acme"], {**old, "tried": "2026-12-29"}, answer)

    def test_a_whole_site_answering_404_drops_nothing(self):
        known = [entry(n, gone=[ago(9), 9]) for n in ("Acme", "Beta", "Gamma", "Delta")]
        self.answers[lever_url("beta")] = lever("Remote")
        self.assertEqual(len(self.run_once(known)), 4)

    def test_a_whole_site_without_jobs_changes_nothing(self):
        known = [entry(n, idle=ago(90)) for n in ("Acme", "Beta", "Gamma")]
        self.answers = {lever_url(n): "[]" for n in ("acme", "beta", "gamma")}
        self.assertEqual({c["jobs"] for c in self.run_once(known).values()}, {2})

    def test_no_remote_job_for_some_weeks(self):
        self.answers = {lever_url("acme"): lever("Paris"), lever_url("beta"): lever("Paris"), lever_url("gamma"): lever("Remote")}
        out = self.run_once([entry("Acme", idle=ago(tool.IDLE_DAYS)), entry("Beta"), entry("Gamma", idle=ago(99))])
        self.assertEqual(sorted(out), ["Beta", "Gamma"])
        self.assertEqual((out["Beta"]["jobs"], out["Beta"]["places"], out["Beta"]["idle"]), (0, [], "2026-12-29"))
        self.assertNotIn("idle", out["Gamma"])

    def test_without_time_everything_stays(self):
        known = [entry("Acme"), entry("Beta")]
        self.jobs = [feed_job("Gamma")]
        out = self.run_once(known, minutes=0)
        self.assertEqual((list(out.values()), self.asked), (known, []))

    def test_longest_unread_first(self):
        known = [entry("Acme", tried=ago(1)), entry("Beta", tried=ago(3)), entry("Gamma")]
        with mock.patch.object(tool, "WORKERS", 1), mock.patch.object(tool, "until", lambda end, plan, workers=1, real=tool.until: real(end, plan, 1)):
            self.run_once(known)
        self.assertEqual(self.asked, [lever_url("gamma"), lever_url("beta"), lever_url("acme")])


class Small(unittest.TestCase):
    def test_a_slow_answer_is_not_waited_for(self):
        start = time.monotonic()
        with mock.patch.object(tool, "GRACE", 0.1):
            got = list(tool.until(start + 0.2, [("slow", lambda: time.sleep(20)), ("quick", lambda: [1])]))
        self.assertEqual(got, [("quick", [1], "")])
        self.assertLess(time.monotonic() - start, 5)

    def test_places_are_few_short_and_the_commonest(self):
        jobs = [reader.job("x", "T", "c", "u", "Remote, " + p) for p in ["Common"] * 2 + [f"P{i:02}" for i in range(20)] + ["Z" * 200] * 3]
        there = tool.what_is_there(jobs)
        self.assertEqual((there["jobs"], len(there["places"])), (25, 12))
        self.assertIn("Remote, Common", there["places"])
        self.assertEqual(max(map(len, there["places"])), 80)

    def test_sites_take_turns(self):
        self.assertEqual(tool.mixed(["a1", "a2", "a3", "b1", "c1", "c2"], lambda x: x[0]), ["a1", "b1", "c1", "a2", "c2", "a3"])

    def test_every_kind_of_page_has_an_address_that_reads_back(self):
        for kind in boards.BOARDS:
            slug = "acme.jobs.personio.de" if kind == "personio" else "acme"
            self.assertEqual(boards.read_board(tool.address(kind, slug)), (kind, slug))


class Files(Case):
    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.out, self.known = Path(folder.name) / "companies.json", Path(folder.name) / "known.json"

    def main(self, known=None):
        args = [str(self.out), "--minutes", "1"]
        if known is not None:
            self.known.write_text(known if isinstance(known, str) else json.dumps(known), encoding="utf-8")
            args += ["--known", str(self.known)]
        self.said = io.StringIO()
        with contextlib.redirect_stdout(self.said), contextlib.redirect_stderr(self.said):
            return tool.main(args)

    def test_a_first_run_then_a_second_one(self):
        self.jobs = [feed_job(url="https://jobs.lever.co/acme/123"), feed_job("Nobody", url="https://board.example/3"), feed_job("beta", url="https://jobs.lever.co/beta/1")]
        self.answers = {lever_url("acme"): lever("Remote"), lever_url("beta"): lever("Remote")}
        self.assertEqual(self.main(), 0)
        first = json.loads(self.out.read_text(encoding="utf-8"))
        self.assertEqual((first["version"], [c["name"] for c in first["companies"]], sum(first["looked"].values(), [])), (1, ["Acme", "beta"], ["nobody"]))
        self.assertRegex(first["made_at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.assertEqual(self.main(first), 0)
        second = json.loads(self.out.read_text(encoding="utf-8"))
        self.assertEqual({**second, "made_at": ""}, {**first, "made_at": ""})
        self.assertEqual(Counter(self.asked)[lever_url("nobody")], 1)

    def test_an_empty_or_much_smaller_copy_is_refused(self):
        self.out.write_text("old", encoding="utf-8")
        self.assertEqual(self.main(), 1)
        names = ["A1x", "B1x", "C1x", "D1x", "E1x"]
        self.answers = {lever_url(n.lower()): lever("Remote" if n < "C" else "Paris") for n in names}
        self.assertEqual(self.main({"version": 1, "companies": [entry(n, idle="2020-01-01") for n in names]}), 1)
        self.assertEqual(self.out.read_text(encoding="utf-8"), "old")
        self.assertIn("Nothing written", self.said.getvalue())

    def test_a_broken_last_copy_is_a_fresh_start(self):
        self.jobs = [feed_job(url="https://jobs.lever.co/acme/123")]
        self.answers = {lever_url("acme"): lever("Remote")}
        for broken in ("", "[]", '{"version": 2, "companies": []}', '{"version": 1, "companies": [1, {"url": "https://evil.example", "name": "x"}, {}]}'):
            self.assertEqual(self.main(broken), 0, broken)
            self.assertIn("starts from nothing", self.said.getvalue())

    def test_strange_counters_do_no_harm(self):
        self.answers = {lever_url("beta"): lever("Remote"), lever_url("gamma"): lever("Paris")}
        known = {"version": 1, "looked": {"x": ["a"], "2026-01-01": 5}, "companies": [entry("Acme", gone="yes"), entry("Beta", jobs="many"), entry("Gamma", idle=7, tried=3)]}
        self.assertEqual(self.main(known), 0)


if __name__ == "__main__":
    unittest.main()
