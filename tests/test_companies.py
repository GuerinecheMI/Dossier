"""The companies Dossier reads jobs from. No request leaves this computer."""
import json
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError, URLError

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import boards, companies, sources  # noqa: E402
from app.db import Store, now  # noqa: E402

WANT = {"country": "Algeria", "regions": ["Africa", "EMEA"], "boards": []}


def job(company="Acme", url="https://board.example/1", form="", description=""):
    return {"company": company, "url": url, "form": form, "description": description}


class PagesIn(unittest.TestCase):
    def pages(self, *jobs):
        return companies.pages_in(jobs)

    def test_from_the_link_the_form_and_the_text(self):
        self.assertEqual(self.pages(job("A", url="https://jobs.lever.co/a/123"), job("B", form="https://jobs.ashbyhq.com/b/9/application"),
                                    job("C", description="Apply at https://job-boards.greenhouse.io/c/jobs/5.")),
                         {"https://jobs.lever.co/a": "A", "https://jobs.ashbyhq.com/b": "B", "https://job-boards.greenhouse.io/c": "C"})

    def test_a_greenhouse_form_names_its_company_in_the_query(self):
        self.assertEqual(self.pages(job(form="https://job-boards.greenhouse.io/embed/job_app?for=acme&token=5")), {"https://job-boards.greenhouse.io/acme": "Acme"})

    def test_one_page_for_each_company_whatever_the_spelling(self):
        self.assertEqual(self.pages(job(url="https://jobs.lever.co/Acme/1"), job(url="https://jobs.lever.co/acme/2")), {"https://jobs.lever.co/Acme": "Acme"})

    def test_the_end_of_a_sentence_is_not_part_of_the_address(self):
        self.assertEqual(self.pages(job(description="See https://jobs.lever.co/acme.")), {"https://jobs.lever.co/acme": "Acme"})

    def test_other_links_and_missing_fields(self):
        self.assertEqual(self.pages(job(description="https://evil.example/?x=jobs.lever.co/foo"), {"company": None, "url": None}), {})


def entry(name="Acme", url="https://jobs.lever.co/acme", jobs=3, places=("Worldwide",), **more):
    return {"name": name, "url": url, "jobs": jobs, "places": list(places), **more}


def listed(*entries, **more):
    return json.dumps({"version": 1, "made_at": "2026-12-29T03:00:00Z", "companies": list(entries or [entry()]), **more}).encode()


def lever(*slugs, places=("Worldwide",)):
    return listed(*(entry(s.title(), f"https://jobs.lever.co/{s}", places=places) for s in slugs))


class Check(unittest.TestCase):
    def test_a_good_file(self):
        got = companies.check(listed(entry(new_key=1), also_new=[]))
        self.assertEqual(got, {"made_at": "2026-12-29T03:00:00Z", "companies": [entry()]})

    def test_a_bad_file_is_refused_whole(self):
        bad = [b"", b"<html>", b"[]", b"null", b"\xff", b"[" * 100000, listed(version=2), listed(version="1"), listed(version=True), listed(made_at="soon"), listed(made_at=None), listed(companies={}),
               listed(companies=[]), listed("acme"), listed(entry(name=5)), listed(entry(url=None)), listed(entry(jobs="3")), listed(entry(jobs=True)), listed(entry(jobs=-1)),
               listed({**entry(), "places": "Worldwide"}), listed({**entry(), "places": [1]}), b" " * (companies.LARGEST + 1)]
        for raw in bad:
            with self.assertRaises(ValueError, msg=raw[:120]):
                companies.check(raw)

    def test_only_pages_dossier_can_read_and_each_once(self):
        got = companies.check(listed(entry(), entry("Evil", "https://evil.example/?x=jobs.lever.co/foo"), entry("Plain", "http://jobs.lever.co/plain"), entry("Again", "https://jobs.lever.co/ACME?x=1"),
                                     entry("Tracked", "https://jobs.ashbyhq.com/b/9?utm_source=x")))
        self.assertEqual([c["url"] for c in got["companies"]], ["https://jobs.lever.co/acme", "https://jobs.ashbyhq.com/b"])
        with self.assertRaises(ValueError):
            companies.check(listed(entry(url="https://evil.example/")))

    def test_texts_are_plain_and_short(self):
        got = companies.check(listed(entry("<b>Ac\u202eme</b>\n Inc" + "x" * 300, places=["y" * 300] * 40)))["companies"][0]
        self.assertTrue(got["name"].startswith("Acme Inc"), got["name"])
        self.assertLessEqual(len(got["name"]), 100)
        self.assertEqual(got["places"], ["y" * 80])

    def test_the_download_never_leaves_github(self):
        guard, req = companies._OnGitHub(), urllib.request.Request(companies.URL)
        for url in ("http://github.com/x", "https://evil.example/x", "https://githubusercontent.com.evil.example/x", "file:///etc/passwd"):
            with self.assertRaises(URLError, msg=url):
                guard.redirect_request(req, None, 302, "Found", {}, url)
        self.assertTrue(guard.redirect_request(req, None, 302, "Found", {}, "https://release-assets.githubusercontent.com/x?y=1"))


