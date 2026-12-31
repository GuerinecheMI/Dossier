"""The Claude skill: what its script does, and what the packed ZIP holds. Nothing here reaches the internet."""
import contextlib
import importlib.util
import io
import json
import re
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tests")]
import build_skill  # noqa: E402
import demo  # noqa: E402
from app.db import Store  # noqa: E402
from app.server import clean_profile  # noqa: E402

spec = importlib.util.spec_from_file_location("dossier_skill", ROOT / "skill" / "scripts" / "dossier.py")
kit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kit)

POST = "We look after networks for clinics. You will set up VLANs, watch switches with Python on Linux, and answer support tickets. Nice to have: Ansible."
URL = "https://job-boards.greenhouse.io/example/jobs/1234567"


class Skill(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name) / "data"
        self.folder.mkdir()
        self.save("profile.json", demo.PERSON)

    def save(self, name, value):
        path = self.folder / name
        path.write_text(value if isinstance(value, str) else json.dumps(value), encoding="utf-8")
        return str(path)

    def load(self, name):
        return json.loads((self.folder / name).read_text(encoding="utf-8"))

    def run_it(self, *args, code=0):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            got = kit.main(["--data", str(self.folder), *args])
        self.assertEqual(got, code, out.getvalue())
        return out.getvalue()

    def add(self, url=URL, company="Example Networks", title="Network Technician", text=POST):
        out = self.run_it("add", url, "--title", title, "--company", company, "--location", "Remote, Worldwide", "--text", self.save("post.txt", text))
        return re.search(r"^([0-9a-f]{8})  ", out, re.M)[1]

    def test_profile_has_the_shape_dossier_uses(self):
        for raw in (demo.PERSON, {}, {"skills": "Python", "experience": [{"title": "A", "bullets": None}, 3], "years_experience": "many", "preferences": []}):
            mine, theirs = kit.tidy(raw), clean_profile(raw)
            for key in ("skills", *kit.GROUPS, "facts", "preferences", "years_experience", "email", "city", "country"):
                self.assertEqual(mine[key], theirs[key], key)

    def test_no_profile(self):
        (self.folder / "profile.json").unlink()
        self.assertIn("references/profile.md", self.run_it("profile", code=1))

    def test_profile_says_what_is_missing(self):
        self.save("profile.json", {"first_name": "Lina", "last_name": "Benali"})
        out = self.run_it("profile")
        self.assertRegex(out, "MISSING.*email.*phone.*job titles")
        self.assertRegex(out, "FORMS OFTEN ASK.*visa.*pay")
        self.assertNotIn("their name", out)

    def test_broken_file(self):
        self.save("profile.json", "{")
        self.assertIn("isn't valid JSON", self.run_it("profile", code=1))

    def test_find(self):
        job = lambda n, **more: {"title": "Network Engineer", "company": "Example", "url": f"https://example.com/{n}", "location": "Worldwide", "description": POST, **more}
        good = [job(n, title=f"Network Engineer {n}") for n in range(6)] + [job(9, company="Other", title="Commission only seller", description="commission only")]

        def broken(want):
            raise OSError("no way out")
        with mock.patch.dict(kit.sources.FEEDS, {"a": ("Good site", lambda want: good), "b": ("Bad site", broken)}, clear=True):
            out = self.run_it("find", "--seconds", "20")
        self.assertIn("Bad site", out)
        self.assertEqual(len(re.findall(r"^[0-9a-f]{8}  ", out, re.M)), 3, "one company doesn't fill the list")
        self.assertIn("1 are closed", out)
        self.assertEqual(len(self.load("jobs.json")), 7)
        with mock.patch.dict(kit.sources.FEEDS, {"b": ("Bad site", broken)}, clear=True):
            self.assertIn("Search the web", self.run_it("find", code=1))

    def test_add_reads_the_careers_page(self):
        found = [{"title": "Other", "url": "https://job-boards.greenhouse.io/example/jobs/7654321", "description": "x"},
                 {"title": "Network Technician", "company": "Example", "url": URL, "location": "Remote", "description": POST}]
        with mock.patch.object(kit.boards, "fetch_board", lambda url: found):
            out = self.run_it("add", URL + "/apply?utm_source=x")
        self.assertIn("Network Technician", out)
        self.assertEqual(len(self.load("jobs.json")), 1)

    def test_add_asks_for_the_text(self):
        self.assertIn("--text", self.run_it("add", "https://example.com/careers/1", "--title", "Technician", code=1))

    def test_resume(self):
        ref = self.add()
        out = self.run_it("resume", ref)
        files = [Path(line) for line in out.splitlines() if line.endswith((".pdf", ".docx"))]
        self.assertEqual([f.suffix for f in files], [".pdf", ".docx"])
        self.assertTrue(files[0].read_bytes().startswith(b"%PDF"))
        n = re.search(r"^(\d+)\. \[Network intern\] Wrote a Python script", out, re.M)[1]
        other = re.search(r"^(\d+)\. \[Network intern\] Labelled", out, re.M)[1]
        edit = self.save("edit.json", {"lines": [{"n": int(n), "text": "Wrote a Python script that backs up switch configurations every night"},
                                                 {"n": int(other), "text": "Labelled 60 network ports and ran Kubernetes in two offices"}], "hide": ["Bus stop display"]})
        out = self.run_it("resume", ref, "--edit", edit)
        self.assertRegex(out, rf"NOT USED(.|\n)*line {other}: Kubernetes")
        self.assertNotIn(f"line {n}:", out)
        with zipfile.ZipFile(files[1]) as z:
            text = z.read("word/document.xml").decode()
        self.assertIn("backs up switch configurations", text)
        self.assertNotIn("Kubernetes", text)
        self.assertNotIn("Bus stop display", text)

    def test_resume_without_a_job(self):
        self.assertIn(".pdf", self.run_it("resume", "general"))

    def test_check(self):
        ref = self.add()
        fine = self.save("a.txt", "Hi Example Networks team,\n\nI set up VLANs for guests and phones, and wrote a Python tool that checks 24 switches.\n\nLina Benali\nlina@example.com")
        self.assertIn("Nothing in it goes beyond", self.run_it("check", ref, fine))
        self.assertIn("Ansible", self.run_it("check", ref, self.save("b.txt", "I have used Ansible at work for 6 years."), code=1))

    def test_check_accepts_what_the_person_answered(self):
        ref = self.add()
        words = self.save("a.txt", "I ran a Zabbix server at home.")
        self.run_it("check", ref, words, code=1)
        self.save("answers.json", [{"question": "Which monitoring tools have you used?", "answer": "A Zabbix server at home"}])
        self.run_it("check", ref, words)

    def test_an_employer_that_wants_no_ai(self):
        ref = self.add(text=POST + " Please do not use AI to write your application.")
        self.assertIn("WITHOUT AI", self.run_it("jobs", ref))

    def test_never_twice(self):
        ref = self.add()
        self.assertIn("Go ahead", self.run_it("before", ref))
        self.run_it("record", ref, "filled")
        self.assertIn("Go ahead", self.run_it("before", ref))
        self.run_it("record", ref, "unsure")
        self.assertIn("STOP: already applied", self.run_it("before", ref, code=1))
        self.run_it("record", ref, "filled", code=1)
        same = self.add(url="https://boards.greenhouse.io/example/jobs/1234567?gh_src=abc", title="Network Technician (Remote)")
        self.assertIn("STOP: already applied", self.run_it("before", same, code=1))

    def test_limits(self):
        self.save("profile.json", {**demo.PERSON, "limits": {"per_day": 2}})
        first, second, third = (self.add(url=f"https://example.com/{c}", company=c) for c in ("One Ltd", "Two", "Three"))
        near = self.add(url="https://example.com/other", company="One", title="Support Engineer")
        self.run_it("record", first, "sent")
        self.assertIn("ASK FIRST", self.run_it("before", near, code=1))
        self.run_it("before", second)
        self.run_it("record", second, "sent")
        self.assertIn("limit is 2", self.run_it("before", third, code=1))

    def test_sites_that_ban_automation(self):
        self.assertIn("STOP: this site", self.run_it("before", self.add(url="https://www.linkedin.com/jobs/view/1"), code=1))

    def test_an_interview_keeps_the_day_it_was_sent(self):
        ref = self.add()
        self.run_it("record", ref, "sent")
        rows = self.load("applications.json")
        rows[0]["at"] = "2026-01-02T03:04:05Z"
        self.save("applications.json", rows)
        self.run_it("record", ref, "interview", "--note", "Tuesday")
        self.assertRegex(self.run_it("applications"), "2026-01-02  interview .*Tuesday")

    def test_restore(self):
        with tempfile.TemporaryDirectory() as temp:
            store = Store(temp)
            store.put("profile", demo.PERSON)
            store.run("INSERT INTO answers (question, answer) VALUES ('Shoe size?', '41')")
            for n, status in ((1, "applied"), (2, "inbox"), (3, "ready")):
                store.run("INSERT INTO jobs (id, key, twin, title, company, url, status, created_at, applied_at) VALUES (?,?,?,?,?,?,?,?,?)",
                          (n, str(n), str(n), f"Job {n}", "Example", f"https://example.com/{n}", status, "2026-01-01T00:00:00Z", "2026-01-05T00:00:00Z"))
            store.run("INSERT INTO applications (job_id, state) VALUES (3, 'unsure')")
            data = store.dump()
            store.con.close()
        backup = self.save("backup.json", data)
        self.assertIn("--replace", self.run_it("restore", backup, code=1))
        self.run_it("restore", backup, "--replace")
        self.assertEqual(self.load("profile.json")["email"], demo.PERSON["email"])
        self.assertEqual(self.load("answers.json"), [{"question": "Shoe size?", "answer": "41"}])
        self.assertEqual([(a["title"], a["state"]) for a in self.load("applications.json")], [("Job 1", "sent"), ("Job 3", "unsure")])
        self.assertIn("isn't a Dossier backup", self.run_it("restore", self.save("x.json", []), "--replace", code=1))


