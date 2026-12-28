"""Finding a company's own form for a job from a job board. No request leaves this computer."""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import finder, reader  # noqa: E402
from tests.test_apply import PROFILE, UUID, Base, gh  # noqa: E402

TEXT = "We build small networks for schools and look after them for years. You will plan routes, visit sites, fix faults and write down what you did so that the next person can carry on without asking you."
OTHER = "Our kitchen needs a pastry chef who can bake two hundred croissants before six in the morning and still smile at everybody who comes in for a coffee during the rest of a long and busy winter day."


def lever(title, text, place="Remote", n=UUID):
    return {"text": title, "hostedUrl": f"https://jobs.lever.co/acme/{n}", "description": f"<p>{text}</p>", "categories": {"location": place}}


class Finder(Base):
    def board(self, pages):
        self.asked = []

        def get(url):
            self.asked.append(url)
            for part, reply in pages.items():
                if part in url:
                    return json.dumps(reply)
            raise OSError("404")
        p = mock.patch.object(reader, "get", get), mock.patch("app.boards.get", get)
        for x in p:
            x.start()
            self.addCleanup(x.stop)

    def add(self, title="Network Engineer", text=TEXT, company="Acme Inc.", **k):
        return self.store.add_jobs([gh(1, title=title, company=company, description=text, url=f"https://board.example/{title}", source="We Work Remotely", **k)], PROFILE)[0]

    def form(self, jid):
        return self.store.job(jid)["form"]

    def test_same_title_and_same_text(self):
        self.board({"api.lever.co/v0/postings/acme?": [lever("Network  engineer", TEXT + " Apply now.")]})
        jid = self.add()
        self.assertEqual(finder.look(self.server.app), 1)
        self.assertEqual(self.form(jid), f"https://jobs.lever.co/acme/{UUID}/apply")
        self.assertFalse(any("Test" in u or "example.com" in u for u in self.asked), "only the company's name is sent")
        self.asked.clear()
        finder.look(self.server.app)
        self.assertEqual(self.asked, [], "a company is looked up once a week")

    def test_another_company_with_the_same_name(self):
        self.board({"api.lever.co/v0/postings/acme?": [lever("Network Engineer", OTHER)]})
        jid = self.add()
        self.assertEqual((finder.look(self.server.app), self.form(jid)), (0, ""))

    def test_one_opening_for_each_place(self):
        two = UUID[:-1] + "7"
        self.board({"api.lever.co/v0/postings/acme?": [lever("Network Engineer", TEXT, "Remote, Kenya"), lever("Network Engineer", TEXT, "Remote, Brazil", two)]})
        here, anywhere = self.add(location="Brazil"), self.add(title="Network engineer ", company="ACME", location="Worldwide")
        finder.look(self.server.app)
        self.assertEqual((self.form(here), self.form(anywhere)), (f"https://jobs.lever.co/acme/{two}/apply", ""))

    def test_greenhouse_jobs_shown_on_the_companys_own_site(self):
        self.board({"boards/acme/jobs/55": {"content": f"&lt;p&gt;{TEXT}&lt;/p&gt;"}, "boards/acme/jobs": {"jobs": [{"title": "Network Engineer", "absolute_url": "https://acme.example/careers?gh_jid=55", "location": {"name": "Remote"}}]}})
        jid = self.add()
        finder.look(self.server.app)
        self.assertEqual(self.form(jid), "https://job-boards.greenhouse.io/embed/job_app?for=acme&token=55")

    def test_an_older_database_gets_the_column(self):
        self.store.con.execute("ALTER TABLE jobs DROP COLUMN form")
        self.stop()
        self.start()
        self.assertEqual(self.store.job(self.add())["form"], "")


if __name__ == "__main__":
    unittest.main()
