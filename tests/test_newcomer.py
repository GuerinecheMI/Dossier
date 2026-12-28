"""What a new user meets: an app that knows nobody, fitting suggestions, the LinkedIn PDF being picked up, and the practice copy."""
import base64
import http.client
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app import core, newcomer, sources, suggest  # noqa: E402
from app.db import Store  # noqa: E402
from app.server import clean_profile, make_server  # noqa: E402

TODAY = date(2026, 12, 28)
PDF = b"%PDF-1.4\n" + b"x" * 2000 + b"\n%%EOF\n"


def person(**k):
    return clean_profile(k)


def job(title, dates="", **k):
    return {"title": title, "dates": dates, **k}


class Suggestions(unittest.TestCase):
    def titles(self, **k):
        got = suggest.wishes(person(**k), TODAY)
        return got["titles"], got["titles"][:got["picked"]]

    def test_a_career_leads_to_its_own_job_titles(self):
        cases = (
            ({"headline": "Senior graphic designer", "experience": [job("Senior Graphic Designer", "2019 to Present")], "skills": ["Figma", "Photoshop"]}, "Graphic Designer"),
            ({"experience": [job("Accountant, accounts payable"), job("Junior bookkeeper")]}, "Accountant"),
            ({"experience": [job("front-end developer")], "skills": ["React", "TypeScript"]}, "Front-End Developer"),
            ({"headline": "Nurse", "experience": [job("Registered Nurse")]}, "Registered Nurse"),
            ({"experience": [job("Mechanical Engineer at Example Works")]}, "Mechanical Engineer"),
            ({"skills": ["Premiere Pro", "After Effects", "Video editing"]}, "Video Editor"),
            ({"headline": "Étudiante en télécommunications", "skills": ["VLAN", "OSPF", "Wireshark"]}, "Network Engineer"),
            ({"experience": [job("Traductrice")], "skills": ["Translation", "Subtitling"]}, "Translator"))
        for who, first in cases:
            titles, picked = self.titles(**who)
            self.assertIn(first, picked, (who, titles))
            self.assertLessEqual(len(picked), 3)

    def test_an_internship_is_not_a_job_title_to_look_for(self):
        titles, picked = self.titles(headline="Computer science student", experience=[job("Network intern", "Jul 2026 to Sep 2026"), job("Student IT assistant")], skills=["Networking", "Linux"])
        self.assertFalse([t for t in titles if "intern" in t.lower() or "student" in t.lower()], titles)
        self.assertIn("Network Engineer", picked)

    def test_somebody_with_nothing_yet_gets_ideas_but_no_choices(self):
        titles, picked = self.titles()
        self.assertEqual(picked, [])
        self.assertGreaterEqual(len(titles), 8)
        self.assertEqual(len(titles), len({t.lower() for t in titles}))

    def test_every_title_offered_is_one_the_scoring_understands(self):
        for _, _, titles in suggest.FIELDS:
            for t in titles:
                self.assertTrue(core.role_of(t), t)

    def test_students_and_years(self):
        def got(**k):
            w = suggest.wishes(person(**k), TODAY)
            return w["job_types"], w["years"]
        self.assertEqual(got(headline="Law student"), (["Intern", "Part-time"], 0))
        self.assertEqual(got(education=[{"title": "BSc", "dates": "2024 to 2028"}]), (["Intern", "Part-time"], 0))
        self.assertEqual(got(education=[{"title": "BSc", "dates": "2014 to 2018"}], experience=[job("Developer", "2018 to Present")]), ([], 9))
        self.assertEqual(got(headline="Student", experience=[job("Developer", "Jan 2020 to Dec 2025")])[0], [])  # someone who works and studies

    def test_years_are_counted_from_dates_once(self):
        def years(*jobs):
            return suggest.years(person(experience=list(jobs)), TODAY)
        self.assertEqual(years(job("A", "Jan 2020 to Dec 2021")), 2)
        self.assertEqual(years(job("A", "Jan 2020 to Dec 2021"), job("B", "Jun 2021 to Dec 2022")), 3)  # six months of both
        self.assertEqual(years(job("A", "03/2020 to 08/2020")), 0.5)
        self.assertEqual(years(job("A", "Janvier 2020 - Décembre 2020")), 1)
        self.assertEqual(years(job("A", "2015 – 2018")), 3)
        self.assertEqual(years(job("Marketing intern", "2015 to 2018"), job("Volunteer", "2010 to 2018")), 0)
        self.assertEqual(years(job("A", "a while ago"), job("B", "")), 0)
        self.assertEqual(years(job("A", "Mar 2030 to Present"), job("B", "2022 to 2020")), 0)

    def test_regions_of_a_country(self):
        for land, some in (("Germany", {"EU", "Europe", "EMEA", "DACH"}), ("United States", {"North America", "Americas"}), ("USA", {"North America"}), ("India", {"Asia", "APAC"}),
                           ("Brazil", {"LATAM", "Americas", "South America"}), ("Nigeria", {"Africa", "EMEA"}), ("Egypt", {"Africa", "MENA", "EMEA"}), ("Côte d’Ivoire", {"Africa"}),
                           ("United Kingdom", {"Europe", "EMEA"}), ("Turkey", {"EMEA"}), ("Türkiye", {"EMEA"}), ("Australia", {"APAC"}), ("São Tomé & Príncipe", {"Africa"}), ("Hong Kong SAR China", {"APAC"})):
            self.assertLessEqual(some, set(suggest.regions(land)), land)
        self.assertNotIn("EU", suggest.regions("United Kingdom"))
        self.assertNotIn("Africa", suggest.regions("Germany"))
        self.assertEqual(suggest.regions("Atlantis"), [])
        self.assertEqual(suggest.regions(""), [])


