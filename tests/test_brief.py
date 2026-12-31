"""The few lines the list and the Summary show, the profile that has to be whole, and descriptions written first."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import brief, complete, writer  # noqa: E402
from app.server import clean_profile  # noqa: E402

POST = """About us
We make sensors for cold rooms and raised $5M in funding last year.
Your responsibilities
- Port drivers to new boards with the help of a mentor
- Write tests in Python
Requirements
- At least 3 years of experience with embedded C
- Daily use of Linux and Git
What we offer
- A yearly budget of 800 euros for courses
- Salary: 40,000 to 50,000 EUR a year"""
PERSON = clean_profile({"full_name": "Test Person", "email": "t@example.com", "phone": "1", "city": "Algiers", "country": "Algeria", "skills": ["Python", "Linux"],
                        "experience": [{"title": "Network intern", "place": "Acme", "dates": "2025", "bullets": ["Set up 12 switches"]}]})


class Brief(unittest.TestCase):
    def test_pay_is_only_pay(self):
        for text, pay in (("Salary: $90,000 - $120,000 a year", "$90,000 - $120,000 a year"), ("We pay 25 to 35 EUR per hour.", "25 to 35 EUR per hour"),
                          ("£45,000 per annum", "£45,000 per annum"), ("Compensation range is USD 60k–80k", "USD 60k–80k"), ("A budget of 800 euros a year", ""),
                          ("raised $50M in funding", ""), ("40 hours a week, 20 days off", ""), ("Pay is good. We made $30 million.", ""), ("", "")):
            self.assertEqual(brief.pay(text), pay, text)

    def test_summary_uses_the_posts_own_words(self):
        got = brief.summary({"title": "Developer", "description": POST})
        self.assertEqual(got["pay"], "40,000 to 50,000 EUR a year")
        self.assertEqual(got["years"], 3)
        self.assertEqual(got["duties"], ["Port drivers to new boards with the help of a mentor", "Write tests in Python"])
        self.assertEqual(brief.gist(POST), got["duties"][0])
        self.assertEqual(brief.gist("Acme | Remote | Junior Developer | Full time\nWe make small sensors for cold rooms."), "We make small sensors for cold rooms")
        self.assertEqual(brief.gist("Responsibilities\n- maintain a small service in Python"), "Maintain a small service in Python")
        self.assertEqual(brief.summary({"description": None})["duties"], [])


class Whole(unittest.TestCase):
    def test_gaps(self):
        self.assertEqual(complete.gaps(PERSON), {"needed": [], "asked": ["work_in", "pay", "start", "adult", "languages"]})
        self.assertEqual(complete.gaps({**PERSON, "phone": "", "email": "nobody", "experience": []})["needed"], ["email", "phone", "work"])
        self.assertEqual(complete.gaps({})["needed"], list(complete.NEEDED))

    def test_descriptions_without_ai_say_nothing_new(self):
        made = complete.about(PERSON)
        self.assertEqual(made["headline"], "Network intern")
        self.assertEqual(made["intro"], "I've worked as a network intern at Acme")
        self.assertEqual(writer.problems(made["summary"], writer.facts(PERSON), {"title": ""}, PERSON), [])
        self.assertEqual(complete.about(clean_profile({})), {"headline": "", "summary": "", "intro": ""})

    def test_descriptions_by_ai_are_checked(self):
        reply = '{"headline": "Network intern", "summary": "Led a team of 40 engineers at Google with Kubernetes for many happy customers.", "intro": "I set up 12 switches at Acme."}'
        made, wrong = writer.read_about(reply, PERSON)
        self.assertEqual(made, {"headline": "Network intern", "intro": "I set up 12 switches at Acme"})
        self.assertTrue(wrong[0].startswith("summary: "))


if __name__ == "__main__":
    unittest.main()