class Package(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.folder = build_skill.build(Path(cls.temp.name) / "dossier")
        cls.zip = build_skill.pack(cls.folder)

    def test_what_claude_asks_of_a_skill(self):
        text = (self.folder / "SKILL.md").read_text(encoding="utf-8")
        head = dict(re.findall(r"^(\w+): (.*)$", text.split("---")[1], re.M))
        self.assertEqual(head["name"], self.folder.name)
        self.assertLessEqual(len(head["description"]), 1024)
        self.assertNotRegex(head["description"], "[<>]|: ")
        self.assertLess(len(text.splitlines()), 500)
        with zipfile.ZipFile(self.zip) as z:
            names = z.namelist()
        self.assertIn("dossier/SKILL.md", names)
        self.assertTrue(all(n.startswith("dossier/") for n in names))

    def test_files_and_commands_it_names_exist(self):
        texts = "\n".join(f.read_text(encoding="utf-8") for f in self.folder.rglob("*.md"))
        for name in set(re.findall(r"\]\((references/\w+\.md)\)", texts)):
            self.assertTrue((self.folder / name).is_file(), name)
        known = subprocess.run([sys.executable, str(self.folder / "scripts" / "dossier.py"), "--help"], capture_output=True, text=True, check=True).stdout
        for name in set(re.findall(r"`dossier ([a-z]+)", texts)):
            self.assertRegex(known, rf"[{{,]{name}[,}}]")

    def test_runs_away_from_the_repository(self):
        done = subprocess.run([sys.executable, "-I", str(self.folder / "scripts" / "dossier.py"), "--data", str(Path(self.temp.name) / "d"), "applications"],
                              cwd=self.temp.name, capture_output=True, text=True)
        self.assertEqual((done.returncode, done.stdout.strip()), (0, "0 in all"), done.stderr)

    def test_leaves_out_the_parts_that_send(self):
        self.assertFalse({"server", "applyqueue", "browser", "launch", "ai"} & set(build_skill.modules()))


if __name__ == "__main__":
    unittest.main()