class WithStore(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = temp.name
        self.store = Store(temp.name)
        self.addCleanup(lambda: self.store.con.close())
        quiet = mock.patch("builtins.print")
        quiet.start()
        self.addCleanup(quiet.stop)

    def pull(self, answer):
        with mock.patch.object(companies, "download", side_effect=answer if callable(answer) or isinstance(answer, Exception) else [answer]) as asked:
            self.held = companies.refresh(self.store)
        return asked.call_count

    def age(self, at="2020-01-01T00:00:00Z"):
        self.store.put("companies", {**self.store.get("companies"), "at": at})

    def add(self, *jobs, score=0):
        """Jobs as the database holds them."""
        out = []
        for j in jobs:
            n = self.store.rows("SELECT COUNT(*) n FROM jobs")[0]["n"]
            out.append(self.store.run("INSERT INTO jobs (key,twin,title,company,url,form,description,score,created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                                      (f"{n}-{time.monotonic_ns()}", str(n), "Job", j["company"], j["url"], j["form"], j["description"], score, now())).lastrowid)
        return out

    def known(self):
        return {p["url"]: p["name"] for p in companies.known(self.store) if p["learned"]}

    def search(self, answer=lambda url: "[]", download=URLError("offline"), **want):
        """The pages one search reads, and its jobs."""
        seen = []

        def get(url):
            seen.append(url.split("/")[-1].split("?")[0])
            if isinstance(answer, Exception):
                raise answer
            return answer(url)
        with mock.patch.object(boards, "get", side_effect=get), mock.patch.object(companies, "download", side_effect=download if callable(download) or isinstance(download, Exception) else [download]):
            found = sources.fetch_companies({**WANT, "store": self.store, **want})
        return seen, found


class Pulling(WithStore):
    def test_once_a_day(self):
        self.assertEqual(self.pull(listed()), 1)
        self.assertTrue(self.held)
        self.assertEqual(self.store.get("companies")["companies"], [entry()])
        self.assertEqual(self.pull(listed()), 0)
        for at in ("2020-01-01T00:00:00Z", "2999-01-01T00:00:00Z", None):  # the last one is a clock that was wrong
            self.age(at)
            self.assertEqual(self.pull(listed(entry("New"))), 1, at)
        self.assertEqual(self.store.get("companies")["companies"][0]["name"], "New")

    def test_the_last_good_copy_stays(self):
        self.pull(listed())
        self.age()
        for answer in (URLError("offline"), b"<html>sign in</html>", listed(version=2), MemoryError()):
            self.assertEqual(self.pull(answer), 1)
            self.assertTrue(self.held)
            self.assertEqual(self.store.get("companies")["companies"], [entry()])

    def test_a_slow_answer_is_not_waited_for_but_kept(self):
        gate = threading.Event()

        def slow():
            gate.wait(10)
            return listed()
        with mock.patch.object(companies, "PATIENCE", (0.05, 0.05)):
            start = time.monotonic()
            self.pull(slow)
        self.assertLess(time.monotonic() - start, 3)
        self.assertFalse(self.held)
        gate.set()
        for _ in range(100):
            if self.store.get("companies"):
                break
            time.sleep(0.02)
        self.assertEqual(self.store.get("companies")["companies"], [entry()])


class Learning(WithStore):
    def test_pages_outlive_their_jobs(self):
        self.add(job("Acme", url="https://jobs.lever.co/acme/1"), job("Beta", description="Apply: https://jobs.ashbyhq.com/beta/2"))
        companies.learn(self.store)
        self.store.run("UPDATE jobs SET created_at='2020-01-01'")
        self.store.drop_stale()
        self.assertEqual(self.store.rows("SELECT * FROM jobs"), [])
        companies.learn(self.store)
        self.assertEqual(self.known(), {"https://jobs.lever.co/acme": "Acme", "https://jobs.ashbyhq.com/beta": "Beta"})
        self.add(job("Gamma", description="https://jobs.lever.co/gamma"))  # numbered from 1 again
        companies.learn(self.store)
        self.assertIn("https://jobs.lever.co/gamma", self.known())

    def test_a_form_found_later(self):
        jid = self.add(job("Acme"))[0]
        companies.learn(self.store)
        self.assertEqual(self.known(), {})
        self.store.run("UPDATE jobs SET form='https://jobs.lever.co/acme/1/apply' WHERE id=?", (jid,))
        companies.learn(self.store)
        self.assertEqual(self.known(), {"https://jobs.lever.co/acme": "Acme"})

    def test_a_page_named_in_a_text_may_be_another_company_s(self):
        self.add(job("Acme", description="Our partner: https://jobs.lever.co/other-firm"))
        companies.learn(self.store)
        self.assertEqual(self.known(), {"https://jobs.lever.co/other-firm": "Other Firm"})

    def test_an_older_database_opens_and_learns_from_what_it_holds(self):
        self.add(job("Acme", url="https://jobs.lever.co/acme/1"))
        self.store.run("DROP TABLE pages")
        self.store.con.close()
        self.store = Store(self.folder)
        companies.learn(self.store)
        self.assertEqual(self.known(), {"https://jobs.lever.co/acme": "Acme"})

    def test_backup_restore_and_wipe(self):
        self.pull(listed(entry("Beta", "https://jobs.lever.co/beta")))
        self.add(job("Acme", url="https://jobs.lever.co/acme/1"))
        companies.learn(self.store)
        backup = self.store.dump()
        self.assertNotIn("lever.co/beta", json.dumps(backup))
        self.assertEqual({r["name"] for r in backup["tables"]["store"]} & {"companies", "pages_upto"}, set())
        backup["tables"]["store"] += [{"name": "companies", "value": '"planted"'}, {"name": "pages_upto", "value": "99"}]
        backup["tables"]["jobs"][0]["description"] = "https://jobs.lever.co/zeta"
        self.store.load(backup)
        companies.learn(self.store)  # reads the restored jobs, which may be other ones
        self.assertEqual({p["name"] for p in companies.known(self.store)}, {"Acme", "Beta", "Zeta"})
        companies.greenhouse(self.store)
        self.store.wipe()
        self.assertEqual((companies.known(self.store), companies.greenhouse(self.store), self.store.rows("SELECT * FROM pages")), ([], [], []))
        self.assertNotIn(b"lever.co/acme", self.store.path.read_bytes())
        self.assertEqual(self.search(download=lever("beta"))[0], ["beta"])


class Choosing(WithStore):
    def test_a_first_run_uses_the_download_at_once(self):
        seen, found = self.search(lambda url: json.dumps([{"text": "Job", "hostedUrl": "https://jobs.lever.co/acme/1", "categories": {"location": "Worldwide"}}]), lever("acme"))
        self.assertEqual((seen, [j["company"] for j in found], found.note), (["acme"], ["Acme"], ""))

    def test_without_github_it_says_so_and_does_not_fail(self):
        seen, found = self.search()
        self.assertEqual((seen, found), ([], []))
        self.assertIn("GitHub", found.note)
        self.add(job("Acme", url="https://jobs.lever.co/acme/1"))
        companies.learn(self.store)
        seen, found = self.search()
        self.assertEqual(seen, ["acme"])
        self.assertIn("GitHub", found.note)
        self.assertIn("GitHub", self.search(OSError("down"))[1].note)

    def test_own_downloaded_and_learned_without_repeats(self):
        self.add(job("Acme", url="https://jobs.lever.co/ACME/1"), job("New", url="https://jobs.lever.co/new/1"))
        companies.learn(self.store)
        seen, _ = self.search(download=lever("acme", "mine", "other"), boards=["https://jobs.lever.co/Mine"])
        self.assertEqual(sorted(seen), ["acme", "new", "other"])

    def test_the_practice_copy_asks_nobody(self):
        self.add(job("Acme", url="https://jobs.lever.co/acme/1"))
        companies.learn(self.store)
        with mock.patch.object(companies, "refresh") as asked:
            seen, found = self.search(practice=True)
        self.assertEqual((seen, found, asked.called), ([], [], False))
        self.assertTrue(found.note)

    def test_best_suited_first_and_everybody_gets_a_turn(self):
        far = [entry(f"F{i}", f"https://jobs.lever.co/far{i}", 99, ["Remote, United States"]) for i in range(20)]
        near = [entry(f"N{i}", f"https://jobs.lever.co/near{i}", 1, ["Remote, Germany", "Remote, EMEA"]) for i in range(3)]
        self.add(job("Good", url="https://jobs.lever.co/good/1"), score=80)
        self.add(job("Weak", url="https://jobs.lever.co/weak/1"), score=10)
        companies.learn(self.store)
        with mock.patch.object(companies, "MOST", 8), mock.patch.object(companies, "TURNS", 4):
            rounds = [self.search(download=listed(*far, *near))[0] for _ in range(6)]
        for seen in rounds:
            self.assertEqual(len(seen), 8)
            self.assertLessEqual({"good", "near0", "near1", "near2"}, set(seen))
        self.assertEqual({s for r in rounds for s in r}, {"good", "weak", *(f"far{i}" for i in range(20)), *(f"near{i}" for i in range(3))})

    def test_many_well_suited_pages_leave_room_for_turns(self):
        names = [f"near{i}" for i in range(20)]
        with mock.patch.object(companies, "MOST", 8), mock.patch.object(companies, "TURNS", 4):
            rounds = [self.search(download=lever(*names))[0] for _ in range(4)]
        self.assertEqual({s for r in rounds for s in r}, set(names))

    def test_a_page_that_is_gone_is_forgotten_but_a_silent_one_is_not(self):
        self.add(*(job(n.title(), url=f"https://jobs.lever.co/{n}/1") for n in ("gone", "slow", "fine")))
        companies.learn(self.store)

        def answer(url, dead=HTTPError("u", 404, "Not Found", {}, None)):
            if "/gone" in url:
                raise dead
            if "/slow" in url:
                raise TimeoutError("slow")
            return "[]"
        for n in range(companies.GONE):
            self.assertIn("gone", self.search(answer)[0], n)
            companies.learn(self.store)  # the job that led there is still in the list
        self.assertEqual(sorted(self.search(answer)[0]), ["fine", "slow"])
        self.assertNotIn("https://jobs.lever.co/gone", self.known())
        self.add(job("Gone", url="https://jobs.lever.co/gone/2"))  # a new job says that it's back
        companies.learn(self.store)
        self.assertIn("gone", self.search()[0])

    def test_an_answer_starts_the_count_again_and_no_answer_at_all_counts_for_nothing(self):
        self.add(job("Gone", url="https://jobs.lever.co/gone/1"), job("Fine", url="https://jobs.lever.co/fine/1"))
        companies.learn(self.store)
        dead = HTTPError("u", 410, "Gone", {}, None)

        def answer(url):
            if "/gone" in url:
                raise dead
            return "[]"
        for _ in range(companies.GONE - 1):
            self.search(answer)
        self.search()
        for _ in range(companies.GONE - 1):
            self.search(answer)
        for _ in range(companies.GONE + 1):
            self.search(dead)  # a network that answers 404 to everything
        self.assertIn("https://jobs.lever.co/gone", self.known())


if __name__ == "__main__":
    unittest.main()