class Fresh(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.server, self.port = self.serve(self.dir.name)

    def serve(self, folder):
        server = make_server(Store(folder), 0)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.app.store.con.close)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.addCleanup(newcomer.close, server.app)
        return server, server.server_address[1]

    def call(self, method, path, body=None, port=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", port or self.port, timeout=10)
        c.request(method, path, json.dumps(body) if body is not None else None, {"X-Dossier": "1", **(headers or {})})
        r = c.getresponse()
        raw = r.read()
        c.close()
        return r.status, json.loads(raw)

    def ok(self, *a, **k):
        code, data = self.call(*a, **k)
        self.assertEqual(code, 200, data)
        return data

    # ----- nobody lives here yet -----
    def test_a_new_dossier_knows_nobody(self):
        p = self.ok("GET", "/api/profile")
        self.assertEqual({k: v for k, v in p.items() if v and k not in ("preferences", "facts")}, {})
        self.assertFalse(any(p["facts"].values()))
        self.assertEqual({k: v for k, v in p["preferences"].items() if v and k != "elsewhere"}, {})
        self.assertEqual(self.ok("GET", "/api/answers")["answers"], [])
        state = self.ok("GET", "/api/state")
        self.assertEqual((sum(state["counts"].values()), state["has_profile"], state["practice"]), (0, False, ""))
        self.assertEqual(self.ok("GET", "/api/settings")["boards"], [])

    def test_no_data_is_part_of_the_app(self):
        self.assertIn("data/", (ROOT / ".gitignore").read_text(encoding="utf-8").split())
        for f in ROOT.rglob("*"):
            inside = f.relative_to(ROOT).parts
            if inside[0] not in ("data", ".git") and "__pycache__" not in inside:
                self.assertNotIn(f.suffix, (".db", ".sqlite", ".log"), f)
                self.assertNotEqual(f.name, "seed.json")

    def test_a_site_for_one_country_waits_for_someone_who_lives_there(self):
        def on():
            return {k for k, v in self.ok("GET", "/api/settings")["feeds"].items() if v}
        self.assertTrue(sources.LOCAL)
        for key, land in sources.LOCAL.items():
            self.assertNotIn(key, on())
            self.ok("PUT", "/api/profile", {"full_name": "A", "country": land})
            self.assertIn(key, on())
            self.ok("PUT", "/api/profile", {"full_name": "A", "country": "Portugal"})
            self.assertNotIn(key, on())
            self.ok("PUT", "/api/settings", {**self.ok("GET", "/api/settings"), "feeds": {key: True}})  # someone who asks for it gets it
            self.assertIn(key, on())
        self.assertGreater(len(on()), 15)

    def test_the_job_sites_are_asked_for_the_wanted_kind_of_work(self):
        self.assertEqual(sources.tags({"searches": ["Accountant"]}), ["finance"])
        self.assertEqual(sources.tags({"searches": ["Graphic Designer", "Social Media Manager", "Video Editor"]}), ["design", "marketing"])
        self.assertEqual(sources.tags({"searches": ["Technical Support", "Network Engineer"]}), ["support", "dev"])
        self.assertEqual(sources.tags({"searches": ["Beekeeper"]}), ["support", "dev"])
        self.assertTrue(any("finance" in u for u in sources.WWR) and any("sales" in u for u in sources.WWR))

    # ----- the PDF from LinkedIn -----
    def test_the_new_pdf_is_picked_up_once(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(newcomer, "downloads", return_value=Path(folder)):
            old = Path(folder, "old.pdf")
            old.write_bytes(PDF)
            self.assertIsNone(self.ok("GET", "/api/setup/watch")["file"])  # not asked yet
            self.assertTrue(self.ok("POST", "/api/setup/watch", {})["watching"])
            self.assertIsNone(self.ok("GET", "/api/setup/watch")["file"])
            Path(folder, "Profile.pdf.crdownload").write_bytes(PDF)
            Path(folder, "notes.txt").write_bytes(b"private")
            Path(folder, "page.pdf").write_bytes(b"<html>not a pdf</html>" * 100)
            Path(folder, "half.pdf").write_bytes(PDF[:-7])
            self.assertIsNone(self.ok("GET", "/api/setup/watch")["file"])
            Path(folder, "Profile.pdf").write_bytes(PDF)
            got = self.ok("GET", "/api/setup/watch")["file"]
            self.assertEqual((got["name"], base64.b64decode(got["data"])), ("Profile.pdf", PDF))
            self.assertIsNone(self.ok("GET", "/api/setup/watch")["file"])
            self.ok("POST", "/api/setup/watch", {"stop": True})
            Path(folder, "Profile (1).pdf").write_bytes(PDF)
            self.assertIsNone(self.ok("GET", "/api/setup/watch")["file"])

    def test_watching_ends_by_itself(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(newcomer, "downloads", return_value=Path(folder)):
            self.ok("POST", "/api/setup/watch", {})
            self.server.app.watch.since -= newcomer.WATCH_FOR + 1
            Path(folder, "Profile.pdf").write_bytes(PDF)
            self.assertIsNone(self.ok("GET", "/api/setup/watch")["file"])

    def test_no_downloads_folder_is_said_plainly(self):
        with mock.patch.object(newcomer, "downloads", return_value=Path(self.dir.name, "nowhere")):
            self.assertFalse(self.ok("POST", "/api/setup/watch", {})["watching"])

    def test_other_sites_cannot_ask(self):
        for path in ("/api/setup/watch", "/api/suggest", "/api/practice"):
            self.assertEqual(self.call("POST", path, {}, headers={"X-Dossier": ""})[0], 403)
            self.assertEqual(self.call("GET", path, headers={"Origin": "https://example.com"})[0], 403)

    # ----- the practice copy -----
    def test_the_practice_copy_is_empty_and_apart(self):
        self.ok("PUT", "/api/profile", {"full_name": "The Owner", "email": "owner@example.com"})
        self.ok("POST", "/api/jobs", {"title": "Baker", "company": "Example", "url": "https://example.com/1"})
        before = self.server.app.store.dump()["tables"]
        url = self.ok("POST", "/api/practice", {})["url"]
        self.assertRegex(url, r"^http://127\.0\.0\.1:\d+/#/welcome$")
        port = int(url.split(":")[2].split("/")[0])
        self.assertNotEqual(port, self.port)
        state = self.ok("GET", "/api/state", port=port)
        self.assertTrue(state["practice"])
        self.assertFalse(state["has_profile"])
        self.assertEqual(sum(state["counts"].values()), 0)
        self.assertNotIn("owner", json.dumps(self.ok("GET", "/api/backup", port=port)).lower())
        self.assertNotEqual(self.ok("GET", "/api/settings", port=port)["token"], self.ok("GET", "/api/settings")["token"])
        self.ok("PUT", "/api/profile", {"full_name": "Somebody New"}, port=port)
        self.ok("POST", "/api/wipe", {"confirm": "delete everything"}, port=port)
        self.assertEqual(self.server.app.store.dump()["tables"], before)
        self.assertEqual(self.call("POST", "/api/practice", {}, port=port)[0], 400)  # not one inside the other

    def test_closing_the_practice_copy_deletes_it(self):
        port = int(self.ok("POST", "/api/practice", {})["url"].split(":")[2].split("/")[0])
        folder = self.server.app.trial.app.store.folder
        self.assertTrue(folder.is_dir())
        self.ok("POST", "/api/quit", {}, port=port)
        self.assertTrue(self.gone(folder))
        self.ok("GET", "/api/state")  # the real one is still there

    def gone(self, folder):
        for _ in range(80):
            if not folder.exists():
                return True
            time.sleep(0.1)
        return False

    def test_every_practice_copy_starts_from_nothing(self):
        first = self.ok("POST", "/api/practice", {})["url"]
        port, folder = int(first.split(":")[2].split("/")[0]), self.server.app.trial.app.store.folder
        self.ok("PUT", "/api/profile", {"full_name": "First Try"}, port=port)
        mark = self.ok("GET", "/api/state", port=port)["practice"]
        second = int(self.ok("POST", "/api/practice", {})["url"].split(":")[2].split("/")[0])
        state = self.ok("GET", "/api/state", port=second)
        self.assertFalse(state["has_profile"])
        self.assertNotEqual(state["practice"], mark)
        self.assertTrue(self.gone(folder))

    def test_a_forgotten_practice_copy_goes_away(self):
        self.ok("POST", "/api/practice", {})
        trial = self.server.app.trial
        folder = trial.app.store.folder
        self.assertFalse(newcomer.forgotten(trial.app))
        trial.app.asked -= newcomer.IDLE + 1
        self.assertTrue(newcomer.forgotten(trial.app))
        newcomer.sweep(Path(folder).parent, older_than=0)  # what a crash left behind, but never one in use
        self.assertTrue(folder.is_dir())

    def test_what_a_crash_left_behind_is_removed_later(self):
        with tempfile.TemporaryDirectory() as folder:
            left, other = Path(folder, newcomer.PREFIX + "abc"), Path(folder, "somebody-elses")
            for f in (left, other):
                f.mkdir()
                (f / "dossier.db").write_bytes(b"x")
            newcomer.sweep(Path(folder))
            self.assertTrue(left.exists())  # it may still be in use
            old = time.time() - 3 * 86400
            os.utime(left, (old, old))
            os.utime(left / "dossier.db", (old, old))
            os.utime(other, (old, old))
            newcomer.sweep(Path(folder))
            self.assertFalse(left.exists())
            self.assertTrue(other.exists())


if __name__ == "__main__":
    unittest.main()
